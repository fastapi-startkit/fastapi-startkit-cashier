from dataclasses import dataclass, field
from typing import Any, cast

from fastapi_startkit.environment import env


@dataclass
class DatabaseTablesConfig:
    customers: str = env("CASHIER_CUSTOMERS_TABLE", "users")
    subscriptions: str = env("CASHIER_SUBSCRIPTIONS_TABLE", "subscriptions")
    subscription_items: str = env("CASHIER_SUBSCRIPTION_ITEMS_TABLE", "subscription_items")


@dataclass
class WebhookConfig:
    secret: str | None = cast(str | None, env("STRIPE_WEBHOOK_SECRET", None))
    tolerance: int = env("STRIPE_WEBHOOK_TOLERANCE", 300)


@dataclass
class CashierConfig:
    key: str | None = cast(str | None, env("STRIPE_KEY", None))
    secret: str | None = cast(str | None, env("STRIPE_SECRET", None))
    path: str = env("CASHIER_PATH", "/stripe")
    currency: str = env("CASHIER_CURRENCY", "usd")
    currency_locale: str = env("CASHIER_CURRENCY_LOCALE", "en")
    customer_model: Any = None
    foreign_key: str = env("CASHIER_FOREIGN_KEY", "user_id")
    calculate_taxes: bool = env("CASHIER_CALCULATE_TAXES", False)
    register_routes: bool = True
    webhook: WebhookConfig = field(default_factory=WebhookConfig)
    tables: DatabaseTablesConfig = field(default_factory=DatabaseTablesConfig)
    connection: str | None = cast(str | None, env("CASHIER_DB_CONNECTION", None))


__all__ = [
    "CashierConfig",
    "DatabaseTablesConfig",
    "WebhookConfig",
]
