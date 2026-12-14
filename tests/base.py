import tempfile
import unittest
from pathlib import Path
from typing import Any

from fastapi_startkit.application import Application
from fastapi_startkit.events import EventServiceProvider
from fastapi_startkit.fastapi.providers.fastapi_provider import FastAPIProvider
from fastapi_startkit.masoniteorm.config.config import SQLiteConfig
from fastapi_startkit.masoniteorm.config.database import DatabaseConfig
from fastapi_startkit.masoniteorm.models import Model
from fastapi_startkit.masoniteorm.providers.DatabaseProvider import DatabaseProvider

from fastapi_startkit_cashier import Billable, Cashier, CashierConfig, CashierProvider, WebhookConfig
from fastapi_startkit_cashier.migrations import (
    AddCustomerColumns,
    CreateSubscriptionItemsTable,
    CreateSubscriptionsTable,
)
from fastapi_startkit_cashier.testing import FakeStripeClient


class User(Billable, Model):
    __table__ = "users"
    __fillable__ = ["name", "email", "stripe_id", "pm_type", "pm_last_four", "trial_ends_at"]


class CashierTestCase(unittest.IsolatedAsyncioTestCase):
    webhook_secret: str | None = "whsec_test_secret"
    calculate_taxes: bool = False
    register_routes: bool = True

    async def asyncSetUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._temp_dir.name)
        db_config = DatabaseConfig(
            default="main",
            connections={
                "main": SQLiteConfig(database=str(self.tmp_path / "test.sqlite")),
                "billing": SQLiteConfig(database=str(self.tmp_path / "billing.sqlite")),
            },
        )
        self.cashier_config = CashierConfig(
            key="pk_test_123",
            secret="sk_test_123",
            customer_model=User,
            calculate_taxes=self.calculate_taxes,
            register_routes=self.register_routes,
            webhook=WebhookConfig(secret=self.webhook_secret, tolerance=300),
        )
        self.app = Application(
            base_path=self.tmp_path,
            providers=[
                FastAPIProvider,
                (DatabaseProvider, db_config),
                EventServiceProvider,
                (CashierProvider, self.cashier_config),
            ],
        )
        self.fake_stripe = FakeStripeClient()
        Cashier.set_stripe_client(self.fake_stripe)
        await self._migrate_schema()

    async def asyncTearDown(self) -> None:
        if self.app.has("cashier"):
            self.app.make("cashier").reset_stripe_client()
        self._temp_dir.cleanup()

    async def _migrate_schema(self) -> None:
        schema = self.app.make("db").get_schema_builder().on("main")
        async with await schema.create("users") as table:
            table.big_increments("id")
            table.string("name", 255)
            table.string("email", 255)
            table.timestamps()
        await AddCustomerColumns("main", schema).up()
        await CreateSubscriptionsTable("main", schema).up()
        await CreateSubscriptionItemsTable("main", schema).up()

    async def create_user(self, name: str = "Ada Lovelace", email: str = "ada@example.com", **extra: Any) -> User:
        return await User.create({"name": name, "email": email, **extra})
