from typing import Any

from .._internal import stripe_get
from ..exceptions import InvalidPaymentMethod


class PaymentMethod:
    def __init__(self, owner: Any, payment_method: Any) -> None:
        customer = stripe_get(payment_method, "customer")
        if customer is None:
            raise InvalidPaymentMethod("The payment method is not attached to a customer.")
        if customer != owner.stripe_id:
            raise InvalidPaymentMethod.invalid_owner(payment_method, owner)
        self._owner = owner
        self._payment_method = payment_method

    @property
    def id(self) -> str:
        return str(stripe_get(self._payment_method, "id", ""))

    @property
    def type(self) -> str:
        return str(stripe_get(self._payment_method, "type", ""))

    def owner(self) -> Any:
        return self._owner

    async def delete(self) -> None:
        await self._owner.delete_payment_method(self._payment_method)

    def as_stripe_payment_method(self) -> Any:
        return self._payment_method

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._payment_method, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


__all__ = ["PaymentMethod"]
