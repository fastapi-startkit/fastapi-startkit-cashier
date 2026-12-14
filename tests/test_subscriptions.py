from datetime import timedelta

from fastapi_startkit_cashier import (
    IncompletePayment,
    Payment,
    PaymentActionRequired,
    PaymentFailure,
    SubscriptionUpdateFailure,
)
from fastapi_startkit_cashier._internal import utc_now
from tests.base import CashierTestCase


class TestSubscriptions(CashierTestCase):
    async def test_create_subscription_and_status_helpers(self) -> None:
        user = await self.create_user()
        self.fake_stripe.price_products["price_pro"] = "prod_pro"
        self.fake_stripe.seed_payment_method("pm_card_visa")
        sub = (
            await user.new_subscription("default", "price_pro")
            .quantity(3)
            .with_metadata({"plan": "pro"})
            .no_prorate()
            .create("pm_card_visa")
        )
        self.assertTrue(sub.valid())
        self.assertTrue(sub.active())
        self.assertTrue(sub.recurring())
        self.assertFalse(sub.on_trial())
        self.assertFalse(sub.canceled())
        self.assertFalse(sub.ended())
        self.assertFalse(sub.on_grace_period())
        self.assertFalse(sub.incomplete())
        self.assertFalse(sub.past_due())
        self.assertEqual(sub.stripe_price, "price_pro")
        self.assertEqual(sub.quantity, 3)
        self.assertTrue(await sub.has_price("price_pro"))
        self.assertTrue(await sub.has_product("prod_pro"))
        self.assertTrue(await sub.has_single_price())
        self.assertFalse(await sub.has_multiple_prices())
        self.assertTrue(await user.subscribed("default"))
        self.assertTrue(await user.subscribed("default", "price_pro"))
        self.assertTrue(await user.subscribed_to_price("price_pro"))
        self.assertTrue(await user.subscribed_to_product("prod_pro"))
        owner = await sub.owner()
        self.assertEqual(owner.id, user.id)

    async def test_trials_and_generic_trial(self) -> None:
        future = utc_now() + timedelta(days=10)
        user = await self.create_user(trial_ends_at=future)
        self.assertTrue(user.on_generic_trial())
        self.assertTrue(await user.on_trial())
        self.assertFalse(await user.has_expired_trial())
        self.assertIsNotNone(await user.trial_ends_at_for())
        sub = await user.new_subscription("default", "price_basic").trial_days(14).add()
        self.assertTrue(sub.on_trial())
        self.assertTrue(sub.valid())
        self.assertTrue(await user.on_trial("default", "price_basic"))
        extended = utc_now() + timedelta(days=30)
        await sub.extend_trial(extended)
        self.assertTrue(sub.on_trial())
        await sub.end_trial()
        self.assertFalse(sub.on_trial())
        past = utc_now() - timedelta(days=2)
        sub.set_attribute("trial_ends_at", past)
        await sub.save()
        self.assertTrue(sub.has_expired_trial())
        sub.skip_trial()
        self.assertIsNone(sub.trial_ends_at)

    async def test_quantities_swaps_and_subscription_items(self) -> None:
        user = await self.create_user()
        self.fake_stripe.price_products["price_a"] = "prod_a"
        self.fake_stripe.price_products["price_b"] = "prod_b"
        sub = await user.new_subscription("default", "price_a").add()
        await sub.increment_quantity(2)
        self.assertEqual(sub.quantity, 3)
        await sub.decrement_quantity(1)
        self.assertEqual(sub.quantity, 2)
        await sub.swap_and_invoice("price_b")
        self.assertEqual(sub.stripe_price, "price_b")
        self.assertTrue(await sub.has_price("price_b"))
        items = await sub.items()
        self.assertEqual(len(items), 1)
        item = items[0]
        await item.no_prorate().increment_quantity(3)
        self.assertEqual(item.quantity, 5)
        await item.prorate().decrement_quantity(2)
        self.assertEqual(item.quantity, 3)
        await item.swap_and_invoice("price_a")
        self.assertEqual(item.stripe_price, "price_a")
        await sub.swap(["price_a", "price_b"])
        self.assertTrue(await sub.has_multiple_prices())
        self.assertTrue(await sub.has_price("price_a"))
        self.assertTrue(await sub.has_price("price_b"))
        await sub.increment_quantity(4, price="price_b")
        item_b = await sub.find_item_or_fail("price_b")
        self.assertEqual(item_b.quantity, 5)

    async def test_cancel_grace_period_resume_and_cancel_now(self) -> None:
        user = await self.create_user()
        sub = await user.new_subscription("default", "price_pro").add()
        await sub.cancel()
        self.assertTrue(sub.canceled())
        self.assertTrue(sub.on_grace_period())
        self.assertTrue(sub.valid())
        self.assertFalse(sub.ended())
        await sub.resume()
        self.assertFalse(sub.canceled())
        self.assertFalse(sub.on_grace_period())
        with self.assertRaises(ValueError):
            await sub.resume()
        future_cancel = utc_now() + timedelta(days=5)
        await sub.cancel_at(future_cancel)
        self.assertTrue(sub.on_grace_period())
        await sub.cancel_now_and_invoice()
        self.assertTrue(sub.canceled())
        self.assertTrue(sub.ended())
        self.assertFalse(sub.valid())
        await sub.sync_stripe_status()
        self.assertEqual(sub.stripe_status, "canceled")

    async def test_create_and_send_invoice_and_anchor_billing_cycle(self) -> None:
        user = await self.create_user()
        anchor = utc_now() + timedelta(days=15)
        sub = (
            await user.new_subscription("default", "price_enterprise")
            .anchor_billing_cycle_on(anchor)
            .skip_trial()
            .proration_behavior("always_invoice")
            .create_and_send_invoice()
        )
        self.assertTrue(sub.valid())
        create_call = next(call for call in self.fake_stripe.calls if call["method"] == "subscriptions.create")
        self.assertEqual(create_call["params"]["collection_method"], "send_invoice")
        self.assertEqual(create_call["params"]["days_until_due"], 30)
        self.assertEqual(create_call["params"]["trial_end"], "now")

    async def test_incomplete_payment_raises_sca_and_failure_exceptions(self) -> None:
        user = await self.create_user()
        self.fake_stripe.next_subscription_status = "incomplete"
        self.fake_stripe.next_payment_intent_status = "requires_action"
        with self.assertRaises(PaymentActionRequired) as ctx:
            await user.new_subscription("default", "price_pro").add()
        self.assertIsInstance(ctx.exception, IncompletePayment)
        self.assertIsInstance(ctx.exception.payment, Payment)
        self.assertTrue(ctx.exception.payment.requires_action())
        self.assertEqual(ctx.exception.payment.amount(), "$10.00")
        self.assertIsNotNone(ctx.exception.payment.client_secret)
        incomplete_sub = await user.subscription("default")
        assert incomplete_sub is not None
        self.assertTrue(incomplete_sub.incomplete())
        with self.assertRaises(SubscriptionUpdateFailure):
            await incomplete_sub.swap("price_other")
        with self.assertRaises(SubscriptionUpdateFailure):
            await incomplete_sub.update_quantity(2)

        user2 = await self.create_user(email="fail@example.com")
        self.fake_stripe.next_subscription_status = "incomplete"
        self.fake_stripe.next_payment_intent_status = "requires_payment_method"
        with self.assertRaises(PaymentFailure) as fail_ctx:
            await user2.new_subscription("default", "price_pro").add()
        self.assertTrue(fail_ctx.exception.payment.requires_payment_method())
