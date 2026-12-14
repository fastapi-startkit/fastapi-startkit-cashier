from pathlib import Path
from typing import Any

from fastapi import Depends, HTTPException
from fastapi.responses import RedirectResponse
from fastapi_startkit.application import Application
from fastapi_startkit.events import EventServiceProvider
from fastapi_startkit.fastapi import Router
from fastapi_startkit.fastapi.providers.fastapi_provider import FastAPIProvider
from fastapi_startkit.masoniteorm.config.config import SQLiteConfig
from fastapi_startkit.masoniteorm.config.database import DatabaseConfig
from fastapi_startkit.masoniteorm.providers.DatabaseProvider import DatabaseProvider
from pydantic import BaseModel

from fastapi_startkit_cashier import (
    CashierConfig,
    CashierProvider,
    CashierSettings,
    WebhookConfig,
)

from .models import User


class SubscribePayload(BaseModel):
    user_id: int
    price_id: str
    payment_method: str | None = None
    coupon: str | None = None
    trial_days: int | None = None


class CheckoutPayload(BaseModel):
    user_id: int
    price_id: str
    success_url: str
    cancel_url: str
    allow_promotion_codes: bool = True
    collect_tax_ids: bool = False


def get_cashier_settings(application: Application) -> CashierSettings:
    return application.make("cashier.config")


def create_app(
    base_path: Path | None = None,
    database_path: str | None = None,
    cashier_config: CashierConfig | None = None,
    env: str | None = None,
) -> Application:
    root = base_path or Path(__file__).resolve().parent
    db_file = database_path or str(root / "demo.sqlite")
    db_config = DatabaseConfig(
        default="main",
        connections={"main": SQLiteConfig(database=db_file)},
    )
    config = cashier_config or CashierConfig(
        customer_model=User,
        webhook=WebhookConfig(),
    )
    application = Application(
        base_path=root,
        env=env,
        providers=[
            FastAPIProvider,
            (DatabaseProvider, db_config),
            EventServiceProvider,
            (CashierProvider, config),
        ],
    )

    def settings_dependency() -> CashierSettings:
        return get_cashier_settings(application)

    router = Router(prefix="/billing")

    async def billing_settings(settings: CashierSettings = Depends(settings_dependency)) -> dict[str, Any]:
        return {
            "currency": settings.currency,
            "path": settings.path,
            "calculate_taxes": settings.calculate_taxes,
        }

    async def subscribe(payload: SubscribePayload) -> dict[str, Any]:
        user = await User.find(payload.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found.")
        builder = user.new_subscription("default", payload.price_id)
        if payload.trial_days is not None:
            builder = builder.trial_days(payload.trial_days)
        if payload.coupon is not None:
            builder = builder.with_coupon(payload.coupon)
        subscription = await builder.create(payload.payment_method)
        return {
            "id": subscription.id,
            "stripe_id": subscription.stripe_id,
            "stripe_status": subscription.stripe_status,
            "stripe_price": subscription.stripe_price,
        }

    async def checkout_session(payload: CheckoutPayload) -> dict[str, Any]:
        user = await User.find(payload.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found.")
        builder = user.new_subscription("default", payload.price_id)
        if payload.allow_promotion_codes:
            builder = builder.allow_promotion_codes()
        if payload.collect_tax_ids:
            builder = builder.collect_tax_ids()
        session = await builder.checkout(
            session_options={
                "success_url": payload.success_url,
                "cancel_url": payload.cancel_url,
            }
        )
        return {
            "id": session.id,
            "url": session.url,
        }

    async def billing_portal(user_id: int, return_url: str = "/") -> RedirectResponse:
        user = await User.find(user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found.")
        return await user.redirect_to_billing_portal(return_url=return_url)

    router.get("/settings", billing_settings)
    router.post("/subscribe", subscribe)
    router.post("/checkout", checkout_session)
    router.get("/portal/{user_id}", billing_portal)
    application.include_router(router.router)
    return application


__all__ = [
    "CheckoutPayload",
    "SubscribePayload",
    "create_app",
    "get_cashier_settings",
]
