from datetime import datetime
from typing import Any

from .._internal import cashier_manager, from_timestamp, stripe_get


class CustomerBalanceTransaction:
    def __init__(self, owner: Any, transaction: Any) -> None:
        self._owner = owner
        self._transaction = transaction

    @property
    def id(self) -> str:
        return str(stripe_get(self._transaction, "id", ""))

    @property
    def type(self) -> str | None:
        return stripe_get(self._transaction, "type")

    @property
    def description(self) -> str | None:
        return stripe_get(self._transaction, "description")

    @property
    def currency(self) -> str:
        return str(stripe_get(self._transaction, "currency") or cashier_manager().config.currency)

    @property
    def invoice_id(self) -> str | None:
        invoice = stripe_get(self._transaction, "invoice")
        if invoice is None:
            return None
        if isinstance(invoice, str):
            return invoice
        extracted = stripe_get(invoice, "id")
        return str(extracted) if extracted is not None else None

    def raw_amount(self) -> int:
        return int(stripe_get(self._transaction, "amount", 0))

    def amount(self) -> str:
        return cashier_manager().format_amount(self.raw_amount(), self.currency)

    def raw_ending_balance(self) -> int:
        return int(stripe_get(self._transaction, "ending_balance", 0))

    def ending_balance(self) -> str:
        return cashier_manager().format_amount(self.raw_ending_balance(), self.currency)

    def created(self) -> datetime | None:
        return from_timestamp(stripe_get(self._transaction, "created"))

    def as_stripe_customer_balance_transaction(self) -> Any:
        return self._transaction

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._transaction, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


__all__ = ["CustomerBalanceTransaction"]
