from typing import Any

from fastapi_startkit.masoniteorm.models import Model

from .._internal import cashier_manager, persist_attributes, stripe_get
from ..exceptions import SubscriptionUpdateFailure


class SubscriptionItem(Model):
    __table__ = "subscription_items"
    __fillable__ = [
        "subscription_id",
        "stripe_id",
        "stripe_product",
        "stripe_price",
        "meter_id",
        "meter_event_name",
        "quantity",
    ]

    _proration_behavior: str = "create_prorations"

    async def subscription(self) -> Any:
        model = cashier_manager().subscription_model()
        return await model.find(self.subscription_id)

    def no_prorate(self) -> "SubscriptionItem":
        self._proration_behavior = "none"
        return self

    def prorate(self) -> "SubscriptionItem":
        self._proration_behavior = "create_prorations"
        return self

    def always_invoice(self) -> "SubscriptionItem":
        self._proration_behavior = "always_invoice"
        return self

    async def update_quantity(self, quantity: int, options: dict[str, Any] | None = None) -> "SubscriptionItem":
        sub = await self.subscription()
        if sub is not None and sub.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(sub)
        params: dict[str, Any] = {
            "quantity": quantity,
            "proration_behavior": self._proration_behavior,
            **(options or {}),
        }
        client = cashier_manager().stripe()
        await client.v1.subscription_items.update_async(self.stripe_id, params=params)
        await persist_attributes(self, {"quantity": quantity})
        if sub is not None and await sub.has_single_price():
            await persist_attributes(sub, {"quantity": quantity})
        return self

    async def increment_quantity(self, count: int = 1) -> "SubscriptionItem":
        current = int(self.quantity or 0)
        return await self.update_quantity(current + count)

    async def decrement_quantity(self, count: int = 1) -> "SubscriptionItem":
        current = int(self.quantity or 0)
        return await self.update_quantity(max(1, current - count))

    async def swap(self, price: str, options: dict[str, Any] | None = None) -> "SubscriptionItem":
        sub = await self.subscription()
        if sub is not None and sub.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(sub)
        params: dict[str, Any] = {
            "price": price,
            "quantity": self.quantity,
            "proration_behavior": self._proration_behavior,
            **(options or {}),
        }
        client = cashier_manager().stripe()
        stripe_item = await client.v1.subscription_items.update_async(self.stripe_id, params=params)
        price_obj = stripe_get(stripe_item, "price")
        product = stripe_get(price_obj, "product") or self.stripe_product
        await persist_attributes(
            self,
            {
                "stripe_product": product,
                "stripe_price": price,
                "quantity": stripe_get(stripe_item, "quantity", self.quantity),
            },
        )
        if sub is not None and await sub.has_single_price():
            await persist_attributes(sub, {"stripe_price": price, "quantity": self.quantity})
        return self

    async def swap_and_invoice(self, price: str, options: dict[str, Any] | None = None) -> "SubscriptionItem":
        self.always_invoice()
        return await self.swap(price, options)


__all__ = ["SubscriptionItem"]
