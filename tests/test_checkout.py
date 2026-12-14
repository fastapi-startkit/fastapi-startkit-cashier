from datetime import timedelta

from fastapi.responses import RedirectResponse

from fastapi_startkit_cashier import Checkout
from fastapi_startkit_cashier._internal import utc_now
from tests.base import CashierTestCase


class TestCheckout(CashierTestCase):
    async def test_billable_checkout_with_string_list_and_dict_items(self) -> None:
        user = await self.create_user()
        session_single = await user.checkout(
            "price_shirt",
            session_options={"success_url": "https://app.test/ok", "cancel_url": "https://app.test/cancel"},
        )
        self.assertIsInstance(session_single, Checkout)
        self.assertTrue(user.has_stripe_id())
        self.assertTrue(session_single.id.startswith("cs_test_"))
        self.assertIsNotNone(session_single.url)
        self.assertEqual(session_single.as_stripe_checkout_session()["customer"], user.stripe_id)
        self.assertEqual(
            session_single.as_stripe_checkout_session()["line_items"],
            [{"price": "price_shirt", "quantity": 1}],
        )

        redirect = session_single.redirect()
        self.assertIsInstance(redirect, RedirectResponse)
        self.assertEqual(redirect.status_code, 303)
        self.assertEqual(redirect.headers["location"], session_single.url)

        session_dict = await user.checkout({"price_shirt": 2, "price_hat": 3})
        self.assertEqual(
            session_dict.as_stripe_checkout_session()["line_items"],
            [{"price": "price_shirt", "quantity": 2}, {"price": "price_hat", "quantity": 3}],
        )

        session_list = await user.checkout(["price_a", {"price": "price_b", "quantity": 4}])
        self.assertEqual(
            session_list.as_stripe_checkout_session()["line_items"],
            [{"price": "price_a", "quantity": 1}, {"price": "price_b", "quantity": 4}],
        )

    async def test_billable_checkout_charge(self) -> None:
        user = await self.create_user()
        checkout = await user.checkout_charge(1999, "T-Shirt", quantity=2)
        raw = checkout.as_stripe_checkout_session()
        self.assertEqual(raw["mode"], "payment")
        self.assertEqual(raw["customer"], user.stripe_id)
        self.assertEqual(
            raw["line_items"],
            [
                {
                    "price_data": {
                        "currency": "usd",
                        "product_data": {"name": "T-Shirt"},
                        "unit_amount": 1999,
                    },
                    "quantity": 2,
                }
            ],
        )

    async def test_guest_checkout_without_customer(self) -> None:
        checkout = await Checkout.guest().checkout("price_guest_item")
        raw = checkout.as_stripe_checkout_session()
        self.assertIsNone(raw["customer"])
        self.assertEqual(raw["mode"], "payment")
        self.assertEqual(raw["line_items"], [{"price": "price_guest_item", "quantity": 1}])

        charge_checkout = await Checkout.guest().checkout_charge(500, "Coffee", quantity=1)
        self.assertIsNone(charge_checkout.as_stripe_checkout_session()["customer"])
        self.assertEqual(
            charge_checkout.as_stripe_checkout_session()["line_items"][0]["price_data"]["unit_amount"],
            500,
        )

    async def test_checkout_redirect_raises_when_url_missing(self) -> None:
        checkout = Checkout(None, {"id": "cs_no_url", "url": None})
        with self.assertRaises(ValueError):
            checkout.redirect()
        self.assertEqual(checkout.id, "cs_no_url")
        with self.assertRaises(AttributeError):
            _ = checkout.nonexistent_field

    async def test_subscription_builder_checkout(self) -> None:
        user = await self.create_user()
        trial_end = utc_now() + timedelta(days=14)
        checkout = await (
            user.new_subscription("pro", "price_pro_monthly")
            .quantity(5)
            .trial_until(trial_end)
            .with_metadata({"team": "core"})
            .checkout(
                session_options={
                    "success_url": "https://app.test/sub-ok",
                    "subscription_data": {"metadata": {"source": "pricing_page"}},
                }
            )
        )
        raw = checkout.as_stripe_checkout_session()
        self.assertEqual(raw["mode"], "subscription")
        self.assertEqual(raw["customer"], user.stripe_id)
        self.assertEqual(raw["line_items"], [{"price": "price_pro_monthly", "quantity": 5}])
        self.assertEqual(raw["subscription_data"]["trial_end"], int(trial_end.timestamp()))
        self.assertEqual(
            raw["subscription_data"]["metadata"],
            {"type": "pro", "team": "core", "source": "pricing_page"},
        )


class TestCheckoutWithTaxes(CashierTestCase):
    calculate_taxes = True

    async def test_checkout_enables_automatic_tax(self) -> None:
        user = await self.create_user()
        checkout = await user.checkout("price_taxed")
        self.assertEqual(
            checkout.as_stripe_checkout_session()["automatic_tax"],
            {"enabled": True},
        )
