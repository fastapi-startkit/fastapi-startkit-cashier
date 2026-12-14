import time
from typing import Any

import httpx
from fastapi_startkit.facades import Event

from fastapi_startkit_cashier import WebhookHandled, WebhookReceived
from fastapi_startkit_cashier.testing import sign_webhook_payload
from tests.base import CashierTestCase, User


class TestWebhooks(CashierTestCase):
    async def _post_webhook(
        self,
        payload: dict[str, Any],
        *,
        signature: str | None = None,
        sign: bool = True,
        timestamp: int | None = None,
    ) -> httpx.Response:
        assert self.webhook_secret is not None
        raw, computed_sig = sign_webhook_payload(payload, self.webhook_secret, timestamp=timestamp)
        headers = {"Content-Type": "application/json"}
        if signature is not None:
            headers["Stripe-Signature"] = signature
        elif sign:
            headers["Stripe-Signature"] = computed_sig
        transport = httpx.ASGITransport(app=self.app.fastapi)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post("/stripe/webhook", content=raw, headers=headers)

    async def test_signature_verification_rejects_missing_and_invalid_signatures(self) -> None:
        payload = {"id": "evt_1", "type": "ping", "data": {"object": {}}}
        missing = await self._post_webhook(payload, sign=False)
        self.assertEqual(missing.status_code, 403)
        invalid = await self._post_webhook(payload, signature="t=123,v1=bad")
        self.assertEqual(invalid.status_code, 403)
        expired = await self._post_webhook(payload, timestamp=int(time.time()) - 1000)
        self.assertEqual(expired.status_code, 403)

    async def test_dispatches_webhook_received_and_handled_events(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        fake_events = Event.fake()
        payload = {
            "id": "evt_sub_created",
            "type": "customer.subscription.created",
            "data": {
                "object": {
                    "id": "sub_wh_1",
                    "customer": user.stripe_id,
                    "status": "active",
                    "metadata": {"type": "default"},
                    "items": {
                        "data": [
                            {
                                "id": "si_wh_1",
                                "price": {"id": "price_monthly", "product": "prod_monthly"},
                                "quantity": 2,
                            }
                        ]
                    },
                }
            },
        }
        response = await self._post_webhook(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "Webhook Handled")
        fake_events.assert_dispatched(WebhookReceived)
        fake_events.assert_dispatched(WebhookHandled)
        sub = await user.subscription("default")
        self.assertIsNotNone(sub)
        assert sub is not None
        self.assertEqual(sub.stripe_id, "sub_wh_1")
        self.assertEqual(sub.stripe_price, "price_monthly")
        self.assertEqual(sub.quantity, 2)

    async def test_subscription_updated_and_deleted_webhooks(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        period_end = int(time.time()) + 86400 * 10
        await self._post_webhook(
            {
                "id": "evt_created",
                "type": "customer.subscription.created",
                "data": {
                    "object": {
                        "id": "sub_wh_2",
                        "customer": user.stripe_id,
                        "status": "active",
                        "items": {
                            "data": [
                                {
                                    "id": "si_wh_2",
                                    "price": {"id": "price_v1", "product": "prod_v1"},
                                    "quantity": 1,
                                }
                            ]
                        },
                    }
                },
            }
        )
        update_resp = await self._post_webhook(
            {
                "id": "evt_updated",
                "type": "customer.subscription.updated",
                "data": {
                    "object": {
                        "id": "sub_wh_2",
                        "customer": user.stripe_id,
                        "status": "active",
                        "cancel_at_period_end": True,
                        "current_period_end": period_end,
                        "items": {
                            "data": [
                                {
                                    "id": "si_wh_2",
                                    "price": {"id": "price_v2", "product": "prod_v2"},
                                    "quantity": 4,
                                }
                            ]
                        },
                    }
                },
            }
        )
        self.assertEqual(update_resp.status_code, 200)
        sub = await user.subscription("default")
        assert sub is not None
        self.assertEqual(sub.stripe_price, "price_v2")
        self.assertEqual(sub.quantity, 4)
        self.assertTrue(sub.on_grace_period())
        delete_resp = await self._post_webhook(
            {
                "id": "evt_deleted",
                "type": "customer.subscription.deleted",
                "data": {
                    "object": {
                        "id": "sub_wh_2",
                        "customer": user.stripe_id,
                        "status": "canceled",
                        "ended_at": int(time.time()) - 10,
                    }
                },
            }
        )
        self.assertEqual(delete_resp.status_code, 200)
        sub = await user.subscription("default")
        assert sub is not None
        self.assertEqual(sub.stripe_status, "canceled")
        self.assertTrue(sub.ended())

    async def test_customer_and_invoice_webhooks(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        self.fake_stripe.seed_payment_method("pm_new", customer=user.stripe_id, brand="mastercard", last4="5555")
        await user.update_stripe_customer({"invoice_settings": {"default_payment_method": "pm_new"}})
        resp = await self._post_webhook(
            {
                "id": "evt_cus_upd",
                "type": "customer.updated",
                "data": {"object": {"id": user.stripe_id}},
            }
        )
        self.assertEqual(resp.status_code, 200)
        refreshed = await User.find(user.id)
        assert refreshed is not None
        self.assertEqual(refreshed.pm_type, "mastercard")
        self.assertEqual(refreshed.pm_last_four, "5555")

        pm_resp = await self._post_webhook(
            {
                "id": "evt_pm_upd",
                "type": "payment_method.automatically_updated",
                "data": {"object": {"id": "pm_new", "customer": user.stripe_id}},
            }
        )
        self.assertEqual(pm_resp.status_code, 200)

        sub = await user.new_subscription("default", "price_pro").add()
        action_resp = await self._post_webhook(
            {
                "id": "evt_inv_action",
                "type": "invoice.payment_action_required",
                "data": {"object": {"customer": user.stripe_id, "subscription": sub.stripe_id}},
            }
        )
        self.assertEqual(action_resp.status_code, 200)
        sub = await user.subscription("default")
        assert sub is not None
        self.assertTrue(sub.past_due())

        paid_resp = await self._post_webhook(
            {
                "id": "evt_inv_paid",
                "type": "invoice.payment_succeeded",
                "data": {"object": {"customer": user.stripe_id, "subscription": sub.stripe_id}},
            }
        )
        self.assertEqual(paid_resp.status_code, 200)
        sub = await user.subscription("default")
        assert sub is not None
        self.assertTrue(sub.active())

        del_resp = await self._post_webhook(
            {
                "id": "evt_cus_del",
                "type": "customer.deleted",
                "data": {"object": {"id": user.stripe_id}},
            }
        )
        self.assertEqual(del_resp.status_code, 200)
        refreshed = await User.find(user.id)
        assert refreshed is not None
        self.assertIsNone(refreshed.stripe_id)
        sub = await user.subscription("default")
        assert sub is not None
        self.assertEqual(sub.stripe_status, "canceled")

    async def test_unhandled_event_returns_200(self) -> None:
        fake_events = Event.fake()
        resp = await self._post_webhook({"id": "evt_unknown", "type": "charge.refunded", "data": {"object": {}}})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "Webhook Unhandled")
        fake_events.assert_dispatched(WebhookReceived)
        fake_events.assert_not_dispatched(WebhookHandled)
