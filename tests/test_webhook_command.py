import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from fastapi_startkit.application import Application
from fastapi_startkit.fastapi.providers.fastapi_provider import FastAPIProvider

from fastapi_startkit_cashier import (
    DEFAULT_WEBHOOK_EVENTS,
    Cashier,
    CashierConfig,
    CashierProvider,
)
from fastapi_startkit_cashier.testing import FakeStripeClient


class TestCashierWebhookCommand(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._temp_dir.name)
        self.app = Application(
            base_path=self.tmp_path,
            providers=[
                FastAPIProvider,
                (CashierProvider, CashierConfig(secret="sk_test_123", path="/billing/stripe")),
            ],
        )
        self.fake_stripe = FakeStripeClient()
        Cashier.set_stripe_client(self.fake_stripe)

    def tearDown(self) -> None:
        if self.app.has("cashier"):
            self.app.make("cashier").reset_stripe_client()
        self._temp_dir.cleanup()

    def test_command_is_registered(self) -> None:
        names = {command.name for command in self.app.commands}
        self.assertIn("cashier:webhook", names)

    def test_creates_webhook_with_default_url_from_config(self) -> None:
        self.app.make("config").set("app.url", "https://billing.example.com/")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            status = self.app.run("cashier:webhook")
        self.assertEqual(status, 0)
        output = buffer.getvalue()
        self.assertIn("https://billing.example.com/billing/stripe/webhook", output)
        self.assertIn("STRIPE_WEBHOOK_SECRET=whsec_", output)
        self.assertEqual(len(self.fake_stripe.webhook_endpoints_store), 1)
        endpoint = next(iter(self.fake_stripe.webhook_endpoints_store.values()))
        self.assertEqual(endpoint["url"], "https://billing.example.com/billing/stripe/webhook")
        self.assertEqual(endpoint["enabled_events"], DEFAULT_WEBHOOK_EVENTS)
        self.assertEqual(endpoint["status"], "enabled")

    def test_creates_webhook_with_explicit_url_api_version_and_disabled(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            status = self.app.run(
                "cashier:webhook",
                "--url=https://hooks.example.com/stripe --api-version=2025-01-27.acacia --disabled",
            )
        self.assertEqual(status, 0)
        output = buffer.getvalue()
        self.assertIn("https://hooks.example.com/stripe", output)
        self.assertIn("STRIPE_WEBHOOK_SECRET=whsec_", output)
        self.assertIn("disabled", output)
        endpoint = next(iter(self.fake_stripe.webhook_endpoints_store.values()))
        self.assertEqual(endpoint["url"], "https://hooks.example.com/stripe")
        self.assertEqual(endpoint["api_version"], "2025-01-27.acacia")
        self.assertEqual(endpoint["status"], "disabled")
