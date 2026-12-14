from typing import Any

from .._internal import cashier_manager, stripe_get
from ..exceptions import IncompletePayment


class Payment:
    def __init__(self, payment_intent: Any) -> None:
        self._payment_intent = payment_intent

    @property
    def id(self) -> str:
        return str(stripe_get(self._payment_intent, "id", ""))

    @property
    def raw_amount(self) -> int:
        return int(stripe_get(self._payment_intent, "amount", 0))

    @property
    def currency(self) -> str:
        return str(stripe_get(self._payment_intent, "currency", "usd"))

    @property
    def client_secret(self) -> str | None:
        return stripe_get(self._payment_intent, "client_secret")

    @property
    def status(self) -> str:
        return str(stripe_get(self._payment_intent, "status", ""))

    def amount(self) -> str:
        return cashier_manager().format_amount(self.raw_amount, self.currency)

    def requires_payment_method(self) -> bool:
        return self.status == "requires_payment_method"

    def requires_action(self) -> bool:
        return self.status == "requires_action"

    def requires_confirmation(self) -> bool:
        return self.status == "requires_confirmation"

    def requires_capture(self) -> bool:
        return self.status == "requires_capture"

    def is_succeeded(self) -> bool:
        return self.status == "succeeded"

    def is_processing(self) -> bool:
        return self.status == "processing"

    def is_canceled(self) -> bool:
        return self.status == "canceled"

    def validate(self) -> None:
        if self.requires_payment_method():
            raise IncompletePayment.payment_failure(self)
        if self.requires_action():
            raise IncompletePayment.payment_action_required(self)

    def as_stripe_payment_intent(self) -> Any:
        return self._payment_intent

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._payment_intent, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


__all__ = ["Payment"]
