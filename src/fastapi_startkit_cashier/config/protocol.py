from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class DatabaseTablesSettings(Protocol):
    @property
    def customers(self) -> str: ...

    @property
    def subscriptions(self) -> str: ...

    @property
    def subscription_items(self) -> str: ...


@runtime_checkable
class WebhookSettings(Protocol):
    @property
    def secret(self) -> str | None: ...

    @property
    def tolerance(self) -> int: ...


@runtime_checkable
class CashierSettings(Protocol):
    @property
    def key(self) -> str | None: ...

    @property
    def secret(self) -> str | None: ...

    @property
    def path(self) -> str: ...

    @property
    def currency(self) -> str: ...

    @property
    def currency_locale(self) -> str: ...

    @property
    def customer_model(self) -> Any: ...

    @property
    def foreign_key(self) -> str: ...

    @property
    def calculate_taxes(self) -> bool: ...

    @property
    def register_routes(self) -> bool: ...

    @property
    def webhook(self) -> WebhookSettings: ...

    @property
    def tables(self) -> DatabaseTablesSettings: ...

    @property
    def connection(self) -> str | None: ...


DatabaseTablesConfigProtocol = DatabaseTablesSettings
WebhookConfigProtocol = WebhookSettings
CashierConfigProtocol = CashierSettings

__all__ = [
    "CashierConfigProtocol",
    "CashierSettings",
    "DatabaseTablesConfigProtocol",
    "DatabaseTablesSettings",
    "WebhookConfigProtocol",
    "WebhookSettings",
]
