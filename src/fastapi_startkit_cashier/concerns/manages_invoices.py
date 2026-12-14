from typing import TYPE_CHECKING, Any

import stripe
from fastapi.responses import Response

from .._internal import cashier_manager, stripe_get
from ..exceptions import InvalidInvoice
from ..wrappers.invoice import Invoice
from ..wrappers.payment import Payment


class ManagesInvoices:
    if TYPE_CHECKING:
        stripe_id: str | None

        def has_stripe_id(self) -> bool: ...
        def assert_customer_exists(self) -> None: ...

    async def invoice(self, options: dict[str, Any] | None = None) -> Invoice:
        self.assert_customer_exists()
        params: dict[str, Any] = {
            "customer": self.stripe_id,
            "pending_invoice_items_behavior": "include",
        }
        if cashier_manager().should_calculate_taxes() and "automatic_tax" not in (options or {}):
            params["automatic_tax"] = {"enabled": True}
        if options:
            params.update(options)
        client = cashier_manager().stripe()
        created = await client.v1.invoices.create_async(params=params)
        invoice_id = str(stripe_get(created, "id", ""))
        paid_invoice = await client.v1.invoices.pay_async(invoice_id, params={"expand": ["payment_intent"]})
        payment_intent = stripe_get(paid_invoice, "payment_intent")
        if payment_intent is not None and not isinstance(payment_intent, str):
            Payment(payment_intent).validate()
        return Invoice(self, paid_invoice)

    async def upcoming_invoice(self, options: dict[str, Any] | None = None) -> Invoice | None:
        return await self.preview_invoice(options)

    async def preview_invoice(self, options: dict[str, Any] | None = None) -> Invoice | None:
        if not self.has_stripe_id():
            return None
        params: dict[str, Any] = {"customer": self.stripe_id}
        if options:
            params.update(options)
        client = cashier_manager().stripe()
        try:
            preview = await client.v1.invoices.create_preview_async(params=params)
        except (stripe.InvalidRequestError, KeyError):
            return None
        if preview is None:
            return None
        return Invoice(self, preview)

    async def invoices(
        self,
        include_pending: bool = False,
        parameters: dict[str, Any] | None = None,
    ) -> list[Invoice]:
        if not self.has_stripe_id():
            return []
        params: dict[str, Any] = {
            "customer": self.stripe_id,
            "limit": 24,
        }
        if parameters:
            params.update(parameters)
        client = cashier_manager().stripe()
        response = await client.v1.invoices.list_async(params=params)
        raw_invoices = stripe_get(response, "data", []) or []
        results: list[Invoice] = []
        for raw in raw_invoices:
            status = stripe_get(raw, "status")
            if include_pending or status == "paid":
                results.append(Invoice(self, raw))
        return results

    async def invoices_including_pending(
        self,
        parameters: dict[str, Any] | None = None,
    ) -> list[Invoice]:
        return await self.invoices(include_pending=True, parameters=parameters)

    async def find_invoice(self, invoice_id: str) -> Invoice | None:
        if not self.has_stripe_id():
            return None
        client = cashier_manager().stripe()
        try:
            stripe_invoice = await client.v1.invoices.retrieve_async(invoice_id)
        except (stripe.InvalidRequestError, KeyError):
            return None
        if stripe_invoice is None:
            return None
        if stripe_get(stripe_invoice, "customer") != self.stripe_id:
            raise InvalidInvoice.invalid_owner(stripe_invoice, self)
        return Invoice(self, stripe_invoice)

    async def find_invoice_or_fail(self, invoice_id: str) -> Invoice:
        invoice = await self.find_invoice(invoice_id)
        if invoice is None:
            raise InvalidInvoice.not_found(invoice_id)
        return invoice

    async def download_invoice(
        self,
        invoice_id: str,
        data: dict[str, Any] | None = None,
    ) -> Response:
        invoice = await self.find_invoice_or_fail(invoice_id)
        return await invoice.download(data)


__all__ = ["ManagesInvoices"]
