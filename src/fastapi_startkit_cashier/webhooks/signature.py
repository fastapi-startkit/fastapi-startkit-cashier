import json
from typing import Any

import stripe
from fastapi import HTTPException, Request
from fastapi_startkit import Depends

from ..config.protocol import CashierSettings


async def verify_webhook_signature(
    request: Request,
    settings: CashierSettings = Depends(CashierSettings),
) -> dict[str, Any]:
    body = await request.body()
    secret = settings.webhook.secret
    if secret:
        signature = request.headers.get("stripe-signature")
        if not signature:
            raise HTTPException(status_code=403, detail="Missing Stripe-Signature header.")
        try:
            stripe.Webhook.construct_event(
                payload=body,
                sig_header=signature,
                secret=secret,
                tolerance=settings.webhook.tolerance,
            )
        except Exception as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        parsed = json.loads(body.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object.")
        return parsed
    try:
        parsed = json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object.")
    return parsed


__all__ = ["verify_webhook_signature"]
