import unittest

from fastapi_startkit.masoniteorm.models import Model

from fastapi_startkit_cashier import (
    Billable,
    Cashier,
    Checkout,
    CustomerBalanceTransaction,
    Tax,
)

from .base import CashierTestCase


class TaxedUser(Billable, Model):
    __table__ = "users"
    __fillable__ = ["name", "email", "stripe_id", "pm_type", "pm_last_four", "trial_ends_at"]

    def tax_rates(self) -> list[str]:
        return ["txr_default"]

    def price_tax_rates(self) -> dict[str, list[str]]:
        return {"price_pro": ["txr_pro"]}


class TestTaxesAndBalance(CashierTestCase):
    async def test_handles_taxes_defaults_and_exemption_checks(self) -> None:
        user = await self.create_user()
        self.assertEqual(user.tax_rates(), [])
        self.assertEqual(user.price_tax_rates(), {})
        self.assertFalse(await user.is_tax_exempt())
        self.assertTrue(await user.is_not_tax_exempt())
        self.assertFalse(await user.reverse_charge_applies())

        await user.create_as_stripe_customer({"tax_exempt": "exempt"})
        self.assertTrue(await user.is_tax_exempt())
        self.assertFalse(await user.is_not_tax_exempt())
        self.assertFalse(await user.reverse_charge_applies())

        await user.update_stripe_customer({"tax_exempt": "reverse"})
        self.assertFalse(await user.is_tax_exempt())
        self.assertFalse(await user.is_not_tax_exempt())
        self.assertTrue(await user.reverse_charge_applies())

    async def test_manual_tax_rates_and_price_tax_rates_on_subscription_and_checkout(self) -> None:
        user = await TaxedUser.create({"name": "Grace", "email": "grace@example.com"})
        await user.new_subscription("default", ["price_pro", "price_basic"]).create("pm_card_visa")
        sub_call = next(call for call in self.fake_stripe.calls if call["method"] == "subscriptions.create")
        params = sub_call["params"]
        self.assertEqual(params["default_tax_rates"], ["txr_default"])
        items_by_price = {item["price"]: item for item in params["items"]}
        self.assertEqual(items_by_price["price_pro"]["tax_rates"], ["txr_pro"])
        self.assertNotIn("tax_rates", items_by_price["price_basic"])

        checkout = await (
            user.new_subscription("checkout_sub", ["price_pro", "price_basic"])
            .collect_tax_ids()
            .checkout(session_options={"success_url": "https://example.com/ok", "cancel_url": "https://example.com/no"})
        )
        self.assertEqual(checkout.tax_id_collection, {"enabled": True})
        self.assertEqual(checkout.customer_update, {"name": "auto", "address": "auto"})
        line_items_by_price = {item["price"]: item for item in checkout.line_items}
        self.assertEqual(line_items_by_price["price_pro"]["tax_rates"], ["txr_pro"])
        self.assertEqual(line_items_by_price["price_basic"]["tax_rates"], ["txr_default"])

    async def test_cashier_calculate_taxes_wires_automatic_tax(self) -> None:
        Cashier.calculate_taxes()
        self.assertTrue(Cashier.should_calculate_taxes())
        user = await self.create_user()

        await user.new_subscription("default", "price_pro").create("pm_card_visa")
        sub_call = next(call for call in self.fake_stripe.calls if call["method"] == "subscriptions.create")
        self.assertEqual(sub_call["params"]["automatic_tax"], {"enabled": True})

        checkout = await user.checkout(
            "price_item",
            session_options={"success_url": "https://example.com/ok", "cancel_url": "https://example.com/no"},
            collect_tax_ids=True,
        )
        self.assertEqual(checkout.automatic_tax, {"enabled": True})
        self.assertEqual(checkout.tax_id_collection, {"enabled": True})

        guest_checkout = await (
            Checkout.guest()
            .collect_tax_ids()
            .checkout(
                "price_item",
                session_options={"success_url": "https://example.com/ok", "cancel_url": "https://example.com/no"},
            )
        )
        self.assertEqual(guest_checkout.automatic_tax, {"enabled": True})
        self.assertEqual(guest_checkout.tax_id_collection, {"enabled": True})

        await user.tab("Consulting", 5000)
        await user.invoice()
        inv_call = next(call for call in self.fake_stripe.calls if call["method"] == "invoices.create")
        self.assertEqual(inv_call["params"]["automatic_tax"], {"enabled": True})

        Cashier.calculate_taxes(False)
        self.assertFalse(Cashier.should_calculate_taxes())

    async def test_tax_wrapper_and_invoice_taxes(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        self.fake_stripe.seed_invoice(
            "in_taxed",
            customer=str(user.stripe_id),
            subtotal=10000,
            total=12000,
            currency="usd",
            total_tax_amounts=[
                {
                    "amount": 2000,
                    "inclusive": False,
                    "tax_rate": {
                        "id": "txr_vat",
                        "display_name": "VAT",
                        "percentage": 20.0,
                        "jurisdiction": "EU",
                    },
                }
            ],
        )
        invoice = await user.find_invoice_or_fail("in_taxed")
        taxes = invoice.taxes()
        self.assertEqual(len(taxes), 1)
        tax = taxes[0]
        self.assertIsInstance(tax, Tax)
        self.assertEqual(tax.raw_amount(), 2000)
        self.assertEqual(tax.amount(), "$20.00")
        self.assertFalse(tax.is_inclusive())
        self.assertEqual(tax.display_name, "VAT")
        self.assertEqual(tax.percentage, 20.0)
        self.assertEqual(tax.jurisdiction, "EU")
        self.assertEqual(invoice.raw_tax(), 2000)
        self.assertEqual(invoice.tax(), "$20.00")

    async def test_tax_ids_crud(self) -> None:
        user = await self.create_user()
        self.assertEqual(await user.tax_ids(), [])
        self.assertIsNone(await user.find_tax_id("txi_missing"))

        await user.create_as_stripe_customer()
        created = await user.create_tax_id("eu_vat", "DE123456789")
        self.assertEqual(created["type"], "eu_vat")
        self.assertEqual(created["value"], "DE123456789")

        all_ids = await user.tax_ids()
        self.assertEqual(len(all_ids), 1)
        found = await user.find_tax_id(created["id"])
        self.assertIsNotNone(found)
        self.assertIsNone(await user.find_tax_id("txi_unknown"))

        await user.delete_tax_id(created["id"])
        self.assertEqual(await user.tax_ids(), [])

    async def test_customer_balance_and_transactions(self) -> None:
        user = await self.create_user()
        self.assertEqual(await user.raw_balance(), 0)
        self.assertEqual(await user.balance(), "$0.00")
        self.assertEqual(await user.balance_transactions(), [])

        await user.create_as_stripe_customer()
        credit_tx = await user.credit_balance(1500, description="Welcome credit")
        self.assertIsInstance(credit_tx, CustomerBalanceTransaction)
        self.assertEqual(credit_tx.raw_amount(), -1500)
        self.assertEqual(credit_tx.amount(), "-$15.00")
        self.assertEqual(credit_tx.raw_ending_balance(), -1500)
        self.assertEqual(credit_tx.ending_balance(), "-$15.00")
        self.assertEqual(credit_tx.description, "Welcome credit")
        self.assertIsNotNone(credit_tx.created())
        self.assertIsNotNone(credit_tx.as_stripe_customer_balance_transaction())

        debit_tx = await user.debit_balance(500, description="Usage debit")
        self.assertEqual(debit_tx.raw_amount(), 500)
        self.assertEqual(debit_tx.raw_ending_balance(), -1000)

        self.assertEqual(await user.raw_balance(), -1000)
        self.assertEqual(await user.balance(), "-$10.00")

        transactions = await user.balance_transactions(limit=5)
        self.assertEqual(len(transactions), 2)
        self.assertEqual(transactions[0].description, "Usage debit")
        self.assertEqual(transactions[1].description, "Welcome credit")


if __name__ == "__main__":
    unittest.main()
