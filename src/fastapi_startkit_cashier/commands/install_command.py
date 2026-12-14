from fastapi_startkit.console.install_command import InstallCommand

from ..publishing import PUBLISHABLE_STUBS


class CashierInstallCommand(InstallCommand):
    name = "cashier:install"
    description = "Publish config/cashier.py and the Cashier migrations."

    stubs = PUBLISHABLE_STUBS

    def handle(self) -> int:
        status = super().handle()
        if status == 0:
            self.next_steps()
        return status

    def next_steps(self) -> None:
        self.line("")
        self.line("Next steps:")
        self.line("  Register the config in bootstrap/application.py:")
        self.line("    <info>from config.cashier import CashierConfig</info>")
        self.line("    <info>providers=[..., (CashierProvider, CashierConfig())]</info>")
        self.line("  Create the tables: <info>uv run python artisan db:migrate</info>")
        self.line("    (add --connection=<name> for a dedicated connection)")


__all__ = ["CashierInstallCommand"]
