from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from fastapi.responses import RedirectResponse, Response

from ..exceptions import InvalidInvoice

if TYPE_CHECKING:
    from ..wrappers.invoice import Invoice


@runtime_checkable
class InvoiceRenderer(Protocol):
    async def render(self, invoice: "Invoice", data: dict[str, Any] | None = None) -> Response: ...


class StripeInvoiceRenderer:
    async def render(self, invoice: "Invoice", data: dict[str, Any] | None = None) -> RedirectResponse:
        if not invoice.invoice_pdf:
            raise InvalidInvoice.missing_pdf(invoice)
        return RedirectResponse(url=invoice.invoice_pdf, status_code=302)


__all__ = [
    "InvoiceRenderer",
    "StripeInvoiceRenderer",
]
