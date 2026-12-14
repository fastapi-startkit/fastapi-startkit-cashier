import os
from typing import Any

from cleo.helpers import option
from fastapi_startkit.console import Command

from .._internal import stripe_get
from ..manager import CashierManager

DEFAULT_WEBHOOK_EVENTS: list[str] = [
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "customer.updated",
    "customer.deleted",
    "payment_method.automatically_updated",
    "invoice.payment_action_required",
    "invoice.payment_succeeded",
]


class CashierWebhookCommand(Command):
    name = "cashier:webhook"
    description = "Create the Stripe webhook to interact with Cashier."

    options = [
        option("url", description="The URL endpoint for the webhook", flag=False),
        option("api-version", description="The Stripe API version the webhook should use", flag=False),
        option("disabled", description="Immediately disable the webhook after creation", flag=True),
    ]

    def handle(self) -> int:
        manager: CashierManager = self.container.make("cashier")
        url = self._resolve_url(manager)
        params: dict[str, Any] = {
            "enabled_events": list(DEFAULT_WEBHOOK_EVENTS),
            "url": url,
        }
        api_version = self.option("api-version")
        if api_version:
            params["api_version"] = str(api_version)
        client = manager.stripe()
        endpoint = client.v1.webhook_endpoints.create(params=params)
        endpoint_id = str(stripe_get(endpoint, "id", ""))
        endpoint_url = str(stripe_get(endpoint, "url", url))
        signing_secret = stripe_get(endpoint, "secret")
        if self.option("disabled") and endpoint_id:
            client.v1.webhook_endpoints.update(endpoint_id, params={"disabled": True})
        self.line(f"<info>The Stripe webhook was created successfully:</info> {endpoint_url}")
        if signing_secret:
            self.line(f"<info>STRIPE_WEBHOOK_SECRET=</info>{signing_secret}")
        if self.option("disabled"):
            self.line("<comment>The Stripe webhook was disabled as requested.</comment>")
        return 0

    def _resolve_url(self, manager: CashierManager) -> str:
        explicit_url = self.option("url")
        if explicit_url:
            return str(explicit_url)
        base_url: str | None = None
        if self.container.has("config"):
            config_repo = self.container.make("config")
            configured = config_repo.get("app.url")
            if configured:
                base_url = str(configured)
        if not base_url:
            base_url = os.environ.get("APP_URL") or "http://localhost:8000"
        path = manager.config.path.strip("/")
        if path:
            return f"{base_url.rstrip('/')}/{path}/webhook"
        return f"{base_url.rstrip('/')}/webhook"


__all__ = [
    "CashierWebhookCommand",
    "DEFAULT_WEBHOOK_EVENTS",
]
