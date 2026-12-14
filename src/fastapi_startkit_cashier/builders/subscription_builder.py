from datetime import datetime, timedelta
from typing import Any

from .._internal import cashier_manager, from_timestamp, parse_datetime, stripe_get, to_timestamp, utc_now
from ..wrappers.checkout import Checkout
from ..wrappers.payment import Payment


class SubscriptionBuilder:
    def __init__(self, owner: Any, type: str, prices: str | list[str | dict[str, Any]] | None = None) -> None:
        self.owner = owner
        self.type = type
        self.items: dict[str, dict[str, Any]] = {}
        self._trial_expires: datetime | None = None
        self._skip_trial: bool = False
        self._billing_cycle_anchor: int | None = None
        self._metadata: dict[str, Any] = {}
        self._proration_behavior: str = "create_prorations"
        self._coupon: str | None = None
        self._promotion_code: str | None = None
        self._allow_promotion_codes: bool = False
        self._collect_tax_ids: bool = False
        if prices is not None:
            price_list = [prices] if isinstance(prices, (str, dict)) else list(prices)
            for price in price_list:
                self.price(price)

    def price(self, price: str | dict[str, Any], quantity: int | None = 1) -> "SubscriptionBuilder":
        if isinstance(price, dict):
            price_id = str(price["price"])
            self.items[price_id] = dict(price)
        else:
            options: dict[str, Any] = {"price": price}
            if quantity is not None:
                options["quantity"] = quantity
            self.items[price] = options
        return self

    def metered_price(self, price: str) -> "SubscriptionBuilder":
        return self.price(price, quantity=None)

    def quantity(self, quantity: int, price: str | None = None) -> "SubscriptionBuilder":
        if price is None:
            if len(self.items) > 1:
                raise ValueError("Price is required when creating subscriptions with multiple prices.")
            if not self.items:
                raise ValueError("No price has been added to the subscription builder.")
            price = next(iter(self.items))
        if price in self.items:
            self.items[price]["quantity"] = quantity
        else:
            self.items[price] = {"price": price, "quantity": quantity}
        return self

    def trial_days(self, trial_days: int) -> "SubscriptionBuilder":
        self._trial_expires = utc_now() + timedelta(days=trial_days)
        return self

    def trial_until(self, trial_until: datetime) -> "SubscriptionBuilder":
        self._trial_expires = parse_datetime(trial_until)
        return self

    def skip_trial(self) -> "SubscriptionBuilder":
        self._skip_trial = True
        self._trial_expires = None
        return self

    def anchor_billing_cycle_on(self, date: datetime | int) -> "SubscriptionBuilder":
        self._billing_cycle_anchor = to_timestamp(date)
        return self

    def with_metadata(self, metadata: dict[str, Any]) -> "SubscriptionBuilder":
        self._metadata.update(metadata)
        return self

    def no_prorate(self) -> "SubscriptionBuilder":
        self._proration_behavior = "none"
        return self

    def proration_behavior(self, behavior: str) -> "SubscriptionBuilder":
        self._proration_behavior = behavior
        return self

    def with_coupon(self, coupon: str | None) -> "SubscriptionBuilder":
        self._coupon = coupon
        return self

    def with_promotion_code(self, promotion_code: str | None) -> "SubscriptionBuilder":
        self._promotion_code = promotion_code
        return self

    def allow_promotion_codes(self, allow: bool = True) -> "SubscriptionBuilder":
        self._allow_promotion_codes = allow
        return self

    def collect_tax_ids(self) -> "SubscriptionBuilder":
        self._collect_tax_ids = True
        return self

    async def add(
        self,
        customer_options: dict[str, Any] | None = None,
        subscription_options: dict[str, Any] | None = None,
    ) -> Any:
        return await self.create(None, customer_options, subscription_options)

    async def create_and_send_invoice(
        self,
        customer_options: dict[str, Any] | None = None,
        subscription_options: dict[str, Any] | None = None,
    ) -> Any:
        merged_options: dict[str, Any] = {
            "collection_method": "send_invoice",
            "days_until_due": 30,
            **(subscription_options or {}),
        }
        return await self.create(None, customer_options, merged_options)

    async def create(
        self,
        payment_method: Any = None,
        customer_options: dict[str, Any] | None = None,
        subscription_options: dict[str, Any] | None = None,
    ) -> Any:
        customer = await self.owner.create_or_get_stripe_customer(customer_options)
        if payment_method is not None:
            await self.owner.update_default_payment_method(payment_method)
        payload = self._build_payload(customer, subscription_options)
        client = cashier_manager().stripe()
        stripe_sub = await client.v1.subscriptions.create_async(params=payload)
        subscription = await self._create_local_subscription(stripe_sub)
        self._handle_payment_failure(stripe_sub)
        return subscription

    async def checkout(
        self,
        session_options: dict[str, Any] | None = None,
        customer_options: dict[str, Any] | None = None,
    ) -> Checkout:
        subscription_data: dict[str, Any] = {
            "metadata": {"type": self.type, **self._metadata},
        }
        trial_end = self._get_trial_end_for_payload()
        if isinstance(trial_end, int):
            subscription_data["trial_end"] = trial_end
        options = dict(session_options or {})
        extra_sub_data = options.pop("subscription_data", None)
        if isinstance(extra_sub_data, dict):
            merged_metadata = dict(subscription_data["metadata"])
            if isinstance(extra_sub_data.get("metadata"), dict):
                merged_metadata.update(extra_sub_data["metadata"])
            subscription_data.update(extra_sub_data)
            subscription_data["metadata"] = merged_metadata
        line_items = self._build_items_with_tax_rates(include_default_tax_rates=True)
        data: dict[str, Any] = {
            "mode": "subscription",
            "line_items": line_items,
            "subscription_data": subscription_data,
            **options,
        }
        discounts = self._build_discounts()
        if discounts and "discounts" not in data:
            data["discounts"] = discounts
        if self._allow_promotion_codes and "allow_promotion_codes" not in data and "discounts" not in data:
            data["allow_promotion_codes"] = True
        return await Checkout.create(
            self.owner,
            data,
            customer_options,
            collect_tax_ids=self._collect_tax_ids,
        )

    def _build_discounts(self) -> list[dict[str, str]]:
        discounts: list[dict[str, str]] = []
        if self._coupon:
            discounts.append({"coupon": self._coupon})
        if self._promotion_code:
            discounts.append({"promotion_code": self._promotion_code})
        return discounts

    def _build_items_with_tax_rates(self, include_default_tax_rates: bool = False) -> list[dict[str, Any]]:
        if cashier_manager().should_calculate_taxes():
            return [dict(item) for item in self.items.values()]
        price_tax_rates = self.owner.price_tax_rates() if hasattr(self.owner, "price_tax_rates") else {}
        default_tax_rates = (
            self.owner.tax_rates() if include_default_tax_rates and hasattr(self.owner, "tax_rates") else []
        )
        result: list[dict[str, Any]] = []
        for item in self.items.values():
            entry = dict(item)
            price_id = str(entry.get("price", ""))
            if "tax_rates" not in entry:
                if price_id in price_tax_rates and price_tax_rates[price_id]:
                    entry["tax_rates"] = list(price_tax_rates[price_id])
                elif default_tax_rates:
                    entry["tax_rates"] = list(default_tax_rates)
            result.append(entry)
        return result

    def _build_payload(
        self,
        customer: Any,
        subscription_options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "customer": stripe_get(customer, "id"),
            "items": self._build_items_with_tax_rates(),
            "expand": ["latest_invoice.payment_intent"],
            "proration_behavior": self._proration_behavior,
        }
        trial_end = self._get_trial_end_for_payload()
        if trial_end is not None:
            payload["trial_end"] = trial_end
        if self._billing_cycle_anchor is not None:
            payload["billing_cycle_anchor"] = self._billing_cycle_anchor
        if self._metadata:
            payload["metadata"] = dict(self._metadata)
        discounts = self._build_discounts()
        if discounts:
            payload["discounts"] = discounts
        if cashier_manager().should_calculate_taxes():
            payload["automatic_tax"] = {"enabled": True}
        elif hasattr(self.owner, "tax_rates"):
            tax_rates = self.owner.tax_rates()
            if tax_rates:
                payload["default_tax_rates"] = list(tax_rates)
        if subscription_options:
            payload.update(subscription_options)
        return payload

    def _get_trial_end_for_payload(self) -> int | str | None:
        if self._skip_trial:
            return "now"
        if self._trial_expires is not None:
            return to_timestamp(self._trial_expires)
        return None

    async def _create_local_subscription(self, stripe_sub: Any) -> Any:
        manager = cashier_manager()
        sub_model = manager.subscription_model()
        item_model = manager.subscription_item_model()
        fk = manager.foreign_key()
        items_obj = stripe_get(stripe_sub, "items")
        raw_items = stripe_get(items_obj, "data", []) if items_obj is not None else []
        is_single = len(raw_items) == 1
        first_price = None
        first_qty = None
        if is_single:
            price_obj = stripe_get(raw_items[0], "price")
            first_price = (
                stripe_get(price_obj, "id") if isinstance(price_obj, dict) or hasattr(price_obj, "id") else price_obj
            )
            first_qty = stripe_get(raw_items[0], "quantity")
        trial_ends_at: datetime | None = None
        if not self._skip_trial:
            stripe_trial_end = stripe_get(stripe_sub, "trial_end")
            if stripe_trial_end is not None:
                trial_ends_at = from_timestamp(stripe_trial_end)
            elif self._trial_expires is not None:
                trial_ends_at = self._trial_expires
        subscription = await sub_model.create(
            {
                fk: self.owner.id,
                "type": self.type,
                "stripe_id": stripe_get(stripe_sub, "id"),
                "stripe_status": stripe_get(stripe_sub, "status", "active"),
                "stripe_price": first_price if is_single else None,
                "quantity": first_qty if is_single else None,
                "trial_ends_at": trial_ends_at,
                "ends_at": None,
            }
        )
        for raw_item in raw_items:
            price_obj = stripe_get(raw_item, "price")
            price_id = (
                stripe_get(price_obj, "id") if isinstance(price_obj, dict) or hasattr(price_obj, "id") else price_obj
            )
            product_id = stripe_get(price_obj, "product", "") if price_obj is not None else ""
            await item_model.create(
                {
                    "subscription_id": subscription.id,
                    "stripe_id": stripe_get(raw_item, "id"),
                    "stripe_product": product_id or "",
                    "stripe_price": price_id or "",
                    "quantity": stripe_get(raw_item, "quantity"),
                }
            )
        return subscription

    def _handle_payment_failure(self, stripe_sub: Any) -> None:
        status = stripe_get(stripe_sub, "status")
        if status != "incomplete":
            return
        latest_invoice = stripe_get(stripe_sub, "latest_invoice")
        payment_intent = stripe_get(latest_invoice, "payment_intent")
        if payment_intent is not None:
            Payment(payment_intent).validate()


__all__ = ["SubscriptionBuilder"]
