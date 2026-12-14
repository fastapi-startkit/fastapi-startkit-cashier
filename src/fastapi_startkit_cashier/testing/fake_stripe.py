import hashlib
import hmac
import json
import time
from typing import Any


class StripeObject(dict[str, Any]):
    def __init__(self, data: dict[str, Any] | None = None, **kwargs: Any) -> None:
        merged = dict(data or {})
        merged.update(kwargs)
        super().__init__({key: _wrap(value) for key, value in merged.items()})

    def __getattr__(self, key: str) -> Any:
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc

    def __setattr__(self, key: str, value: Any) -> None:
        self[key] = _wrap(value)


def _wrap(value: Any) -> Any:
    if isinstance(value, StripeObject):
        return value
    if isinstance(value, dict):
        return StripeObject(value)
    if isinstance(value, list):
        return [_wrap(item) for item in value]
    return value


def sign_webhook_payload(
    payload: dict[str, Any] | str | bytes,
    secret: str,
    timestamp: int | None = None,
) -> tuple[bytes, str]:
    if isinstance(payload, dict):
        raw_bytes = json.dumps(payload).encode("utf-8")
    elif isinstance(payload, str):
        raw_bytes = payload.encode("utf-8")
    else:
        raw_bytes = payload
    ts = int(timestamp if timestamp is not None else time.time())
    signed = f"{ts}.".encode("utf-8") + raw_bytes
    signature = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return raw_bytes, f"t={ts},v1={signature}"


class _FakeCustomersService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("customers.create", params=params)
        customer_id = self._client.next_id("cus")
        data = dict(params or {})
        customer = StripeObject(
            {
                "id": customer_id,
                "object": "customer",
                "name": data.get("name"),
                "email": data.get("email"),
                "phone": data.get("phone"),
                "address": data.get("address"),
                "preferred_locales": data.get("preferred_locales", []),
                "invoice_settings": {"default_payment_method": None},
                "deleted": False,
            }
        )
        self._client.customers_store[customer_id] = customer
        return customer

    async def retrieve_async(self, customer_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("customers.retrieve", id=customer_id, params=params)
        customer = self._client.customers_store[customer_id]
        result = StripeObject(dict(customer))
        expand = (params or {}).get("expand", [])
        if "invoice_settings.default_payment_method" in expand:
            default_pm = result["invoice_settings"].get("default_payment_method")
            if isinstance(default_pm, str) and default_pm in self._client.payment_methods_store:
                result["invoice_settings"]["default_payment_method"] = StripeObject(
                    dict(self._client.payment_methods_store[default_pm])
                )
        return result

    async def update_async(self, customer_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("customers.update", id=customer_id, params=params)
        customer = self._client.customers_store[customer_id]
        for key, value in (params or {}).items():
            if key == "invoice_settings" and isinstance(value, dict):
                customer["invoice_settings"].update(value)
            else:
                customer[key] = _wrap(value)
        return customer

    async def delete_async(self, customer_id: str) -> StripeObject:
        self._client.record("customers.delete", id=customer_id)
        self._client.customers_store.pop(customer_id, None)
        return StripeObject({"id": customer_id, "object": "customer", "deleted": True})


class _FakePaymentMethodsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def retrieve_async(self, payment_method_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("payment_methods.retrieve", id=payment_method_id, params=params)
        if payment_method_id not in self._client.payment_methods_store:
            self._client.payment_methods_store[payment_method_id] = StripeObject(
                {
                    "id": payment_method_id,
                    "object": "payment_method",
                    "type": "card",
                    "customer": None,
                    "card": {"brand": "visa", "last4": "4242"},
                }
            )
        return self._client.payment_methods_store[payment_method_id]

    async def attach_async(self, payment_method_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("payment_methods.attach", id=payment_method_id, params=params)
        pm = await self.retrieve_async(payment_method_id)
        pm["customer"] = (params or {}).get("customer")
        return pm

    async def detach_async(self, payment_method_id: str) -> StripeObject:
        self._client.record("payment_methods.detach", id=payment_method_id)
        pm = self._client.payment_methods_store[payment_method_id]
        pm["customer"] = None
        return pm

    async def list_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("payment_methods.list", params=params)
        customer_id = (params or {}).get("customer")
        pm_type = (params or {}).get("type")
        items = [
            pm
            for pm in self._client.payment_methods_store.values()
            if pm.get("customer") == customer_id and (pm_type is None or pm.get("type") == pm_type)
        ]
        return StripeObject({"object": "list", "data": items})


class _FakeSetupIntentsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("setup_intents.create", params=params)
        intent_id = self._client.next_id("seti")
        intent = StripeObject(
            {
                "id": intent_id,
                "object": "setup_intent",
                "client_secret": f"{intent_id}_secret_test",
                "status": "requires_payment_method",
                **(params or {}),
            }
        )
        self._client.setup_intents_store[intent_id] = intent
        return intent


class _FakeSubscriptionsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscriptions.create", params=params)
        data = dict(params or {})
        sub_id = self._client.next_id("sub")
        now = int(time.time())
        period_end = now + 30 * 86400
        trial_end = data.get("trial_end")
        if trial_end == "now":
            trial_end = None
        status = self._client.next_subscription_status
        if status is None:
            status = "trialing" if trial_end is not None else "active"
        self._client.next_subscription_status = None
        raw_items = []
        for entry in data.get("items", []):
            item_id = self._client.next_id("si")
            price_id = entry["price"]
            product_id = self._client.price_products.get(price_id, f"prod_{price_id}")
            item_obj = StripeObject(
                {
                    "id": item_id,
                    "object": "subscription_item",
                    "subscription": sub_id,
                    "price": {"id": price_id, "product": product_id},
                    "quantity": entry.get("quantity", 1),
                }
            )
            self._client.subscription_items_store[item_id] = item_obj
            raw_items.append(item_obj)
        latest_invoice: dict[str, Any] = {"id": self._client.next_id("in"), "object": "invoice"}
        pi_status = self._client.next_payment_intent_status
        self._client.next_payment_intent_status = None
        if pi_status is not None:
            pi_id = self._client.next_id("pi")
            latest_invoice["payment_intent"] = {
                "id": pi_id,
                "object": "payment_intent",
                "amount": 1000,
                "currency": "usd",
                "status": pi_status,
                "client_secret": f"{pi_id}_secret_test",
            }
        sub = StripeObject(
            {
                "id": sub_id,
                "object": "subscription",
                "customer": data.get("customer"),
                "status": status,
                "trial_end": trial_end,
                "current_period_end": period_end,
                "cancel_at_period_end": False,
                "cancel_at": None,
                "ended_at": None,
                "metadata": data.get("metadata", {}),
                "items": {"object": "list", "data": raw_items},
                "latest_invoice": latest_invoice,
            }
        )
        self._client.subscriptions_store[sub_id] = sub
        return sub

    async def retrieve_async(self, subscription_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscriptions.retrieve", id=subscription_id, params=params)
        return self._client.subscriptions_store[subscription_id]

    async def update_async(self, subscription_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscriptions.update", id=subscription_id, params=params)
        data = dict(params or {})
        sub = self._client.subscriptions_store[subscription_id]
        if "cancel_at_period_end" in data:
            sub["cancel_at_period_end"] = data["cancel_at_period_end"]
        if "cancel_at" in data:
            sub["cancel_at"] = data["cancel_at"]
        if "trial_end" in data:
            if data["trial_end"] == "now":
                sub["trial_end"] = None
                sub["status"] = "active"
            else:
                sub["trial_end"] = data["trial_end"]
                sub["status"] = "trialing"
        if "items" in data:
            current_items = {item["id"]: item for item in sub["items"]["data"]}
            updated_items: list[StripeObject] = []
            for entry in data["items"]:
                if entry.get("deleted") and entry.get("id") in current_items:
                    self._client.subscription_items_store.pop(entry["id"], None)
                    continue
                if entry.get("id") and entry["id"] in current_items:
                    item_obj = current_items[entry["id"]]
                    if "price" in entry:
                        price_id = entry["price"]
                        product_id = self._client.price_products.get(price_id, f"prod_{price_id}")
                        item_obj["price"] = StripeObject({"id": price_id, "product": product_id})
                    if "quantity" in entry:
                        item_obj["quantity"] = entry["quantity"]
                    updated_items.append(item_obj)
                else:
                    item_id = self._client.next_id("si")
                    price_id = entry["price"]
                    product_id = self._client.price_products.get(price_id, f"prod_{price_id}")
                    item_obj = StripeObject(
                        {
                            "id": item_id,
                            "object": "subscription_item",
                            "subscription": subscription_id,
                            "price": {"id": price_id, "product": product_id},
                            "quantity": entry.get("quantity", 1),
                        }
                    )
                    self._client.subscription_items_store[item_id] = item_obj
                    updated_items.append(item_obj)
            sub["items"]["data"] = updated_items
        return sub

    async def cancel_async(self, subscription_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscriptions.cancel", id=subscription_id, params=params)
        sub = self._client.subscriptions_store[subscription_id]
        sub["status"] = "canceled"
        sub["ended_at"] = int(time.time())
        return sub


class _FakeSubscriptionItemsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def update_async(self, item_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscription_items.update", id=item_id, params=params)
        data = dict(params or {})
        item = self._client.subscription_items_store[item_id]
        if "quantity" in data:
            item["quantity"] = data["quantity"]
        if "price" in data:
            price_id = data["price"]
            product_id = self._client.price_products.get(price_id, f"prod_{price_id}")
            item["price"] = StripeObject({"id": price_id, "product": product_id})
        return item


class _FakeV1Namespace:
    def __init__(self, client: "FakeStripeClient") -> None:
        self.customers = _FakeCustomersService(client)
        self.payment_methods = _FakePaymentMethodsService(client)
        self.setup_intents = _FakeSetupIntentsService(client)
        self.subscriptions = _FakeSubscriptionsService(client)
        self.subscription_items = _FakeSubscriptionItemsService(client)


class FakeStripeClient:
    def __init__(self) -> None:
        self._counter = 0
        self.calls: list[dict[str, Any]] = []
        self.customers_store: dict[str, StripeObject] = {}
        self.payment_methods_store: dict[str, StripeObject] = {}
        self.setup_intents_store: dict[str, StripeObject] = {}
        self.subscriptions_store: dict[str, StripeObject] = {}
        self.subscription_items_store: dict[str, StripeObject] = {}
        self.price_products: dict[str, str] = {}
        self.next_subscription_status: str | None = None
        self.next_payment_intent_status: str | None = None
        self.v1 = _FakeV1Namespace(self)

    def next_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_test_{self._counter}"

    def record(self, method: str, **details: Any) -> None:
        self.calls.append({"method": method, **details})

    def seed_payment_method(
        self,
        pm_id: str,
        *,
        customer: str | None = None,
        pm_type: str = "card",
        brand: str = "visa",
        last4: str = "4242",
    ) -> StripeObject:
        pm = StripeObject(
            {
                "id": pm_id,
                "object": "payment_method",
                "type": pm_type,
                "customer": customer,
                "card": {"brand": brand, "last4": last4} if pm_type == "card" else None,
            }
        )
        if pm_type != "card":
            pm[pm_type] = StripeObject({"last4": last4})
        self.payment_methods_store[pm_id] = pm
        return pm


__all__ = [
    "FakeStripeClient",
    "StripeObject",
    "sign_webhook_payload",
]
