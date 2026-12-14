from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from ..manager import CashierManager
from .controller import WebhookController
from .signature import make_signature_verifier


def build_webhook_router(manager: CashierManager) -> APIRouter:
    prefix = manager.config.path.rstrip("/")
    router = APIRouter(prefix=prefix, tags=["cashier"])
    controller = WebhookController(manager)
    verify = make_signature_verifier(manager)

    @router.post("/webhook")
    async def handle_webhook(payload: dict[str, Any] = Depends(verify)) -> JSONResponse:
        return await controller.handle_webhook(payload)

    return router


__all__ = ["build_webhook_router"]
