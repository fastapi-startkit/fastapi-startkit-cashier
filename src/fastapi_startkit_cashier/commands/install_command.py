from fastapi_startkit.console.install_command import InstallCommand, ProviderEntry

from ..publishing import PUBLISHABLE_STUBS


class CashierInstallCommand(InstallCommand):
    name = "cashier:install"
    description = "Publish config/cashier.py, Cashier migrations, and register CashierProvider."

    stubs = PUBLISHABLE_STUBS
    providers = (ProviderEntry.of("fastapi_startkit_cashier.CashierProvider", "config.cashier.CashierConfig"),)

    def handle(self) -> int:
        status = super().handle()
        if status == 0:
            self.next_steps()
        return status

    def next_steps(self) -> None:
        self.line("")
        self.line("Next steps:")
        self.line("  Configure STRIPE_KEY, STRIPE_SECRET, and STRIPE_WEBHOOK_SECRET in .env")
        self.line("  Create the tables: <info>uv run python artisan db:migrate</info>")
        self.line("    (add --connection=<name> for a dedicated connection)")


__all__ = ["CashierInstallCommand"]
