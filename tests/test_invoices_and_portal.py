import json
from typing import Any

from fastapi.responses import PlainTextResponse, RedirectResponse, Response

from fastapi_startkit_cashier import (
    Cashier,
    InvalidCustomer,
    InvalidInvoice,
    Invoice,
    InvoiceLineItem,
    InvoiceRenderer,
    PaymentActionRequired,
    StripeInvoiceRenderer,
)
from tests.base import CashierTestCase


class CustomInvoiceRenderer:
    async def render(self, invoice: Invoice, data: dict[str, Any] | None = None) -> Response:
        vendor = (data or {}).get("vendor", "Acme")
        return PlainTextResponse(f"{vendor}:{invoice.id}:{invoice.total()}")


class TestInvoicesAndPortal(CashierTestCase):
    async def test_invoice_and_line_item_wrappers(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        self.fake_stripe.seed_invoice(
            "in_100",
            customer=user.stripe_id or "",
            total=2500,
            subtotal=2000,
            currency="usd",
            status="paid",
            created=1700000000,
            lines=[
                {
                    "id": "il_1",
                    "description": "Pro Plan",
                    "amount": 2000,
                    "currency": "usd",
                    "quantity": 2,
                    "price": {"id": "price_pro"},
                }
            ],
        )
        invoice = await user.find_invoice_or_fail("in_100")
        self.assertIsInstance(invoice, Invoice)
        self.assertEqual(invoice.id, "in_100")
        self.assertEqual(invoice.raw_total(), 2500)
        self.assertEqual(invoice.total(), "$25.00")
        self.assertEqual(invoice.raw_subtotal(), 2000)
        self.assertEqual(invoice.subtotal(), "$20.00")
        self.assertEqual(invoice.status, "paid")
        self.assertTrue(invoice.paid())
        self.assertIsNotNone(invoice.date())
        self.assertEqual(invoice.hosted_invoice_url, "https://invoice.stripe.com/i/hosted")
        self.assertEqual(invoice.invoice_pdf, "https://pay.stripe.com/invoice/pdf")
        self.assertEqual(invoice.as_stripe_invoice()["id"], "in_100")

        lines = invoice.lines()
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertIsInstance(line, InvoiceLineItem)
        self.assertEqual(line.id, "il_1")
        self.assertEqual(line.description, "Pro Plan")
        self.assertEqual(line.raw_amount(), 2000)
        self.assertEqual(line.amount(), "$20.00")
        self.assertEqual(line.quantity, 2)
        self.assertEqual(line.currency, "usd")
        self.assertEqual(line.price_id, "price_pro")
        self.assertEqual(line.as_stripe_invoice_line_item()["id"], "il_1")

    async def test_invoices_filtering_and_upcoming_preview(self) -> None:
        user = await self.create_user()
        self.assertEqual(await user.invoices(), [])
        self.assertIsNone(await user.upcoming_invoice())
        self.assertIsNone(await user.find_invoice("in_none"))

        await user.create_as_stripe_customer()
        self.fake_stripe.seed_invoice("in_paid", customer=user.stripe_id or "", status="paid", total=1500)
        self.fake_stripe.seed_invoice("in_open", customer=user.stripe_id or "", status="open", total=1000)

        paid_only = await user.invoices()
        self.assertEqual([inv.id for inv in paid_only], ["in_paid"])

        all_invoices = await user.invoices_including_pending()
        self.assertEqual([inv.id for inv in all_invoices], ["in_paid", "in_open"])

        upcoming = await user.upcoming_invoice()
        self.assertIsNotNone(upcoming)
        assert upcoming is not None
        self.assertEqual(upcoming.raw_total(), 2000)

        preview = await user.preview_invoice()
        self.assertIsNotNone(preview)

    async def test_invoice_ownership_protection_raises_invalid_invoice(self) -> None:
        user_a = await self.create_user(name="Alice", email="alice@example.com")
        user_b = await self.create_user(name="Bob", email="bob@example.com")
        await user_a.create_as_stripe_customer()
        await user_b.create_as_stripe_customer()
        self.fake_stripe.seed_invoice("in_bob_only", customer=user_b.stripe_id or "", total=3000)

        with self.assertRaises(InvalidInvoice):
            await user_a.find_invoice("in_bob_only")
        with self.assertRaises(InvalidInvoice):
            await user_a.find_invoice_or_fail("in_bob_only")
        with self.assertRaises(InvalidInvoice):
            await user_a.find_invoice_or_fail("in_does_not_exist")

    async def test_invoice_download_default_and_custom_renderer(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        self.fake_stripe.seed_invoice(
            "in_pdf",
            customer=user.stripe_id or "",
            total=1999,
            invoice_pdf="https://pay.stripe.com/invoice/in_pdf/pdf",
        )
        self.fake_stripe.seed_invoice(
            "in_no_pdf",
            customer=user.stripe_id or "",
            total=1999,
            invoice_pdf=None,
        )

        self.assertIsInstance(Cashier.invoice_renderer(), StripeInvoiceRenderer)
        self.assertIsInstance(Cashier.invoice_renderer(), InvoiceRenderer)

        response = await user.download_invoice("in_pdf")
        self.assertIsInstance(response, RedirectResponse)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "https://pay.stripe.com/invoice/in_pdf/pdf")

        with self.assertRaises(InvalidInvoice):
            await user.download_invoice("in_no_pdf")

        Cashier.use_invoice_renderer(CustomInvoiceRenderer)
        self.assertIsInstance(Cashier.invoice_renderer(), CustomInvoiceRenderer)
        custom_resp = await user.download_invoice("in_pdf", data={"vendor": "Startkit"})
        self.assertIsInstance(custom_resp, PlainTextResponse)
        self.assertEqual(custom_resp.body, b"Startkit:in_pdf:$19.99")

    async def test_invoice_sca_payment_action_required(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        await user.tab("Consulting", 5000)
        self.fake_stripe.next_invoice_payment_intent_status = "requires_action"
        with self.assertRaises(PaymentActionRequired):
            await user.invoice()

    async def test_invalid_invoice_rendered_by_exception_manager(self) -> None:
        manager = self.app.exception_manager
        exc = InvalidInvoice.not_found("in_missing")
        self.assertFalse(manager.should_report(exc))
        response = await manager.render(exc, {})
        self.assertEqual(response.status_code, 400)
        body = json.loads(response.body)
        self.assertEqual(body["error"], "InvalidInvoice")

    async def test_billing_portal_url_and_redirect(self) -> None:
        user = await self.create_user()
        with self.assertRaises(InvalidCustomer):
            await user.billing_portal_url()

        await user.create_as_stripe_customer()
        url = await user.billing_portal_url(return_url="https://app.test/account")
        self.assertTrue(url.startswith("https://billing.stripe.com/p/session/"))
        call = [c for c in self.fake_stripe.calls if c["method"] == "billing_portal.sessions.create"][-1]
        self.assertEqual(call["params"]["customer"], user.stripe_id)
        self.assertEqual(call["params"]["return_url"], "https://app.test/account")

        redirect = await user.redirect_to_billing_portal(return_url="https://app.test/billing")
        self.assertIsInstance(redirect, RedirectResponse)
        self.assertEqual(redirect.status_code, 303)
        self.assertTrue(redirect.headers["location"].startswith("https://billing.stripe.com/p/session/"))
