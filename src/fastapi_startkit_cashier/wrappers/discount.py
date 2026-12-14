from datetime import datetime
from typing import Any

from .._internal import cashier_manager, from_timestamp, stripe_get


class Coupon:
    def __init__(self, coupon: Any) -> None:
        self._coupon = coupon

    @property
    def id(self) -> str:
        return str(stripe_get(self._coupon, "id", ""))

    @property
    def name(self) -> str | None:
        return stripe_get(self._coupon, "name")

    @property
    def currency(self) -> str | None:
        return stripe_get(self._coupon, "currency")

    @property
    def duration(self) -> str | None:
        return stripe_get(self._coupon, "duration")

    @property
    def duration_in_months(self) -> int | None:
        value = stripe_get(self._coupon, "duration_in_months")
        return int(value) if value is not None else None

    @property
    def valid(self) -> bool:
        return bool(stripe_get(self._coupon, "valid", True))

    def is_percentage(self) -> bool:
        return self.percent_off() is not None

    def percent_off(self) -> float | None:
        value = stripe_get(self._coupon, "percent_off")
        return float(value) if value is not None else None

    def raw_amount_off(self) -> int | None:
        value = stripe_get(self._coupon, "amount_off")
        return int(value) if value is not None else None

    def amount_off(self) -> str | None:
        raw = self.raw_amount_off()
        if raw is None:
            return None
        return cashier_manager().format_amount(raw, self.currency)

    def as_stripe_coupon(self) -> Any:
        return self._coupon

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._coupon, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


class PromotionCode:
    def __init__(self, promotion_code: Any) -> None:
        self._promotion_code = promotion_code

    @property
    def id(self) -> str:
        return str(stripe_get(self._promotion_code, "id", ""))

    @property
    def code(self) -> str:
        return str(stripe_get(self._promotion_code, "code", ""))

    @property
    def active(self) -> bool:
        return bool(stripe_get(self._promotion_code, "active", False))

    def coupon(self) -> Coupon:
        return Coupon(stripe_get(self._promotion_code, "coupon"))

    def as_stripe_promotion_code(self) -> Any:
        return self._promotion_code

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._promotion_code, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


class Discount:
    def __init__(self, discount: Any) -> None:
        self._discount = discount

    @property
    def id(self) -> str:
        return str(stripe_get(self._discount, "id", ""))

    @property
    def promotion_code_id(self) -> str | None:
        promo = stripe_get(self._discount, "promotion_code")
        if promo is None:
            return None
        if isinstance(promo, str):
            return promo
        extracted = stripe_get(promo, "id")
        return str(extracted) if extracted is not None else None

    def coupon(self) -> Coupon:
        return Coupon(stripe_get(self._discount, "coupon"))

    def promotion_code(self) -> PromotionCode | None:
        promo = stripe_get(self._discount, "promotion_code")
        if promo is None or isinstance(promo, str):
            return None
        return PromotionCode(promo)

    def start(self) -> datetime | None:
        return from_timestamp(stripe_get(self._discount, "start"))

    def end(self) -> datetime | None:
        return from_timestamp(stripe_get(self._discount, "end"))

    def as_stripe_discount(self) -> Any:
        return self._discount

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._discount, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


__all__ = [
    "Coupon",
    "Discount",
    "PromotionCode",
]
