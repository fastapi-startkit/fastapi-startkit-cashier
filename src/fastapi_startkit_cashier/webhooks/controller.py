from typing import Any

from fastapi.responses import JSONResponse
from fastapi_startkit.container import Container
from fastapi_startkit.facades import Event

from .._internal import from_timestamp, persist_attributes, stripe_get, utc_now
from ..manager import CashierManager
from .events import WebhookHandled, WebhookReceived


async def _dispatch_event(event: Any) -> None:
    try:
        container = Container.instance()
    except RuntimeError:
        return
    if container.has("events"):
        await Event.dispatch(event)


class WebhookController:
    def __init__(self, manager: CashierManager) -> None:
        self.manager = manager

    async def handle_webhook(self, payload: dict[str, Any]) -> JSONResponse:
        await _dispatch_event(WebhookReceived(payload=payload))
        event_type = str(payload.get("type", ""))
        method_name = f"handle_{event_type.replace('.', '_')}"
        handler = getattr(self, method_name, None)
        if handler is not None:
            response = await handler(payload)
            await _dispatch_event(WebhookHandled(payload=payload))
            return response
        return self._missing_method(payload)

    def _missing_method(self, payload: dict[str, Any]) -> JSONResponse:
        return JSONResponse({"status": "Webhook Unhandled"}, status_code=200)

    def _success_response(self) -> JSONResponse:
        return JSONResponse({"status": "Webhook Handled"}, status_code=200)

    async def handle_customer_subscription_created(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("customer"))
        if user is None:
            return self._success_response()
        sub_model = self.manager.subscription_model()
        existing = await sub_model.where("stripe_id", data.get("id")).first()
        if existing is not None:
            return self._success_response()
        items_data = data.get("items", {}).get("data", [])
        is_single = len(items_data) == 1
        first_price = None
        first_qty = None
        if is_single:
            price_obj = items_data[0].get("price")
            first_price = price_obj.get("id") if isinstance(price_obj, dict) else price_obj
            first_qty = items_data[0].get("quantity")
        trial_ends_at = from_timestamp(data.get("trial_end"))
        metadata = data.get("metadata") or {}
        sub_type = metadata.get("type") or metadata.get("name") or "default"
        fk = self.manager.foreign_key()
        subscription = await sub_model.create(
            {
                fk: user.id,
                "type": sub_type,
                "stripe_id": data.get("id"),
                "stripe_status": data.get("status", "active"),
                "stripe_price": first_price if is_single else None,
                "quantity": first_qty if is_single else None,
                "trial_ends_at": trial_ends_at,
                "ends_at": None,
            }
        )
        item_model = self.manager.subscription_item_model()
        for item in items_data:
            price_obj = item.get("price") or {}
            price_id = price_obj.get("id") if isinstance(price_obj, dict) else price_obj
            product_id = price_obj.get("product", "") if isinstance(price_obj, dict) else ""
            await item_model.create(
                {
                    "subscription_id": subscription.id,
                    "stripe_id": item.get("id"),
                    "stripe_product": product_id or "",
                    "stripe_price": price_id or "",
                    "quantity": item.get("quantity"),
                }
            )
        return self._success_response()

    async def handle_customer_subscription_updated(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("customer"))
        if user is None:
            return self._success_response()
        sub_model = self.manager.subscription_model()
        subscription = await sub_model.where("stripe_id", data.get("id")).first()
        if subscription is None:
            if data.get("status") == "incomplete_expired":
                return self._success_response()
            return await self.handle_customer_subscription_created(payload)
        if data.get("status") == "incomplete_expired":
            for item in await subscription.items():
                await item.delete()
            await subscription.delete()
            return self._success_response()
        items_data = data.get("items", {}).get("data", [])
        is_single = len(items_data) == 1
        first_price = None
        first_qty = None
        if is_single:
            price_obj = items_data[0].get("price")
            first_price = price_obj.get("id") if isinstance(price_obj, dict) else price_obj
            first_qty = items_data[0].get("quantity")
        ends_at = None
        if data.get("cancel_at_period_end"):
            ends_at = from_timestamp(data.get("current_period_end"))
        elif data.get("cancel_at"):
            ends_at = from_timestamp(data.get("cancel_at"))
        elif data.get("ended_at"):
            ends_at = from_timestamp(data.get("ended_at"))
        updates: dict[str, Any] = {
            "stripe_status": data.get("status", subscription.stripe_status),
            "stripe_price": first_price if is_single else None,
            "quantity": first_qty if is_single else None,
            "ends_at": ends_at,
        }
        if "trial_end" in data:
            updates["trial_ends_at"] = from_timestamp(data.get("trial_end"))
        await persist_attributes(subscription, updates)
        item_model = self.manager.subscription_item_model()
        stripe_item_ids: list[str] = []
        for item in items_data:
            item_id = item.get("id")
            stripe_item_ids.append(item_id)
            price_obj = item.get("price") or {}
            price_id = price_obj.get("id") if isinstance(price_obj, dict) else price_obj
            product_id = price_obj.get("product", "") if isinstance(price_obj, dict) else ""
            existing_item = await item_model.where("stripe_id", item_id).first()
            item_payload = {
                "subscription_id": subscription.id,
                "stripe_id": item_id,
                "stripe_product": product_id or "",
                "stripe_price": price_id or "",
                "quantity": item.get("quantity"),
            }
            if existing_item is not None:
                await persist_attributes(existing_item, item_payload)
            else:
                await item_model.create(item_payload)
        for existing_item in await subscription.items():
            if existing_item.stripe_id not in stripe_item_ids:
                await existing_item.delete()
        return self._success_response()

    async def handle_customer_subscription_deleted(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("customer"))
        if user is None:
            return self._success_response()
        sub_model = self.manager.subscription_model()
        subscription = await sub_model.where("stripe_id", data.get("id")).first()
        if subscription is not None:
            await persist_attributes(
                subscription,
                {
                    "stripe_status": "canceled",
                    "ends_at": from_timestamp(data.get("ended_at")) or utc_now(),
                },
            )
        return self._success_response()

    async def handle_customer_updated(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("id"))
        if user is not None:
            await user.update_default_payment_method_from_stripe()
        return self._success_response()

    async def handle_customer_deleted(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("id"))
        if user is None:
            return self._success_response()
        for subscription in await user.subscriptions():
            await persist_attributes(
                subscription,
                {
                    "stripe_status": "canceled",
                    "ends_at": utc_now(),
                },
            )
        await persist_attributes(
            user,
            {
                "stripe_id": None,
                "pm_type": None,
                "pm_last_four": None,
                "trial_ends_at": None,
            },
        )
        return self._success_response()

    async def handle_payment_method_automatically_updated(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("customer"))
        if user is not None:
            await user.update_default_payment_method_from_stripe()
        return self._success_response()

    async def handle_invoice_payment_action_required(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("customer"))
        if user is None:
            return self._success_response()
        sub_id = stripe_get(data, "subscription")
        if sub_id:
            sub_model = self.manager.subscription_model()
            subscription = await sub_model.where("stripe_id", sub_id).first()
            if subscription is not None:
                await persist_attributes(subscription, {"stripe_status": "past_due"})
        return self._success_response()

    async def handle_invoice_payment_succeeded(self, payload: dict[str, Any]) -> JSONResponse:
        data = payload.get("data", {}).get("object", {})
        user = await self.manager.find_billable(data.get("customer"))
        if user is None:
            return self._success_response()
        sub_id = stripe_get(data, "subscription")
        if sub_id:
            sub_model = self.manager.subscription_model()
            subscription = await sub_model.where("stripe_id", sub_id).first()
            if subscription is not None and subscription.stripe_status in ("incomplete", "past_due"):
                await persist_attributes(subscription, {"stripe_status": "active"})
        return self._success_response()


__all__ = ["WebhookController"]
