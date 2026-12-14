from datetime import datetime
from typing import Any

from fastapi.responses import Response

from .._internal import cashier_manager, from_timestamp, stripe_get
from .tax import Tax


class InvoiceLineItem:
    def __init__(self, owner: Any, item: Any) -> None:
        self._owner = owner
        self._item = item

    @property
    def id(self) -> str:
        return str(stripe_get(self._item, "id", ""))

    @property
    def description(self) -> str | None:
        return stripe_get(self._item, "description")

    @property
    def quantity(self) -> int | None:
        value = stripe_get(self._item, "quantity")
        return int(value) if value is not None else None

    @property
    def currency(self) -> str:
        return str(stripe_get(self._item, "currency") or cashier_manager().config.currency)

    @property
    def price_id(self) -> str | None:
        price = stripe_get(self._item, "price")
        if price is not None:
            if isinstance(price, str):
                return price
            extracted = stripe_get(price, "id")
            if extracted is not None:
                return str(extracted)
        pricing = stripe_get(self._item, "pricing")
        if pricing is not None:
            price_details = stripe_get(pricing, "price_details")
            if price_details is not None:
                extracted = stripe_get(price_details, "price")
                if extracted is not None:
                    return str(extracted)
            direct_price = stripe_get(pricing, "price")
            if direct_price is not None:
                return str(direct_price)
        return None

    def raw_amount(self) -> int:
        return int(stripe_get(self._item, "amount", 0))

    def amount(self) -> str:
        return cashier_manager().format_amount(self.raw_amount(), self.currency)

    def as_stripe_invoice_line_item(self) -> Any:
        return self._item

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._item, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


class Invoice:
    def __init__(self, owner: Any, invoice: Any) -> None:
        self._owner = owner
        self._invoice = invoice

    @property
    def id(self) -> str:
        return str(stripe_get(self._invoice, "id", ""))

    @property
    def status(self) -> str | None:
        return stripe_get(self._invoice, "status")

    @property
    def hosted_invoice_url(self) -> str | None:
        return stripe_get(self._invoice, "hosted_invoice_url")

    @property
    def invoice_pdf(self) -> str | None:
        return stripe_get(self._invoice, "invoice_pdf")

    @property
    def currency(self) -> str:
        return str(stripe_get(self._invoice, "currency") or cashier_manager().config.currency)

    def raw_total(self) -> int:
        return int(stripe_get(self._invoice, "total", 0))

    def total(self) -> str:
        return cashier_manager().format_amount(self.raw_total(), self.currency)

    def raw_subtotal(self) -> int:
        return int(stripe_get(self._invoice, "subtotal", 0))

    def subtotal(self) -> str:
        return cashier_manager().format_amount(self.raw_subtotal(), self.currency)

    def taxes(self) -> list[Tax]:
        raw_taxes = stripe_get(self._invoice, "total_tax_amounts")
        if raw_taxes is None:
            raw_taxes = stripe_get(self._invoice, "total_taxes")
        if not raw_taxes:
            return []
        return [Tax.from_stripe_tax_amount(item, self.currency) for item in raw_taxes]

    def raw_tax(self) -> int:
        explicit = stripe_get(self._invoice, "tax")
        if explicit is not None:
            return int(explicit)
        return sum(tax.raw_amount() for tax in self.taxes())

    def tax(self) -> str:
        return cashier_manager().format_amount(self.raw_tax(), self.currency)

    def date(self) -> datetime | None:
        return from_timestamp(stripe_get(self._invoice, "created"))

    def paid(self) -> bool:
        return bool(stripe_get(self._invoice, "paid", False) or self.status == "paid")

    def lines(self) -> list[InvoiceLineItem]:
        lines_obj = stripe_get(self._invoice, "lines")
        raw_lines = stripe_get(lines_obj, "data", []) if lines_obj is not None else []
        return [InvoiceLineItem(self._owner, line) for line in raw_lines]

    async def download(self, data: dict[str, Any] | None = None) -> Response:
        return await cashier_manager().invoice_renderer().render(self, data)

    def as_stripe_invoice(self) -> Any:
        return self._invoice

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._invoice, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


__all__ = [
    "Invoice",
    "InvoiceLineItem",
]
