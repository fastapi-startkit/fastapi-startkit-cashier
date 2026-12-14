import importlib
from typing import Any

import stripe

from .config.protocol import CashierSettings
from .invoices.renderer import InvoiceRenderer, StripeInvoiceRenderer

CURRENCY_SYMBOLS: dict[str, str] = {
    "usd": "$",
    "eur": "€",
    "gbp": "£",
    "jpy": "¥",
    "cad": "CA$",
    "aud": "A$",
    "chf": "CHF ",
    "inr": "₹",
}

ZERO_DECIMAL_CURRENCIES: frozenset[str] = frozenset(
    {
        "bif",
        "clp",
        "djf",
        "gnf",
        "jpy",
        "kmf",
        "krw",
        "mga",
        "pyg",
        "rwf",
        "ugx",
        "vnd",
        "vuv",
        "xaf",
        "xof",
        "xpf",
    }
)


def _resolve_model(model: Any) -> type[Any]:
    if isinstance(model, str):
        module_path, _, attr = model.rpartition(".")
        if not module_path:
            raise ValueError(f"Invalid model import path {model!r}")
        module = importlib.import_module(module_path)
        return getattr(module, attr)
    return model


class CashierManager:
    def __init__(self, config: CashierSettings) -> None:
        self.config = config
        self._stripe_client: Any = None
        self._customer_model: type[Any] | None = None
        self._subscription_model: type[Any] | None = None
        self._subscription_item_model: type[Any] | None = None
        self._invoice_renderer: InvoiceRenderer | None = None
        self._calculate_taxes: bool | None = None

    def stripe(self) -> Any:
        if self._stripe_client is None:
            if not self.config.secret:
                raise RuntimeError("Stripe secret key is not configured. Set STRIPE_SECRET in your environment.")
            self._stripe_client = stripe.StripeClient(self.config.secret)
        return self._stripe_client

    def set_stripe_client(self, client: Any) -> None:
        self._stripe_client = client

    def reset_stripe_client(self) -> None:
        self._stripe_client = None

    def use_customer_model(self, model: type[Any]) -> None:
        self._customer_model = model

    def customer_model(self) -> type[Any]:
        if self._customer_model is not None:
            return self._customer_model
        if self.config.customer_model is not None:
            return _resolve_model(self.config.customer_model)
        raise RuntimeError("No Cashier customer model configured. Set CashierConfig.customer_model.")

    def use_subscription_model(self, model: type[Any]) -> None:
        self._subscription_model = model

    def subscription_model(self) -> type[Any]:
        if self._subscription_model is not None:
            return self._subscription_model
        from .models.subscription import Subscription

        return Subscription

    def use_subscription_item_model(self, model: type[Any]) -> None:
        self._subscription_item_model = model

    def subscription_item_model(self) -> type[Any]:
        if self._subscription_item_model is not None:
            return self._subscription_item_model
        from .models.subscription_item import SubscriptionItem

        return SubscriptionItem

    def foreign_key(self) -> str:
        return self.config.foreign_key

    def use_invoice_renderer(self, renderer: InvoiceRenderer | type[InvoiceRenderer]) -> None:
        self._invoice_renderer = renderer() if isinstance(renderer, type) else renderer

    def invoice_renderer(self) -> InvoiceRenderer:
        if self._invoice_renderer is not None:
            return self._invoice_renderer
        return StripeInvoiceRenderer()

    def calculate_taxes(self, enabled: bool = True) -> None:
        self._calculate_taxes = enabled

    def should_calculate_taxes(self) -> bool:
        if self._calculate_taxes is not None:
            return self._calculate_taxes
        return self.config.calculate_taxes

    async def find_billable(self, stripe_id: str | None) -> Any | None:
        if not stripe_id:
            return None
        model = self.customer_model()
        return await model.where("stripe_id", stripe_id).first()

    def format_amount(
        self,
        amount: int,
        currency: str | None = None,
        locale: str | None = None,
    ) -> str:
        code = (currency or self.config.currency).lower()
        symbol = CURRENCY_SYMBOLS.get(code, f"{code.upper()} ")
        negative = amount < 0
        absolute = abs(amount)
        if code in ZERO_DECIMAL_CURRENCIES:
            formatted = f"{symbol}{absolute:,}"
        else:
            formatted = f"{symbol}{absolute / 100:,.2f}"
        return f"-{formatted}" if negative else formatted


__all__ = [
    "CURRENCY_SYMBOLS",
    "CashierManager",
    "ZERO_DECIMAL_CURRENCIES",
]
