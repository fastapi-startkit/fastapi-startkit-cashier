import hashlib
import hmac
import json
import time
from typing import Any

import stripe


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


class _FakeCustomerTaxIdsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, customer_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("customers.tax_ids.create", customer=customer_id, params=params)
        data = dict(params or {})
        tax_id_obj = StripeObject(
            {
                "id": self._client.next_id("txi"),
                "object": "tax_id",
                "customer": customer_id,
                "type": data.get("type"),
                "value": data.get("value"),
                "verification": {"status": "verified"},
            }
        )
        self._client.tax_ids_store.setdefault(customer_id, []).append(tax_id_obj)
        return tax_id_obj

    async def retrieve_async(self, customer_id: str, tax_id: str) -> StripeObject:
        self._client.record("customers.tax_ids.retrieve", customer=customer_id, id=tax_id)
        for item in self._client.tax_ids_store.get(customer_id, []):
            if item["id"] == tax_id:
                return item
        raise stripe.InvalidRequestError(f"No such tax_id: {tax_id}", None)

    async def list_async(self, customer_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("customers.tax_ids.list", customer=customer_id, params=params)
        return StripeObject({"object": "list", "data": list(self._client.tax_ids_store.get(customer_id, []))})

    async def delete_async(self, customer_id: str, tax_id: str) -> StripeObject:
        self._client.record("customers.tax_ids.delete", customer=customer_id, id=tax_id)
        items = self._client.tax_ids_store.get(customer_id, [])
        self._client.tax_ids_store[customer_id] = [item for item in items if item["id"] != tax_id]
        return StripeObject({"id": tax_id, "object": "tax_id", "deleted": True})


class _FakeCustomerBalanceTransactionsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, customer_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("customers.balance_transactions.create", customer=customer_id, params=params)
        data = dict(params or {})
        customer = self._client.customers_store[customer_id]
        amount = int(data.get("amount", 0))
        ending_balance = int(customer.get("balance", 0)) + amount
        customer["balance"] = ending_balance
        tx = StripeObject(
            {
                "id": self._client.next_id("cbtxn"),
                "object": "customer_balance_transaction",
                "customer": customer_id,
                "amount": amount,
                "currency": data.get("currency", "usd"),
                "description": data.get("description"),
                "ending_balance": ending_balance,
                "type": "adjustment",
                "invoice": data.get("invoice"),
                "created": int(time.time()),
            }
        )
        self._client.balance_transactions_store.setdefault(customer_id, []).insert(0, tx)
        return tx

    async def list_async(self, customer_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("customers.balance_transactions.list", customer=customer_id, params=params)
        limit = int((params or {}).get("limit", 10))
        items = list(self._client.balance_transactions_store.get(customer_id, []))[:limit]
        return StripeObject({"object": "list", "data": items})


class _FakeCustomersService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client
        self.tax_ids = _FakeCustomerTaxIdsService(client)
        self.balance_transactions = _FakeCustomerBalanceTransactionsService(client)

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
                "balance": int(data.get("balance", 0)),
                "tax_exempt": data.get("tax_exempt", "none"),
                "discount": None,
                "discounts": [],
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
            elif key == "coupon":
                discount = self._client._build_discount(coupon_id=value)
                customer["discount"] = discount
                customer["discounts"] = [discount]
            elif key == "promotion_code":
                discount = self._client._build_discount(promotion_code_id=value)
                customer["discount"] = discount
                customer["discounts"] = [discount]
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
                    "quantity": entry.get("quantity"),
                    "tax_rates": entry.get("tax_rates", []),
                }
            )
            self._client.subscription_items_store[item_id] = item_obj
            raw_items.append(item_obj)
        discounts_list: list[StripeObject] = []
        for discount_entry in data.get("discounts") or []:
            discounts_list.append(
                self._client._build_discount(
                    coupon_id=discount_entry.get("coupon"),
                    promotion_code_id=discount_entry.get("promotion_code"),
                )
            )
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
                "automatic_tax": data.get("automatic_tax"),
                "default_tax_rates": data.get("default_tax_rates", []),
                "discount": discounts_list[0] if discounts_list else None,
                "discounts": discounts_list,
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
        if "discounts" in data:
            discounts_list = [
                self._client._build_discount(
                    coupon_id=entry.get("coupon"),
                    promotion_code_id=entry.get("promotion_code"),
                )
                for entry in (data.get("discounts") or [])
            ]
            sub["discounts"] = discounts_list
            sub["discount"] = discounts_list[0] if discounts_list else None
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


class _FakeUsageRecordsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, item_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscription_items.usage_records.create", id=item_id, params=params)
        data = dict(params or {})
        record = StripeObject(
            {
                "id": self._client.next_id("mbur"),
                "object": "usage_record",
                "subscription_item": item_id,
                "quantity": int(data.get("quantity", 1)),
                "timestamp": int(data.get("timestamp", int(time.time()))),
                "action": data.get("action", "increment"),
            }
        )
        self._client.usage_records_store.setdefault(item_id, []).append(record)
        return record


class _FakeSubscriptionItemsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client
        self.usage_records = _FakeUsageRecordsService(client)

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscription_items.create", params=params)
        data = dict(params or {})
        item_id = self._client.next_id("si")
        sub_id = str(data["subscription"])
        price_id = str(data["price"])
        product_id = self._client.price_products.get(price_id, f"prod_{price_id}")
        item_obj = StripeObject(
            {
                "id": item_id,
                "object": "subscription_item",
                "subscription": sub_id,
                "price": {"id": price_id, "product": product_id},
                "quantity": data.get("quantity"),
            }
        )
        self._client.subscription_items_store[item_id] = item_obj
        if sub_id in self._client.subscriptions_store:
            self._client.subscriptions_store[sub_id]["items"]["data"].append(item_obj)
        return item_obj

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

    async def delete_async(self, item_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("subscription_items.delete", id=item_id, params=params)
        item = self._client.subscription_items_store.pop(item_id, None)
        if item is not None:
            sub_id = item.get("subscription")
            if sub_id in self._client.subscriptions_store:
                items = self._client.subscriptions_store[sub_id]["items"]["data"]
                self._client.subscriptions_store[sub_id]["items"]["data"] = [i for i in items if i["id"] != item_id]
        return StripeObject({"id": item_id, "object": "subscription_item", "deleted": True})


class _FakePaymentIntentsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("payment_intents.create", params=params)
        data = dict(params or {})
        pi_id = self._client.next_id("pi")
        status = self._client.next_payment_intent_status
        self._client.next_payment_intent_status = None
        if status is None:
            status = "succeeded" if data.get("confirm") else "requires_payment_method"
        intent = StripeObject(
            {
                "id": pi_id,
                "object": "payment_intent",
                "amount": data.get("amount", 0),
                "currency": data.get("currency", "usd"),
                "customer": data.get("customer"),
                "payment_method": data.get("payment_method"),
                "payment_method_types": data.get("payment_method_types", ["card"]),
                "automatic_payment_methods": data.get("automatic_payment_methods"),
                "status": status,
                "client_secret": f"{pi_id}_secret_test",
                "metadata": data.get("metadata", {}),
            }
        )
        self._client.payment_intents_store[pi_id] = intent
        return intent

    async def retrieve_async(self, payment_intent_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("payment_intents.retrieve", id=payment_intent_id, params=params)
        if payment_intent_id not in self._client.payment_intents_store:
            raise stripe.InvalidRequestError(f"No such payment_intent: {payment_intent_id}", None)
        return self._client.payment_intents_store[payment_intent_id]


class _FakeRefundsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("refunds.create", params=params)
        data = dict(params or {})
        refund_id = self._client.next_id("re")
        pi_id = data.get("payment_intent")
        default_amount = 0
        if isinstance(pi_id, str) and pi_id in self._client.payment_intents_store:
            default_amount = int(self._client.payment_intents_store[pi_id].get("amount", 0))
        refund = StripeObject(
            {
                "id": refund_id,
                "object": "refund",
                "payment_intent": pi_id,
                "amount": data.get("amount", default_amount),
                "currency": data.get("currency", "usd"),
                "status": "succeeded",
                "reason": data.get("reason"),
            }
        )
        self._client.refunds_store[refund_id] = refund
        return refund


class _FakeInvoiceItemsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("invoice_items.create", params=params)
        data = dict(params or {})
        item_id = self._client.next_id("ii")
        pricing = data.get("pricing") or {}
        price_id = pricing.get("price") or data.get("price")
        quantity = int(data.get("quantity", 1))
        amount = int(data.get("amount", 1000 * quantity))
        item = StripeObject(
            {
                "id": item_id,
                "object": "invoiceitem",
                "customer": data.get("customer"),
                "amount": amount,
                "currency": data.get("currency", "usd"),
                "description": data.get("description"),
                "quantity": quantity,
                "pricing": pricing or ({"price": price_id} if price_id else None),
                "price": {"id": price_id} if price_id else None,
                "invoice": None,
            }
        )
        self._client.invoice_items_store[item_id] = item
        return item


class _FakeInvoicesService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("invoices.create", params=params)
        data = dict(params or {})
        invoice_id = self._client.next_id("in")
        customer_id = data.get("customer")
        pending_items = [
            item
            for item in self._client.invoice_items_store.values()
            if item.get("customer") == customer_id and item.get("invoice") is None
        ]
        lines = []
        subtotal = 0
        currency = data.get("currency", "usd")
        for item in pending_items:
            item["invoice"] = invoice_id
            subtotal += int(item.get("amount", 0))
            currency = str(item.get("currency", currency))
            lines.append(
                StripeObject(
                    {
                        "id": self._client.next_id("il"),
                        "object": "line_item",
                        "description": item.get("description"),
                        "amount": item.get("amount", 0),
                        "currency": item.get("currency", currency),
                        "quantity": item.get("quantity", 1),
                        "price": item.get("price"),
                        "pricing": item.get("pricing"),
                    }
                )
            )
        invoice = StripeObject(
            {
                "id": invoice_id,
                "object": "invoice",
                "customer": customer_id,
                "status": "draft",
                "paid": False,
                "currency": currency,
                "subtotal": subtotal,
                "total": subtotal,
                "tax": data.get("tax"),
                "automatic_tax": data.get("automatic_tax"),
                "total_tax_amounts": data.get("total_tax_amounts", []),
                "created": int(time.time()),
                "hosted_invoice_url": f"https://invoice.stripe.com/i/{invoice_id}",
                "invoice_pdf": f"https://pay.stripe.com/invoice/{invoice_id}/pdf",
                "lines": {"object": "list", "data": lines},
                "payment_intent": None,
            }
        )
        self._client.invoices_store[invoice_id] = invoice
        return invoice

    async def pay_async(self, invoice_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("invoices.pay", id=invoice_id, params=params)
        invoice = self._client.invoices_store[invoice_id]
        pi_status = self._client.next_invoice_payment_intent_status
        self._client.next_invoice_payment_intent_status = None
        if pi_status is not None:
            pi_id = self._client.next_id("pi")
            invoice["status"] = "open"
            invoice["paid"] = False
            invoice["payment_intent"] = StripeObject(
                {
                    "id": pi_id,
                    "object": "payment_intent",
                    "amount": invoice.get("total", 0),
                    "currency": invoice.get("currency", "usd"),
                    "status": pi_status,
                    "client_secret": f"{pi_id}_secret_test",
                }
            )
            return invoice
        invoice["status"] = "paid"
        invoice["paid"] = True
        return invoice

    async def create_preview_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("invoices.create_preview", params=params)
        data = dict(params or {})
        customer_id = data.get("customer")
        if self._client.next_invoice_preview is not None:
            preview = self._client.next_invoice_preview
            self._client.next_invoice_preview = None
            return preview
        if customer_id not in self._client.customers_store:
            raise stripe.InvalidRequestError(f"No upcoming invoice for customer: {customer_id}", None)
        return StripeObject(
            {
                "id": "in_upcoming",
                "object": "invoice",
                "customer": customer_id,
                "status": "draft",
                "paid": False,
                "currency": "usd",
                "subtotal": 2000,
                "total": 2000,
                "created": int(time.time()),
                "hosted_invoice_url": None,
                "invoice_pdf": None,
                "lines": {"object": "list", "data": []},
            }
        )

    async def list_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("invoices.list", params=params)
        customer_id = (params or {}).get("customer")
        items = [
            inv
            for inv in self._client.invoices_store.values()
            if customer_id is None or inv.get("customer") == customer_id
        ]
        return StripeObject({"object": "list", "data": items})

    async def retrieve_async(self, invoice_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("invoices.retrieve", id=invoice_id, params=params)
        if invoice_id not in self._client.invoices_store:
            raise stripe.InvalidRequestError(f"No such invoice: {invoice_id}", None)
        return self._client.invoices_store[invoice_id]


class _FakeCheckoutSessionsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("checkout.sessions.create", params=params)
        data = dict(params or {})
        session_id = self._client.next_id("cs")
        session = StripeObject(
            {
                "id": session_id,
                "object": "checkout.session",
                "mode": data.get("mode", "payment"),
                "customer": data.get("customer"),
                "line_items": data.get("line_items", []),
                "subscription_data": data.get("subscription_data"),
                "automatic_tax": data.get("automatic_tax"),
                "discounts": data.get("discounts"),
                "allow_promotion_codes": data.get("allow_promotion_codes"),
                "tax_id_collection": data.get("tax_id_collection"),
                "customer_update": data.get("customer_update"),
                "success_url": data.get("success_url"),
                "cancel_url": data.get("cancel_url"),
                "url": f"https://checkout.stripe.com/c/pay/{session_id}",
                "status": "open",
            }
        )
        self._client.checkout_sessions_store[session_id] = session
        return session


class _FakeCheckoutNamespace:
    def __init__(self, client: "FakeStripeClient") -> None:
        self.sessions = _FakeCheckoutSessionsService(client)


class _FakeBillingPortalSessionsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("billing_portal.sessions.create", params=params)
        data = dict(params or {})
        session_id = self._client.next_id("bps")
        session = StripeObject(
            {
                "id": session_id,
                "object": "billing_portal.session",
                "customer": data.get("customer"),
                "return_url": data.get("return_url"),
                "url": f"https://billing.stripe.com/p/session/{session_id}",
            }
        )
        self._client.billing_portal_sessions_store[session_id] = session
        return session


class _FakeBillingPortalNamespace:
    def __init__(self, client: "FakeStripeClient") -> None:
        self.sessions = _FakeBillingPortalSessionsService(client)


class _FakeWebhookEndpointsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    def create(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("webhook_endpoints.create", params=params)
        data = dict(params or {})
        endpoint_id = self._client.next_id("we")
        endpoint = StripeObject(
            {
                "id": endpoint_id,
                "object": "webhook_endpoint",
                "url": data.get("url"),
                "enabled_events": list(data.get("enabled_events", [])),
                "api_version": data.get("api_version"),
                "status": "enabled",
                "secret": f"whsec_{endpoint_id}",
            }
        )
        self._client.webhook_endpoints_store[endpoint_id] = endpoint
        return endpoint

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        return self.create(params=params)

    def update(self, endpoint_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("webhook_endpoints.update", id=endpoint_id, params=params)
        data = dict(params or {})
        endpoint = self._client.webhook_endpoints_store[endpoint_id]
        if data.get("disabled"):
            endpoint["status"] = "disabled"
        return endpoint

    async def update_async(self, endpoint_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        return self.update(endpoint_id, params=params)


class _FakeCouponsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("coupons.create", params=params)
        data = dict(params or {})
        coupon_id = str(data.get("id") or self._client.next_id("coupon"))
        coupon = StripeObject(
            {
                "id": coupon_id,
                "object": "coupon",
                "name": data.get("name"),
                "percent_off": data.get("percent_off"),
                "amount_off": data.get("amount_off"),
                "currency": data.get("currency"),
                "duration": data.get("duration", "once"),
                "duration_in_months": data.get("duration_in_months"),
                "valid": data.get("valid", True),
            }
        )
        self._client.coupons_store[coupon_id] = coupon
        return coupon

    async def retrieve_async(self, coupon_id: str) -> StripeObject:
        self._client.record("coupons.retrieve", id=coupon_id)
        if coupon_id not in self._client.coupons_store:
            raise stripe.InvalidRequestError(f"No such coupon: {coupon_id}", None)
        return self._client.coupons_store[coupon_id]


class _FakePromotionCodesService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def list_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("promotion_codes.list", params=params)
        data = dict(params or {})
        code = data.get("code")
        active = data.get("active")
        results = []
        for promo in self._client.promotion_codes_store.values():
            if code is not None and promo.get("code") != code:
                continue
            if active is not None and bool(promo.get("active")) != bool(active):
                continue
            results.append(promo)
        return StripeObject({"object": "list", "data": results})

    async def retrieve_async(self, promotion_code_id: str) -> StripeObject:
        self._client.record("promotion_codes.retrieve", id=promotion_code_id)
        if promotion_code_id not in self._client.promotion_codes_store:
            raise stripe.InvalidRequestError(f"No such promotion_code: {promotion_code_id}", None)
        return self._client.promotion_codes_store[promotion_code_id]


class _FakeBillingMeterEventsService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def create_async(self, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("billing.meter_events.create", params=params)
        data = dict(params or {})
        event = StripeObject(
            {
                "object": "billing.meter_event",
                "identifier": data.get("identifier") or self._client.next_id("mevt"),
                "event_name": data.get("event_name"),
                "payload": data.get("payload", {}),
                "timestamp": data.get("timestamp", int(time.time())),
            }
        )
        self._client.meter_events_store.append(event)
        return event


class _FakeBillingMeterEventSummariesService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self._client = client

    async def list_async(self, meter_id: str, params: dict[str, Any] | None = None) -> StripeObject:
        self._client.record("billing.meters.event_summaries.list", meter_id=meter_id, params=params)
        summaries = list(self._client.meter_event_summaries_store.get(meter_id, []))
        return StripeObject({"object": "list", "data": summaries})


class _FakeBillingMetersService:
    def __init__(self, client: "FakeStripeClient") -> None:
        self.event_summaries = _FakeBillingMeterEventSummariesService(client)


class _FakeBillingNamespace:
    def __init__(self, client: "FakeStripeClient") -> None:
        self.meter_events = _FakeBillingMeterEventsService(client)
        self.meters = _FakeBillingMetersService(client)


class _FakeV1Namespace:
    def __init__(self, client: "FakeStripeClient") -> None:
        self.customers = _FakeCustomersService(client)
        self.payment_methods = _FakePaymentMethodsService(client)
        self.setup_intents = _FakeSetupIntentsService(client)
        self.subscriptions = _FakeSubscriptionsService(client)
        self.subscription_items = _FakeSubscriptionItemsService(client)
        self.payment_intents = _FakePaymentIntentsService(client)
        self.refunds = _FakeRefundsService(client)
        self.invoice_items = _FakeInvoiceItemsService(client)
        self.invoices = _FakeInvoicesService(client)
        self.checkout = _FakeCheckoutNamespace(client)
        self.billing_portal = _FakeBillingPortalNamespace(client)
        self.webhook_endpoints = _FakeWebhookEndpointsService(client)
        self.coupons = _FakeCouponsService(client)
        self.promotion_codes = _FakePromotionCodesService(client)
        self.billing = _FakeBillingNamespace(client)


class FakeStripeClient:
    def __init__(self) -> None:
        self._counter = 0
        self.calls: list[dict[str, Any]] = []
        self.customers_store: dict[str, StripeObject] = {}
        self.payment_methods_store: dict[str, StripeObject] = {}
        self.setup_intents_store: dict[str, StripeObject] = {}
        self.subscriptions_store: dict[str, StripeObject] = {}
        self.subscription_items_store: dict[str, StripeObject] = {}
        self.payment_intents_store: dict[str, StripeObject] = {}
        self.refunds_store: dict[str, StripeObject] = {}
        self.invoice_items_store: dict[str, StripeObject] = {}
        self.invoices_store: dict[str, StripeObject] = {}
        self.checkout_sessions_store: dict[str, StripeObject] = {}
        self.billing_portal_sessions_store: dict[str, StripeObject] = {}
        self.webhook_endpoints_store: dict[str, StripeObject] = {}
        self.coupons_store: dict[str, StripeObject] = {}
        self.promotion_codes_store: dict[str, StripeObject] = {}
        self.tax_ids_store: dict[str, list[StripeObject]] = {}
        self.balance_transactions_store: dict[str, list[StripeObject]] = {}
        self.meter_events_store: list[StripeObject] = []
        self.meter_event_summaries_store: dict[str, list[StripeObject]] = {}
        self.usage_records_store: dict[str, list[StripeObject]] = {}
        self.invalid_coupons: set[str] = set()
        self.price_products: dict[str, str] = {}
        self.next_subscription_status: str | None = None
        self.next_payment_intent_status: str | None = None
        self.next_invoice_payment_intent_status: str | None = None
        self.next_invoice_preview: StripeObject | None = None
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

    def seed_invoice(
        self,
        invoice_id: str,
        *,
        customer: str,
        total: int = 1000,
        subtotal: int | None = None,
        currency: str = "usd",
        status: str = "paid",
        paid: bool | None = None,
        invoice_pdf: str | None = "https://pay.stripe.com/invoice/pdf",
        hosted_invoice_url: str | None = "https://invoice.stripe.com/i/hosted",
        lines: list[dict[str, Any]] | None = None,
        created: int | None = None,
        total_tax_amounts: list[dict[str, Any]] | None = None,
        tax: int | None = None,
    ) -> StripeObject:
        invoice = StripeObject(
            {
                "id": invoice_id,
                "object": "invoice",
                "customer": customer,
                "total": total,
                "subtotal": total if subtotal is None else subtotal,
                "currency": currency,
                "status": status,
                "paid": (status == "paid") if paid is None else paid,
                "created": int(time.time()) if created is None else created,
                "hosted_invoice_url": hosted_invoice_url,
                "invoice_pdf": invoice_pdf,
                "lines": {"object": "list", "data": lines or []},
                "total_tax_amounts": total_tax_amounts or [],
                "tax": tax,
            }
        )
        self.invoices_store[invoice_id] = invoice
        return invoice

    def seed_coupon(
        self,
        coupon_id: str,
        *,
        name: str | None = None,
        percent_off: float | None = 20.0,
        amount_off: int | None = None,
        currency: str | None = None,
        duration: str = "once",
        duration_in_months: int | None = None,
        valid: bool = True,
    ) -> StripeObject:
        coupon = StripeObject(
            {
                "id": coupon_id,
                "object": "coupon",
                "name": name or coupon_id,
                "percent_off": percent_off if amount_off is None else None,
                "amount_off": amount_off,
                "currency": currency or ("usd" if amount_off is not None else None),
                "duration": duration,
                "duration_in_months": duration_in_months,
                "valid": valid,
            }
        )
        self.coupons_store[coupon_id] = coupon
        return coupon

    def seed_promotion_code(
        self,
        promo_id: str,
        *,
        code: str,
        coupon_id: str = "SAVE20",
        active: bool = True,
    ) -> StripeObject:
        if coupon_id not in self.coupons_store:
            self.seed_coupon(coupon_id)
        promo = StripeObject(
            {
                "id": promo_id,
                "object": "promotion_code",
                "code": code,
                "active": active,
                "coupon": dict(self.coupons_store[coupon_id]),
            }
        )
        self.promotion_codes_store[promo_id] = promo
        return promo

    def seed_meter_event_summary(
        self,
        meter_id: str,
        *,
        aggregated_value: float,
        start_time: int,
        end_time: int,
    ) -> StripeObject:
        summary = StripeObject(
            {
                "id": self.next_id("mtrusg"),
                "object": "billing.meter_event_summary",
                "meter": meter_id,
                "aggregated_value": aggregated_value,
                "start_time": start_time,
                "end_time": end_time,
            }
        )
        self.meter_event_summaries_store.setdefault(meter_id, []).append(summary)
        return summary

    def _build_discount(
        self,
        *,
        coupon_id: str | None = None,
        promotion_code_id: str | None = None,
    ) -> StripeObject:
        if coupon_id is not None and coupon_id in self.invalid_coupons:
            raise stripe.InvalidRequestError(f"No such coupon: {coupon_id}", None)
        if promotion_code_id is not None and promotion_code_id in self.invalid_coupons:
            raise stripe.InvalidRequestError(f"No such promotion_code: {promotion_code_id}", None)
        promo_obj: StripeObject | None = None
        if promotion_code_id is not None:
            if promotion_code_id in self.promotion_codes_store:
                promo_obj = StripeObject(dict(self.promotion_codes_store[promotion_code_id]))
                coupon_obj = StripeObject(dict(promo_obj["coupon"]))
            else:
                coupon_obj = self.seed_coupon(f"coupon_for_{promotion_code_id}")
                promo_obj = StripeObject(
                    {
                        "id": promotion_code_id,
                        "object": "promotion_code",
                        "code": promotion_code_id.upper(),
                        "active": True,
                        "coupon": dict(coupon_obj),
                    }
                )
        elif coupon_id is not None:
            coupon_obj = (
                StripeObject(dict(self.coupons_store[coupon_id]))
                if coupon_id in self.coupons_store
                else self.seed_coupon(coupon_id)
            )
        else:
            coupon_obj = self.seed_coupon("default_coupon")
        return StripeObject(
            {
                "id": self.next_id("di"),
                "object": "discount",
                "coupon": coupon_obj,
                "promotion_code": promo_obj,
                "start": int(time.time()),
                "end": None,
            }
        )


__all__ = [
    "FakeStripeClient",
    "StripeObject",
    "sign_webhook_payload",
]
