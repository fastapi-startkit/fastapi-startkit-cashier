from datetime import datetime
from typing import Any

import stripe
from fastapi_startkit.masoniteorm.models import Model

from .._internal import (
    cashier_manager,
    from_timestamp,
    parse_datetime,
    persist_attributes,
    stripe_get,
    to_timestamp,
    utc_now,
)
from ..exceptions import InvalidCoupon, SubscriptionUpdateFailure
from ..wrappers.discount import Discount


class Subscription(Model):
    __table__ = "subscriptions"
    __fillable__ = [
        "user_id",
        "type",
        "stripe_id",
        "stripe_status",
        "stripe_price",
        "quantity",
        "trial_ends_at",
        "ends_at",
    ]

    _proration_behavior: str = "create_prorations"

    async def items(self) -> list[Any]:
        item_model = cashier_manager().subscription_item_model()
        result = await item_model.where("subscription_id", self.id).get()
        return list(result)

    async def owner(self) -> Any:
        manager = cashier_manager()
        fk = manager.foreign_key()
        owner_id = getattr(self, fk)
        return await manager.customer_model().find(owner_id)

    def valid(self) -> bool:
        return self.active() or self.on_trial() or self.on_grace_period()

    def active(self) -> bool:
        return (not self.ended() or self.on_grace_period()) and self.stripe_status not in (
            "incomplete",
            "incomplete_expired",
            "past_due",
            "unpaid",
        )

    def on_trial(self) -> bool:
        trial_end = parse_datetime(self.trial_ends_at)
        return trial_end is not None and trial_end > utc_now()

    def has_expired_trial(self) -> bool:
        trial_end = parse_datetime(self.trial_ends_at)
        return trial_end is not None and trial_end <= utc_now()

    def canceled(self) -> bool:
        return parse_datetime(self.ends_at) is not None

    def ended(self) -> bool:
        return self.canceled() and not self.on_grace_period()

    def on_grace_period(self) -> bool:
        ends_at = parse_datetime(self.ends_at)
        return ends_at is not None and ends_at > utc_now()

    def recurring(self) -> bool:
        return not self.on_trial() and not self.canceled()

    def incomplete(self) -> bool:
        return self.stripe_status == "incomplete"

    def past_due(self) -> bool:
        return self.stripe_status == "past_due"

    def has_incomplete_payment(self) -> bool:
        return self.stripe_status in ("past_due", "incomplete")

    async def has_product(self, product: str) -> bool:
        return any(item.stripe_product == product for item in await self.items())

    async def has_price(self, price: str) -> bool:
        if self.stripe_price == price:
            return True
        return any(item.stripe_price == price for item in await self.items())

    async def has_multiple_prices(self) -> bool:
        if self.stripe_price is None:
            return True
        return len(await self.items()) > 1

    async def has_single_price(self) -> bool:
        return not await self.has_multiple_prices()

    def no_prorate(self) -> "Subscription":
        self._proration_behavior = "none"
        return self

    def prorate(self) -> "Subscription":
        self._proration_behavior = "create_prorations"
        return self

    def always_invoice(self) -> "Subscription":
        self._proration_behavior = "always_invoice"
        return self

    async def as_stripe_subscription(self, expand: list[str] | None = None) -> Any:
        client = cashier_manager().stripe()
        params: dict[str, Any] = {}
        if expand:
            params["expand"] = expand
        return await client.v1.subscriptions.retrieve_async(self.stripe_id, params=params or None)

    async def find_item_or_fail(self, price: str) -> Any:
        for item in await self.items():
            if item.stripe_price == price:
                return item
        raise ValueError(f'Subscription "{self.stripe_id}" does not have price "{price}".')

    async def apply_coupon(self, coupon: str) -> "Subscription":
        if self.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(self)
        client = cashier_manager().stripe()
        try:
            await client.v1.subscriptions.update_async(self.stripe_id, params={"discounts": [{"coupon": coupon}]})
        except stripe.InvalidRequestError as exc:
            raise InvalidCoupon.not_found(coupon) from exc
        return self

    async def apply_promotion_code(self, promotion_code: str) -> "Subscription":
        if self.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(self)
        client = cashier_manager().stripe()
        try:
            await client.v1.subscriptions.update_async(
                self.stripe_id,
                params={"discounts": [{"promotion_code": promotion_code}]},
            )
        except stripe.InvalidRequestError as exc:
            raise InvalidCoupon.invalid_code(promotion_code) from exc
        return self

    async def discounts(self) -> list[Discount]:
        stripe_sub = await self.as_stripe_subscription(expand=["discounts", "discounts.promotion_code"])
        raw_discounts = stripe_get(stripe_sub, "discounts")
        if isinstance(raw_discounts, list) and raw_discounts:
            return [Discount(item) for item in raw_discounts if item is not None and not isinstance(item, str)]
        single = stripe_get(stripe_sub, "discount")
        if single is not None and not isinstance(single, str):
            return [Discount(single)]
        return []

    async def discount(self) -> Discount | None:
        all_discounts = await self.discounts()
        return all_discounts[0] if all_discounts else None

    async def add_price(
        self,
        price: str,
        quantity: int | None = 1,
        options: dict[str, Any] | None = None,
    ) -> "Subscription":
        if self.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(self)
        if await self.has_price(price):
            raise SubscriptionUpdateFailure.duplicate_price(self, price)
        params: dict[str, Any] = {
            "subscription": self.stripe_id,
            "price": price,
            "proration_behavior": self._proration_behavior,
            **(options or {}),
        }
        if quantity is not None:
            params["quantity"] = quantity
        client = cashier_manager().stripe()
        stripe_item = await client.v1.subscription_items.create_async(params=params)
        price_obj = stripe_get(stripe_item, "price")
        product_id = stripe_get(price_obj, "product", "") if price_obj is not None else ""
        item_model = cashier_manager().subscription_item_model()
        await item_model.create(
            {
                "subscription_id": self.id,
                "stripe_id": stripe_get(stripe_item, "id"),
                "stripe_product": product_id or "",
                "stripe_price": price,
                "quantity": stripe_get(stripe_item, "quantity", quantity),
            }
        )
        items = await self.items()
        if len(items) > 1:
            await persist_attributes(self, {"stripe_price": None, "quantity": None})
        elif len(items) == 1:
            await persist_attributes(self, {"stripe_price": items[0].stripe_price, "quantity": items[0].quantity})
        return self

    async def add_price_and_invoice(
        self,
        price: str,
        quantity: int | None = 1,
        options: dict[str, Any] | None = None,
    ) -> "Subscription":
        self.always_invoice()
        return await self.add_price(price, quantity=quantity, options=options)

    async def add_metered_price(
        self,
        price: str,
        options: dict[str, Any] | None = None,
    ) -> "Subscription":
        return await self.add_price(price, quantity=None, options=options)

    async def remove_price(
        self,
        price: str,
        options: dict[str, Any] | None = None,
    ) -> "Subscription":
        if self.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(self)
        if await self.has_single_price():
            raise SubscriptionUpdateFailure.cannot_delete_last_price(self)
        item = await self.find_item_or_fail(price)
        params: dict[str, Any] = {
            "proration_behavior": self._proration_behavior,
            **(options or {}),
        }
        client = cashier_manager().stripe()
        await client.v1.subscription_items.delete_async(item.stripe_id, params=params)
        await item.delete()
        remaining = await self.items()
        if len(remaining) == 1:
            await persist_attributes(
                self,
                {"stripe_price": remaining[0].stripe_price, "quantity": remaining[0].quantity},
            )
        return self

    async def update_quantity(self, quantity: int, price: str | None = None) -> "Subscription":
        if self.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(self)
        if price is not None:
            item = await self.find_item_or_fail(price)
            item._proration_behavior = self._proration_behavior
            await item.update_quantity(quantity)
            return self
        items = await self.items()
        if len(items) > 1:
            raise ValueError("Price is required when updating quantity on a multi-price subscription.")
        if not items:
            raise ValueError(f'Subscription "{self.stripe_id}" has no items.')
        item = items[0]
        item._proration_behavior = self._proration_behavior
        await item.update_quantity(quantity)
        await persist_attributes(self, {"quantity": quantity})
        return self

    async def increment_quantity(self, count: int = 1, price: str | None = None) -> "Subscription":
        if price is not None:
            item = await self.find_item_or_fail(price)
            return await self.update_quantity(int(item.quantity or 0) + count, price)
        return await self.update_quantity(int(self.quantity or 0) + count)

    async def decrement_quantity(self, count: int = 1, price: str | None = None) -> "Subscription":
        if price is not None:
            item = await self.find_item_or_fail(price)
            return await self.update_quantity(max(1, int(item.quantity or 0) - count), price)
        return await self.update_quantity(max(1, int(self.quantity or 0) - count))

    async def swap(
        self,
        prices: str | list[str] | dict[str, dict[str, Any]],
        options: dict[str, Any] | None = None,
    ) -> "Subscription":
        if self.incomplete():
            raise SubscriptionUpdateFailure.incomplete_subscription(self)
        normalized = self._parse_swap_prices(prices)
        existing_items = await self.items()
        stripe_items: list[dict[str, Any]] = []
        remaining_new = dict(normalized)
        for existing in existing_items:
            if existing.stripe_price in remaining_new:
                item_opts = remaining_new.pop(existing.stripe_price)
                stripe_items.append({"id": existing.stripe_id, "price": existing.stripe_price, **item_opts})
            elif remaining_new:
                next_price, item_opts = next(iter(remaining_new.items()))
                remaining_new.pop(next_price)
                stripe_items.append({"id": existing.stripe_id, "price": next_price, **item_opts})
            else:
                stripe_items.append({"id": existing.stripe_id, "deleted": True})
        for next_price, item_opts in remaining_new.items():
            stripe_items.append({"price": next_price, **item_opts})
        params: dict[str, Any] = {
            "items": stripe_items,
            "proration_behavior": self._proration_behavior,
            **(options or {}),
        }
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.update_async(self.stripe_id, params=params)
        await self._sync_items_from_stripe(stripe_sub)
        return self

    async def swap_and_invoice(
        self,
        prices: str | list[str] | dict[str, dict[str, Any]],
        options: dict[str, Any] | None = None,
    ) -> "Subscription":
        self.always_invoice()
        return await self.swap(prices, options)

    def _parse_swap_prices(self, prices: str | list[str] | dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        if isinstance(prices, str):
            return {prices: {}}
        if isinstance(prices, list):
            return {price: {} for price in prices}
        return dict(prices)

    async def _sync_items_from_stripe(self, stripe_sub: Any) -> None:
        item_model = cashier_manager().subscription_item_model()
        items_obj = stripe_get(stripe_sub, "items")
        raw_items = stripe_get(items_obj, "data", []) if items_obj is not None else []
        is_single = len(raw_items) == 1
        first_price = None
        first_qty = None
        stripe_item_ids: list[str] = []
        for raw_item in raw_items:
            item_id = stripe_get(raw_item, "id")
            price_obj = stripe_get(raw_item, "price")
            price_id = (
                stripe_get(price_obj, "id") if isinstance(price_obj, dict) or hasattr(price_obj, "id") else price_obj
            )
            product_id = stripe_get(price_obj, "product", "") if price_obj is not None else ""
            qty = stripe_get(raw_item, "quantity")
            if is_single:
                first_price = price_id
                first_qty = qty
            stripe_item_ids.append(item_id)
            existing = await item_model.where("stripe_id", item_id).first()
            payload = {
                "subscription_id": self.id,
                "stripe_id": item_id,
                "stripe_product": product_id or "",
                "stripe_price": price_id or "",
                "quantity": qty,
            }
            if existing is not None:
                await persist_attributes(existing, payload)
            else:
                await item_model.create(payload)
        for existing in await self.items():
            if existing.stripe_id not in stripe_item_ids:
                await existing.delete()
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", self.stripe_status),
                "stripe_price": first_price if is_single else None,
                "quantity": first_qty if is_single else None,
                "ends_at": None,
            },
        )

    async def cancel(self) -> "Subscription":
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.update_async(
            self.stripe_id,
            params={"cancel_at_period_end": True},
        )
        ends_at = (
            parse_datetime(self.trial_ends_at)
            if self.on_trial()
            else from_timestamp(stripe_get(stripe_sub, "current_period_end"))
        )
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", self.stripe_status),
                "ends_at": ends_at,
            },
        )
        return self

    async def cancel_now(self) -> "Subscription":
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.cancel_async(self.stripe_id)
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", "canceled"),
                "ends_at": utc_now(),
            },
        )
        return self

    async def cancel_now_and_invoice(self) -> "Subscription":
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.cancel_async(
            self.stripe_id,
            params={"invoice_now": True},
        )
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", "canceled"),
                "ends_at": utc_now(),
            },
        )
        return self

    async def cancel_at(self, ends_at: datetime | int) -> "Subscription":
        timestamp = to_timestamp(ends_at)
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.update_async(
            self.stripe_id,
            params={"cancel_at": timestamp},
        )
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", self.stripe_status),
                "ends_at": from_timestamp(timestamp),
            },
        )
        return self

    async def resume(self) -> "Subscription":
        if not self.on_grace_period():
            raise ValueError("Unable to resume subscription that is not within grace period.")
        trial_end = parse_datetime(self.trial_ends_at)
        params: dict[str, Any] = {
            "cancel_at_period_end": False,
            "trial_end": to_timestamp(trial_end) if trial_end is not None and self.on_trial() else "now",
        }
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.update_async(self.stripe_id, params=params)
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", self.stripe_status),
                "ends_at": None,
            },
        )
        return self

    def skip_trial(self) -> "Subscription":
        self.trial_ends_at = None
        return self

    async def extend_trial(self, date: datetime) -> "Subscription":
        dt = parse_datetime(date)
        if dt is None or dt <= utc_now():
            raise ValueError("Extending a subscription's trial requires a date in the future.")
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.update_async(
            self.stripe_id,
            params={"trial_end": to_timestamp(dt), "proration_behavior": "none"},
        )
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", self.stripe_status),
                "trial_ends_at": dt,
            },
        )
        return self

    async def end_trial(self) -> "Subscription":
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.update_async(
            self.stripe_id,
            params={"trial_end": "now"},
        )
        await persist_attributes(
            self,
            {
                "stripe_status": stripe_get(stripe_sub, "status", self.stripe_status),
                "trial_ends_at": None,
            },
        )
        return self

    async def sync_stripe_status(self) -> "Subscription":
        stripe_sub = await self.as_stripe_subscription()
        updates: dict[str, Any] = {
            "stripe_status": stripe_get(stripe_sub, "status", self.stripe_status),
        }
        trial_end = stripe_get(stripe_sub, "trial_end")
        if trial_end is not None:
            updates["trial_ends_at"] = from_timestamp(trial_end)
        if stripe_get(stripe_sub, "cancel_at_period_end"):
            updates["ends_at"] = from_timestamp(stripe_get(stripe_sub, "current_period_end"))
        elif stripe_get(stripe_sub, "cancel_at"):
            updates["ends_at"] = from_timestamp(stripe_get(stripe_sub, "cancel_at"))
        elif stripe_get(stripe_sub, "ended_at"):
            updates["ends_at"] = from_timestamp(stripe_get(stripe_sub, "ended_at"))
        else:
            updates["ends_at"] = None
        await persist_attributes(self, updates)
        return self


__all__ = ["Subscription"]
