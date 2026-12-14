import unittest
from datetime import datetime, timezone

from fastapi_startkit_cashier import SubscriptionUpdateFailure

from .base import CashierTestCase


class TestMetersAndMultiPrice(CashierTestCase):
    async def test_report_meter_event_and_summaries(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        ts = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)

        event = await user.report_meter_event(
            "api_requests",
            payload={"value": "42"},
            identifier="evt_001",
            timestamp=ts,
        )
        self.assertEqual(event["event_name"], "api_requests")
        self.assertEqual(event["identifier"], "evt_001")
        self.assertEqual(event["payload"]["stripe_customer_id"], user.stripe_id)
        self.assertEqual(event["payload"]["value"], "42")

        start = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 6, 2, 0, 0, tzinfo=timezone.utc)
        self.fake_stripe.seed_meter_event_summary(
            "mtr_123",
            aggregated_value=42.0,
            start_time=int(start.timestamp()),
            end_time=int(end.timestamp()),
        )
        summaries = await user.meter_event_summaries("mtr_123", start_time=start, end_time=end)
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["aggregated_value"], 42.0)

    async def test_metered_price_builder_and_report_usage(self) -> None:
        user = await self.create_user()
        sub = await user.new_subscription("default", "price_base").metered_price("price_metered").create("pm_card_visa")
        sub_call = next(call for call in self.fake_stripe.calls if call["method"] == "subscriptions.create")
        items_by_price = {entry["price"]: entry for entry in sub_call["params"]["items"]}
        self.assertEqual(items_by_price["price_base"]["quantity"], 1)
        self.assertNotIn("quantity", items_by_price["price_metered"])

        self.assertTrue(await sub.has_multiple_prices())
        self.assertIsNone(sub.stripe_price)
        metered_item = await sub.find_item_or_fail("price_metered")
        self.assertIsNone(metered_item.quantity)

        record = await metered_item.report_usage(quantity=15, action="increment")
        self.assertEqual(record["quantity"], 15)
        self.assertEqual(record["action"], "increment")
        self.assertEqual(len(self.fake_stripe.usage_records_store[metered_item.stripe_id]), 1)

        metered_item.set_attribute("meter_event_name", "tokens_used")
        await metered_item.save()
        meter_event = await metered_item.report_usage(quantity=250)
        self.assertEqual(meter_event["event_name"], "tokens_used")
        self.assertEqual(meter_event["payload"]["value"], "250")

    async def test_add_remove_price_and_multi_price_swap(self) -> None:
        user = await self.create_user()
        sub = await user.new_subscription("default", "price_base").create("pm_card_visa")
        self.assertTrue(await sub.has_single_price())

        with self.assertRaises(SubscriptionUpdateFailure):
            await sub.remove_price("price_base")

        await sub.add_price("price_addon", quantity=3)
        self.assertTrue(await sub.has_multiple_prices())
        self.assertIsNone(sub.stripe_price)
        self.assertIsNone(sub.quantity)
        addon_item = await sub.find_item_or_fail("price_addon")
        self.assertEqual(addon_item.quantity, 3)

        with self.assertRaises(SubscriptionUpdateFailure):
            await sub.add_price("price_addon")

        await sub.add_price_and_invoice("price_support", quantity=1)
        await sub.add_metered_price("price_usage")
        self.assertEqual(len(await sub.items()), 4)

        await sub.remove_price("price_support")
        await sub.remove_price("price_usage")
        await sub.remove_price("price_addon")
        self.assertTrue(await sub.has_single_price())
        self.assertEqual(sub.stripe_price, "price_base")
        self.assertEqual(sub.quantity, 1)

        await sub.swap(["price_enterprise", "price_seats"])
        self.assertTrue(await sub.has_multiple_prices())
        self.assertTrue(await sub.has_price("price_enterprise"))
        self.assertTrue(await sub.has_price("price_seats"))
        self.assertFalse(await sub.has_price("price_base"))

        await sub.swap({"price_enterprise": {"quantity": 5}, "price_priority": {"quantity": 2}})
        ent_item = await sub.find_item_or_fail("price_enterprise")
        prio_item = await sub.find_item_or_fail("price_priority")
        self.assertEqual(ent_item.quantity, 5)
        self.assertEqual(prio_item.quantity, 2)
        self.assertEqual(len(await sub.items()), 2)

        with self.assertRaises(ValueError):
            await sub.find_item_or_fail("price_nonexistent")


if __name__ == "__main__":
    unittest.main()
