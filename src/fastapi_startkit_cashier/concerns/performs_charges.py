from typing import TYPE_CHECKING, Any

import stripe

from .._internal import cashier_manager, stripe_get
from ..wrappers.payment import Payment

if TYPE_CHECKING:
    from ..wrappers.invoice import Invoice


def _extract_id(value: Any) -> str:
    if isinstance(value, str):
        return value
    extracted = stripe_get(value, "id")
    if extracted is not None:
        return str(extracted)
    return str(value)


class PerformsCharges:
    if TYPE_CHECKING:
        stripe_id: str | None

        def has_stripe_id(self) -> bool: ...
        def assert_customer_exists(self) -> None: ...
        async def invoice(self, options: dict[str, Any] | None = None) -> "Invoice": ...

    async def charge(
        self,
        amount: int,
        payment_method: Any,
        options: dict[str, Any] | None = None,
    ) -> Payment:
        params: dict[str, Any] = {
            "confirmation_method": "automatic",
            "confirm": True,
            "currency": cashier_manager().config.currency,
            "payment_method": _extract_id(payment_method),
        }
        if options:
            params.update(options)
        payment = await self.create_payment(amount, params)
        payment.validate()
        return payment

    async def pay(
        self,
        amount: int,
        options: dict[str, Any] | None = None,
    ) -> Payment:
        params: dict[str, Any] = {
            "automatic_payment_methods": {"enabled": True},
        }
        if options:
            params.update(options)
        return await self.create_payment(amount, params)

    async def pay_with(
        self,
        amount: int,
        payment_methods: list[str],
        options: dict[str, Any] | None = None,
    ) -> Payment:
        params: dict[str, Any] = {
            "payment_method_types": list(payment_methods),
        }
        if options:
            params.update(options)
        return await self.create_payment(amount, params)

    async def create_payment(
        self,
        amount: int,
        options: dict[str, Any] | None = None,
    ) -> Payment:
        params: dict[str, Any] = {
            "currency": cashier_manager().config.currency,
            "amount": amount,
        }
        if self.has_stripe_id():
            params["customer"] = self.stripe_id
        if options:
            params.update(options)
        client = cashier_manager().stripe()
        intent = await client.v1.payment_intents.create_async(params=params)
        return Payment(intent)

    async def find_payment(self, payment_intent_id: str) -> Payment | None:
        client = cashier_manager().stripe()
        try:
            intent = await client.v1.payment_intents.retrieve_async(payment_intent_id)
        except (stripe.InvalidRequestError, KeyError):
            return None
        if intent is None:
            return None
        return Payment(intent)

    async def refund(
        self,
        payment_intent: Any,
        options: dict[str, Any] | None = None,
    ) -> Any:
        params: dict[str, Any] = {"payment_intent": _extract_id(payment_intent)}
        if options:
            params.update(options)
        client = cashier_manager().stripe()
        return await client.v1.refunds.create_async(params=params)

    async def tab(
        self,
        description: str,
        amount: int,
        options: dict[str, Any] | None = None,
    ) -> Any:
        self.assert_customer_exists()
        params: dict[str, Any] = {
            "customer": self.stripe_id,
            "amount": amount,
            "currency": cashier_manager().config.currency,
            "description": description,
        }
        if options:
            params.update(options)
        client = cashier_manager().stripe()
        return await client.v1.invoice_items.create_async(params=params)

    async def invoice_for(
        self,
        description: str,
        amount: int,
        tab_options: dict[str, Any] | None = None,
        invoice_options: dict[str, Any] | None = None,
    ) -> "Invoice":
        await self.tab(description, amount, tab_options)
        return await self.invoice(invoice_options)

    async def invoice_price(
        self,
        price: str,
        quantity: int = 1,
        tab_options: dict[str, Any] | None = None,
        invoice_options: dict[str, Any] | None = None,
    ) -> "Invoice":
        self.assert_customer_exists()
        params: dict[str, Any] = {
            "customer": self.stripe_id,
            "pricing": {"price": price},
            "quantity": quantity,
        }
        if tab_options:
            params.update(tab_options)
        client = cashier_manager().stripe()
        await client.v1.invoice_items.create_async(params=params)
        return await self.invoice(invoice_options)


__all__ = ["PerformsCharges"]
