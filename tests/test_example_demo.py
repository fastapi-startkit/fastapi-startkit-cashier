import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from examples.demo import User, create_app
from fastapi_startkit_cashier import Cashier, CashierConfig, WebhookConfig
from fastapi_startkit_cashier.migrations import (
    AddCustomerColumns,
    CreateSubscriptionItemsTable,
    CreateSubscriptionsTable,
)
from fastapi_startkit_cashier.testing import FakeStripeClient


class TestExampleDemoApp(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._temp_dir.name)
        self.demo_app = create_app(
            base_path=self.tmp_path,
            database_path=str(self.tmp_path / "demo.sqlite"),
            cashier_config=CashierConfig(
                key="pk_test_demo",
                secret="sk_test_demo",
                customer_model=User,
                webhook=WebhookConfig(secret="whsec_demo", tolerance=300),
            ),
        )
        self.fake_stripe = FakeStripeClient()
        Cashier.set_stripe_client(self.fake_stripe)
        schema = self.demo_app.make("db").get_schema_builder().on("main")
        async with await schema.create("users") as table:
            table.big_increments("id")
            table.string("name", 255)
            table.string("email", 255)
            table.timestamps()
        await AddCustomerColumns("main", schema).up()
        await CreateSubscriptionsTable("main", schema).up()
        await CreateSubscriptionItemsTable("main", schema).up()

    async def asyncTearDown(self) -> None:
        if self.demo_app.has("cashier"):
            self.demo_app.make("cashier").reset_stripe_client()
        self._temp_dir.cleanup()

    async def test_demo_routes_work_end_to_end(self) -> None:
        user = await User.create({"name": "Demo User", "email": "demo@example.com"})
        client = TestClient(self.demo_app.fastapi)

        settings_resp = client.get("/billing/settings")
        self.assertEqual(settings_resp.status_code, 200)
        self.assertEqual(settings_resp.json()["currency"], "usd")

        sub_resp = client.post(
            "/billing/subscribe",
            json={
                "user_id": user.id,
                "price_id": "price_pro",
                "payment_method": "pm_card_visa",
                "coupon": "WELCOME10",
            },
        )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertEqual(sub_resp.json()["stripe_price"], "price_pro")

        checkout_resp = client.post(
            "/billing/checkout",
            json={
                "user_id": user.id,
                "price_id": "price_pro",
                "success_url": "https://example.com/ok",
                "cancel_url": "https://example.com/no",
                "allow_promotion_codes": True,
                "collect_tax_ids": True,
            },
        )
        self.assertEqual(checkout_resp.status_code, 200)
        self.assertIn("https://checkout.stripe.com", checkout_resp.json()["url"])

        portal_resp = client.get(f"/billing/portal/{user.id}", follow_redirects=False)
        self.assertEqual(portal_resp.status_code, 303)
        self.assertIn("https://billing.stripe.com", portal_resp.headers["location"])


if __name__ == "__main__":
    unittest.main()
