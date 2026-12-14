from typing import Any

from .._internal import cashier_manager, stripe_get


class Tax:
    def __init__(self, amount: int, currency: str, tax_rate: Any, inclusive: bool = False) -> None:
        self._amount = amount
        self._currency = currency
        self._tax_rate = tax_rate
        self._inclusive = inclusive

    @classmethod
    def from_stripe_tax_amount(cls, tax_amount: Any, currency: str) -> "Tax":
        amount = int(stripe_get(tax_amount, "amount", 0))
        inclusive = bool(stripe_get(tax_amount, "inclusive", False))
        tax_rate = stripe_get(tax_amount, "tax_rate")
        if tax_rate is None:
            tax_rate_details = stripe_get(tax_amount, "tax_rate_details")
            if tax_rate_details is not None:
                tax_rate = stripe_get(tax_rate_details, "tax_rate")
        return cls(amount=amount, currency=currency, tax_rate=tax_rate, inclusive=inclusive)

    @property
    def currency(self) -> str:
        return self._currency

    @property
    def inclusive(self) -> bool:
        return self._inclusive

    @property
    def tax_rate(self) -> Any:
        return self._tax_rate

    @property
    def display_name(self) -> str | None:
        if isinstance(self._tax_rate, str) or self._tax_rate is None:
            return None
        return stripe_get(self._tax_rate, "display_name")

    @property
    def percentage(self) -> float | None:
        if isinstance(self._tax_rate, str) or self._tax_rate is None:
            return None
        value = stripe_get(self._tax_rate, "percentage")
        return float(value) if value is not None else None

    @property
    def jurisdiction(self) -> str | None:
        if isinstance(self._tax_rate, str) or self._tax_rate is None:
            return None
        return stripe_get(self._tax_rate, "jurisdiction")

    def raw_amount(self) -> int:
        return self._amount

    def amount(self) -> str:
        return cashier_manager().format_amount(self._amount, self._currency)

    def is_inclusive(self) -> bool:
        return self._inclusive

    def as_stripe_tax_rate(self) -> Any:
        return self._tax_rate


__all__ = ["Tax"]
