from typing import Any

from fastapi import Depends as FastAPIDepends
from fastapi.responses import JSONResponse
from fastapi_startkit import Depends
from fastapi_startkit.fastapi import Router

from ..config.protocol import CashierSettings
from ..manager import CashierManager
from .controller import WebhookController
from .signature import verify_webhook_signature


def build_webhook_router(manager: CashierManager) -> Router:
    prefix = manager.config.path.rstrip("/")
    router = Router(prefix=prefix, tags=["cashier"])
    controller = WebhookController(manager)

    async def handle_webhook(
        payload: dict[str, Any] = FastAPIDepends(verify_webhook_signature),
        settings: CashierSettings = Depends(CashierSettings),
    ) -> JSONResponse:
        return await controller.handle_webhook(payload)

    router.post("/webhook", handle_webhook)
    return router


__all__ = ["build_webhook_router"]
