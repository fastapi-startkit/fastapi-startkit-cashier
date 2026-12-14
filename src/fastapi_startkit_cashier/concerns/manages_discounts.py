from typing import TYPE_CHECKING, Any

import stripe

from .._internal import cashier_manager, stripe_get
from ..exceptions import InvalidCoupon
from ..wrappers.discount import Discount, PromotionCode


class ManagesDiscounts:
    if TYPE_CHECKING:
        stripe_id: str | None

        def has_stripe_id(self) -> bool: ...
        def assert_customer_exists(self) -> None: ...
        async def as_stripe_customer(self, expand: list[str] | None = None) -> Any: ...

    async def find_promotion_code(self, code: str, active: bool | None = None) -> PromotionCode | None:
        params: dict[str, Any] = {"code": code, "limit": 1}
        if active is not None:
            params["active"] = active
        client = cashier_manager().stripe()
        response = await client.v1.promotion_codes.list_async(params=params)
        items = stripe_get(response, "data", []) or []
        if not items:
            return None
        return PromotionCode(items[0])

    async def find_active_promotion_code(self, code: str) -> PromotionCode | None:
        return await self.find_promotion_code(code, active=True)

    async def apply_coupon(self, coupon: str) -> Any:
        self.assert_customer_exists()
        client = cashier_manager().stripe()
        try:
            return await client.v1.customers.update_async(self.stripe_id, params={"coupon": coupon})
        except stripe.InvalidRequestError as exc:
            raise InvalidCoupon.not_found(coupon) from exc

    async def apply_promotion_code(self, promotion_code: str) -> Any:
        self.assert_customer_exists()
        client = cashier_manager().stripe()
        try:
            return await client.v1.customers.update_async(self.stripe_id, params={"promotion_code": promotion_code})
        except stripe.InvalidRequestError as exc:
            raise InvalidCoupon.invalid_code(promotion_code) from exc

    async def discounts(self) -> list[Discount]:
        if not self.has_stripe_id():
            return []
        customer = await self.as_stripe_customer(expand=["discount", "discount.promotion_code"])
        raw_discounts = stripe_get(customer, "discounts")
        if isinstance(raw_discounts, list) and raw_discounts:
            return [Discount(item) for item in raw_discounts if item is not None and not isinstance(item, str)]
        single = stripe_get(customer, "discount")
        if single is not None and not isinstance(single, str):
            return [Discount(single)]
        return []

    async def discount(self) -> Discount | None:
        all_discounts = await self.discounts()
        return all_discounts[0] if all_discounts else None


__all__ = ["ManagesDiscounts"]
