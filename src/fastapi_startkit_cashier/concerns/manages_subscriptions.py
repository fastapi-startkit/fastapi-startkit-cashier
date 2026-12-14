from datetime import datetime
from typing import TYPE_CHECKING, Any

from .._internal import cashier_manager, parse_datetime, utc_now
from ..builders.subscription_builder import SubscriptionBuilder


class ManagesSubscriptions:
    if TYPE_CHECKING:
        id: Any
        trial_ends_at: Any

    async def subscriptions(self) -> list[Any]:
        manager = cashier_manager()
        sub_model = manager.subscription_model()
        fk = manager.foreign_key()
        result = await sub_model.where(fk, self.id).order_by("created_at", "desc").get()
        return list(result)

    def new_subscription(
        self,
        type: str,
        prices: str | list[str | dict[str, Any]] | None = None,
    ) -> SubscriptionBuilder:
        return SubscriptionBuilder(self, type, prices)

    async def subscription(self, type: str = "default") -> Any | None:
        for sub in await self.subscriptions():
            if sub.type == type:
                return sub
        return None

    async def subscribed(self, type: str = "default", price: str | None = None) -> bool:
        sub = await self.subscription(type)
        if sub is None or not sub.valid():
            return False
        if price is None:
            return True
        return await sub.has_price(price)

    async def subscribed_to_product(self, products: str | list[str], type: str = "default") -> bool:
        sub = await self.subscription(type)
        if sub is None or not sub.valid():
            return False
        product_list = [products] if isinstance(products, str) else list(products)
        for product in product_list:
            if await sub.has_product(product):
                return True
        return False

    async def subscribed_to_price(self, prices: str | list[str], type: str = "default") -> bool:
        sub = await self.subscription(type)
        if sub is None or not sub.valid():
            return False
        price_list = [prices] if isinstance(prices, str) else list(prices)
        for price in price_list:
            if await sub.has_price(price):
                return True
        return False

    async def on_trial(self, type: str = "default", price: str | None = None) -> bool:
        if price is None and self.on_generic_trial():
            return True
        sub = await self.subscription(type)
        if sub is None or not sub.on_trial():
            return False
        if price is None:
            return True
        return await sub.has_price(price)

    def on_generic_trial(self) -> bool:
        trial_end = parse_datetime(getattr(self, "trial_ends_at", None))
        return trial_end is not None and trial_end > utc_now()

    async def has_expired_trial(self, type: str = "default", price: str | None = None) -> bool:
        if price is None and self.has_expired_generic_trial():
            return True
        sub = await self.subscription(type)
        if sub is None or not sub.has_expired_trial():
            return False
        if price is None:
            return True
        return await sub.has_price(price)

    def has_expired_generic_trial(self) -> bool:
        trial_end = parse_datetime(getattr(self, "trial_ends_at", None))
        return trial_end is not None and trial_end <= utc_now()

    async def trial_ends_at_for(self, type: str = "default") -> datetime | None:
        sub = await self.subscription(type)
        if sub is not None:
            return parse_datetime(sub.trial_ends_at)
        return parse_datetime(getattr(self, "trial_ends_at", None))


__all__ = ["ManagesSubscriptions"]
