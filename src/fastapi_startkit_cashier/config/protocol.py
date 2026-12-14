from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class DatabaseTablesConfigProtocol(Protocol):
    @property
    def customers(self) -> str: ...

    @property
    def subscriptions(self) -> str: ...

    @property
    def subscription_items(self) -> str: ...


@runtime_checkable
class WebhookConfigProtocol(Protocol):
    @property
    def secret(self) -> str | None: ...

    @property
    def tolerance(self) -> int: ...


@runtime_checkable
class CashierConfigProtocol(Protocol):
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
    def webhook(self) -> WebhookConfigProtocol: ...

    @property
    def tables(self) -> DatabaseTablesConfigProtocol: ...

    @property
    def connection(self) -> str | None: ...


__all__ = [
    "CashierConfigProtocol",
    "DatabaseTablesConfigProtocol",
    "WebhookConfigProtocol",
]
