import json
import unittest

from fastapi_startkit_cashier import (
    Coupon,
    Discount,
    InvalidCoupon,
    PromotionCode,
    SubscriptionUpdateFailure,
)
from fastapi_startkit_cashier.testing import StripeObject

from .base import CashierTestCase


class TestDiscounts(CashierTestCase):
    async def test_coupon_promotion_code_and_discount_wrappers(self) -> None:
        percent_coupon = Coupon(
            StripeObject(
                {
                    "id": "SAVE20",
                    "name": "Save 20%",
                    "percent_off": 20.0,
                    "duration": "repeating",
                    "duration_in_months": 3,
                    "valid": True,
                }
            )
        )
        self.assertEqual(percent_coupon.id, "SAVE20")
        self.assertEqual(percent_coupon.name, "Save 20%")
        self.assertTrue(percent_coupon.is_percentage())
        self.assertEqual(percent_coupon.percent_off(), 20.0)
        self.assertIsNone(percent_coupon.raw_amount_off())
        self.assertIsNone(percent_coupon.amount_off())
        self.assertEqual(percent_coupon.duration, "repeating")
        self.assertEqual(percent_coupon.duration_in_months, 3)
        self.assertTrue(percent_coupon.valid)
        self.assertIsNotNone(percent_coupon.as_stripe_coupon())

        fixed_coupon = Coupon(
            StripeObject(
                {
                    "id": "OFF500",
                    "amount_off": 500,
                    "currency": "usd",
                    "duration": "once",
                    "valid": True,
                }
            )
        )
        self.assertFalse(fixed_coupon.is_percentage())
        self.assertEqual(fixed_coupon.raw_amount_off(), 500)
        self.assertEqual(fixed_coupon.amount_off(), "$5.00")

        promo = PromotionCode(
            StripeObject(
                {
                    "id": "promo_123",
                    "code": "SPRING20",
                    "active": True,
                    "coupon": fixed_coupon.as_stripe_coupon(),
                }
            )
        )
        self.assertEqual(promo.id, "promo_123")
        self.assertEqual(promo.code, "SPRING20")
        self.assertTrue(promo.active)
        self.assertEqual(promo.coupon().id, "OFF500")
        self.assertIsNotNone(promo.as_stripe_promotion_code())

        discount = Discount(
            StripeObject(
                {
                    "id": "di_123",
                    "coupon": fixed_coupon.as_stripe_coupon(),
                    "promotion_code": promo.as_stripe_promotion_code(),
                    "start": 1700000000,
                    "end": 1702592000,
                }
            )
        )
        self.assertEqual(discount.id, "di_123")
        self.assertEqual(discount.coupon().id, "OFF500")
        self.assertEqual(discount.promotion_code_id, "promo_123")
        wrapped_promo = discount.promotion_code()
        self.assertIsNotNone(wrapped_promo)
        assert wrapped_promo is not None
        self.assertEqual(wrapped_promo.code, "SPRING20")
        self.assertIsNotNone(discount.start())
        self.assertIsNotNone(discount.end())
        self.assertIsNotNone(discount.as_stripe_discount())

    async def test_subscription_builder_coupon_promo_and_checkout_discounts(self) -> None:
        self.fake_stripe.seed_coupon("SAVE25", percent_off=25.0)
        self.fake_stripe.seed_promotion_code("promo_spring", code="SPRING25", coupon_id="SAVE25")
        user = await self.create_user()

        sub = await user.new_subscription("default", "price_pro").with_coupon("SAVE25").create("pm_card_visa")
        discount = await sub.discount()
        self.assertIsNotNone(discount)
        assert discount is not None
        self.assertEqual(discount.coupon().id, "SAVE25")
        self.assertEqual(discount.coupon().percent_off(), 25.0)

        checkout_with_promo = await (
            user.new_subscription("secondary", "price_pro")
            .with_promotion_code("promo_spring")
            .checkout(session_options={"success_url": "https://example.com/ok", "cancel_url": "https://example.com/no"})
        )
        self.assertEqual(checkout_with_promo.discounts, [{"promotion_code": "promo_spring"}])

        checkout_allow_promo = await (
            user.new_subscription("tertiary", "price_pro")
            .allow_promotion_codes()
            .checkout(session_options={"success_url": "https://example.com/ok", "cancel_url": "https://example.com/no"})
        )
        self.assertTrue(checkout_allow_promo.allow_promotion_codes)

    async def test_subscription_apply_coupon_and_promotion_code(self) -> None:
        self.fake_stripe.seed_coupon("VIP50", percent_off=50.0)
        self.fake_stripe.seed_promotion_code("promo_vip", code="VIP50CODE", coupon_id="VIP50")
        self.fake_stripe.invalid_coupons.add("BAD_COUPON")
        self.fake_stripe.invalid_coupons.add("promo_bad")
        user = await self.create_user()
        sub = await user.new_subscription("default", "price_monthly").create("pm_card_visa")

        await sub.apply_coupon("VIP50")
        discounts = await sub.discounts()
        self.assertEqual(len(discounts), 1)
        self.assertEqual(discounts[0].coupon().id, "VIP50")

        await sub.apply_promotion_code("promo_vip")
        discount = await sub.discount()
        self.assertIsNotNone(discount)
        assert discount is not None
        self.assertEqual(discount.promotion_code_id, "promo_vip")

        with self.assertRaises(InvalidCoupon):
            await sub.apply_coupon("BAD_COUPON")
        with self.assertRaises(InvalidCoupon):
            await sub.apply_promotion_code("promo_bad")

        sub.set_attribute("stripe_status", "incomplete")
        await sub.save()
        with self.assertRaises(SubscriptionUpdateFailure):
            await sub.apply_coupon("VIP50")
        with self.assertRaises(SubscriptionUpdateFailure):
            await sub.apply_promotion_code("promo_vip")

    async def test_billable_promotion_code_lookup_and_customer_discounts(self) -> None:
        self.fake_stripe.seed_coupon("LAUNCH10", amount_off=1000, currency="usd")
        self.fake_stripe.seed_promotion_code("promo_active", code="LAUNCH10", coupon_id="LAUNCH10", active=True)
        self.fake_stripe.seed_promotion_code("promo_old", code="EXPIRED10", coupon_id="LAUNCH10", active=False)
        self.fake_stripe.invalid_coupons.add("NO_SUCH")
        user = await self.create_user()

        self.assertEqual(await user.discounts(), [])
        self.assertIsNone(await user.discount())

        found = await user.find_promotion_code("LAUNCH10")
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.id, "promo_active")
        self.assertEqual(found.coupon().amount_off(), "$10.00")

        self.assertIsNotNone(await user.find_active_promotion_code("LAUNCH10"))
        self.assertIsNotNone(await user.find_promotion_code("EXPIRED10"))
        self.assertIsNone(await user.find_active_promotion_code("EXPIRED10"))
        self.assertIsNone(await user.find_promotion_code("MISSING"))

        await user.create_as_stripe_customer()
        await user.apply_coupon("LAUNCH10")
        customer_discount = await user.discount()
        self.assertIsNotNone(customer_discount)
        assert customer_discount is not None
        self.assertEqual(customer_discount.coupon().id, "LAUNCH10")

        await user.apply_promotion_code("promo_active")
        customer_discounts = await user.discounts()
        self.assertEqual(len(customer_discounts), 1)
        self.assertEqual(customer_discounts[0].promotion_code_id, "promo_active")

        with self.assertRaises(InvalidCoupon):
            await user.apply_coupon("NO_SUCH")
        with self.assertRaises(InvalidCoupon):
            await user.apply_promotion_code("NO_SUCH")

    async def test_invalid_coupon_renders_400_via_exception_manager(self) -> None:
        manager = self.app.exception_manager
        exc = InvalidCoupon.inactive("OLD20")
        self.assertFalse(manager.should_report(exc))
        response = await manager.render(exc, {})
        self.assertEqual(response.status_code, 400)
        body = json.loads(response.body)
        self.assertEqual(body["error"], "InvalidCoupon")


if __name__ == "__main__":
    unittest.main()
