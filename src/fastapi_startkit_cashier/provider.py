from fastapi_startkit.support import Provider

from .commands import CashierInstallCommand
from .config import CashierConfig
from .config.protocol import CashierConfigProtocol
from .manager import CashierManager
from .publishing import PUBLISHABLE_STUBS
from .webhooks.routes import build_webhook_router


class CashierProvider(Provider):
    provider_key = "cashier"

    def register(self) -> None:
        self.publishes(dict(PUBLISHABLE_STUBS))
        config = CashierConfig() if self._config in (None, {}) else self._config
        if not isinstance(config, CashierConfigProtocol):
            raise TypeError(f"Unsupported Cashier config {type(config).__name__!r}")
        self.cashier_config = config
        self.cashier = CashierManager(config)
        self.app.bind("cashier.config", config)
        self.app.bind(CashierConfig, config)
        self.app.bind("cashier", self.cashier)
        self.app.bind(CashierManager, self.cashier)

    def boot(self) -> None:
        self.commands([CashierInstallCommand])
        if not self.cashier_config.register_routes:
            return
        fastapi = self.app.fastapi
        fastapi.include_router(build_webhook_router(self.cashier))


__all__ = ["CashierProvider"]
