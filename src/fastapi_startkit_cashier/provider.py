from typing import Any

from fastapi.responses import JSONResponse
from fastapi_startkit.support import Provider

from .commands import CashierInstallCommand, CashierWebhookCommand
from .config import CashierConfig, CashierSettings
from .exceptions import (
    CustomerAlreadyCreated,
    IncompletePayment,
    InvalidCoupon,
    InvalidCustomer,
    InvalidInvoice,
    InvalidPaymentMethod,
    PaymentActionRequired,
    PaymentFailure,
    SubscriptionUpdateFailure,
)
from .manager import CashierManager
from .publishing import PUBLISHABLE_PATHS


def _render_incomplete_payment(request: Any, exc: IncompletePayment) -> JSONResponse:
    return JSONResponse(
        status_code=402,
        content={
            "error": type(exc).__name__,
            "message": str(exc),
            "payment_intent_id": exc.payment.id,
            "client_secret": exc.payment.client_secret,
            "status": exc.payment.status,
        },
    )


def _render_bad_request(request: Any, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"error": type(exc).__name__, "message": str(exc)},
    )


def _render_conflict(request: Any, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={"error": type(exc).__name__, "message": str(exc)},
    )


def _render_unprocessable(request: Any, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"error": type(exc).__name__, "message": str(exc)},
    )


class CashierProvider(Provider):
    provider_key = "cashier"

    def config(self) -> CashierSettings:
        source = CashierConfig() if self._config in (None, {}) else self._config
        self.cashier_settings = self.validate_config(CashierSettings, source)
        self.app.bind("cashier.config", self.cashier_settings)
        return self.cashier_settings

    def register(self) -> None:
        self.publishes(PUBLISHABLE_PATHS)
        self.cashier = CashierManager(self.cashier_settings)
        self.app.bind("cashier", self.cashier)
        self.app.bind(CashierManager, self.cashier)

    def boot(self) -> None:
        self.commands([CashierInstallCommand, CashierWebhookCommand])
        self._register_exception_handlers()
        if not self.cashier_settings.register_routes:
            return
        from .webhooks.routes import build_webhook_router

        router = build_webhook_router(self.cashier)
        self.app.include_router(router.router)

    def _register_exception_handlers(self) -> None:
        manager = self.app.exception_manager
        manager.dont_report(
            [
                CustomerAlreadyCreated,
                IncompletePayment,
                InvalidCoupon,
                InvalidCustomer,
                InvalidInvoice,
                InvalidPaymentMethod,
                SubscriptionUpdateFailure,
            ]
        )
        manager.register_render(IncompletePayment, _render_incomplete_payment)
        manager.register_render(PaymentActionRequired, _render_incomplete_payment)
        manager.register_render(PaymentFailure, _render_incomplete_payment)
        manager.register_render(InvalidCoupon, _render_bad_request)
        manager.register_render(InvalidCustomer, _render_bad_request)
        manager.register_render(InvalidInvoice, _render_bad_request)
        manager.register_render(InvalidPaymentMethod, _render_bad_request)
        manager.register_render(CustomerAlreadyCreated, _render_conflict)
        manager.register_render(SubscriptionUpdateFailure, _render_unprocessable)


__all__ = ["CashierProvider"]
