import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from fastapi_startkit.application import Application
from fastapi_startkit.fastapi.providers.fastapi_provider import FastAPIProvider
from fastapi_startkit.masoniteorm.config.config import SQLiteConfig
from fastapi_startkit.masoniteorm.config.database import DatabaseConfig
from fastapi_startkit.masoniteorm.providers.DatabaseProvider import DatabaseProvider

from fastapi_startkit_cashier import (
    Cashier,
    CashierConfig,
    CashierConfigProtocol,
    CashierManager,
    CashierProvider,
    CashierSettings,
    CustomerAlreadyCreated,
    DatabaseTablesConfig,
    DatabaseTablesConfigProtocol,
    DatabaseTablesSettings,
    IncompletePayment,
    InvalidCustomer,
    InvalidPaymentMethod,
    Payment,
    SubscriptionUpdateFailure,
    WebhookConfig,
    WebhookConfigProtocol,
    WebhookSettings,
)
from fastapi_startkit_cashier.migrations import (
    AddCustomerColumns,
    CreateSubscriptionItemsTable,
    CreateSubscriptionsTable,
)
from fastapi_startkit_cashier.publishing import (
    CONFIG_PATH,
    CUSTOMER_MIGRATION_PATH,
    SUBSCRIPTION_ITEMS_MIGRATION_PATH,
    SUBSCRIPTIONS_MIGRATION_PATH,
)
from tests.base import CashierTestCase, User


def _tables_in(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


BOOTSTRAP_STUB = """from fastapi_startkit.application import Application
from fastapi_startkit.fastapi.providers.fastapi_provider import FastAPIProvider

app = Application(
    providers=[
        FastAPIProvider,
    ],
)
"""


class TestConfigAndProvider(CashierTestCase):
    async def test_protocols_and_bindings(self) -> None:
        self.assertIsInstance(self.cashier_config, CashierSettings)
        self.assertIsInstance(self.cashier_config, CashierConfigProtocol)
        self.assertIsInstance(self.cashier_config.webhook, WebhookSettings)
        self.assertIsInstance(self.cashier_config.webhook, WebhookConfigProtocol)
        self.assertIsInstance(self.cashier_config.tables, DatabaseTablesSettings)
        self.assertIsInstance(self.cashier_config.tables, DatabaseTablesConfigProtocol)
        self.assertIs(self.app.make(CashierSettings), self.cashier_config)
        self.assertIs(self.app.make("cashier.config"), self.cashier_config)
        self.assertIs(self.app.make(CashierConfig), self.cashier_config)
        self.assertEqual(self.app.make("config").get("cashier.currency"), "usd")
        self.assertIsInstance(self.app.make("cashier"), CashierManager)
        self.assertIs(Cashier.customer_model(), User)

    async def test_exception_manager_renders_and_dont_report(self) -> None:
        manager = self.app.exception_manager
        user = await self.create_user()
        payment = Payment(
            {
                "id": "pi_exc_1",
                "amount": 2500,
                "currency": "usd",
                "status": "requires_action",
                "client_secret": "pi_exc_1_secret",
            }
        )
        sca_exc = IncompletePayment.payment_action_required(payment)
        self.assertFalse(manager.should_report(sca_exc))
        sca_response = await manager.render(sca_exc, {})
        self.assertEqual(sca_response.status_code, 402)
        sca_body = json.loads(sca_response.body)
        self.assertEqual(sca_body["error"], "PaymentActionRequired")
        self.assertEqual(sca_body["payment_intent_id"], "pi_exc_1")
        self.assertEqual(sca_body["client_secret"], "pi_exc_1_secret")

        invalid_customer = InvalidCustomer.not_yet_created(user)
        self.assertFalse(manager.should_report(invalid_customer))
        self.assertEqual((await manager.render(invalid_customer, {})).status_code, 400)

        already_created = CustomerAlreadyCreated("exists")
        self.assertFalse(manager.should_report(already_created))
        self.assertEqual((await manager.render(already_created, {})).status_code, 409)

        invalid_pm = InvalidPaymentMethod("invalid")
        self.assertFalse(manager.should_report(invalid_pm))
        self.assertEqual((await manager.render(invalid_pm, {})).status_code, 400)

        update_failure = SubscriptionUpdateFailure("cannot update")
        self.assertFalse(manager.should_report(update_failure))
        self.assertEqual((await manager.render(update_failure, {})).status_code, 422)

    async def test_format_amount(self) -> None:
        self.assertEqual(Cashier.format_amount(1000), "$10.00")
        self.assertEqual(Cashier.format_amount(-2550, "usd"), "-$25.50")
        self.assertEqual(Cashier.format_amount(1999, "eur"), "€19.99")
        self.assertEqual(Cashier.format_amount(500, "jpy"), "¥500")
        self.assertEqual(Cashier.format_amount(123456, "brl"), "BRL 1,234.56")

    async def test_customer_model_dotted_string_and_missing(self) -> None:
        manager = CashierManager(CashierConfig(customer_model="tests.base.User"))
        self.assertIs(manager.customer_model(), User)
        empty_manager = CashierManager(CashierConfig())
        with self.assertRaises(RuntimeError):
            empty_manager.customer_model()

    async def test_stripe_client_requires_secret_when_unset(self) -> None:
        manager = CashierManager(CashierConfig(secret=None))
        with self.assertRaises(RuntimeError):
            manager.stripe()
        configured = CashierManager(CashierConfig(secret="sk_test_valid"))
        self.assertIsNotNone(configured.stripe())

    async def test_invalid_config_rejected_by_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TypeError):
                Application(
                    base_path=Path(tmp),
                    providers=[FastAPIProvider, (CashierProvider, object())],
                )

    async def test_register_routes_false_skips_webhook_route(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = Application(
                base_path=Path(tmp),
                providers=[
                    FastAPIProvider,
                    (CashierProvider, CashierConfig(register_routes=False)),
                ],
            )
            paths = {getattr(route, "path", None) for route in app.fastapi.routes}
            self.assertNotIn("/stripe/webhook", paths)

    async def test_migrations_down_reverts_schema(self) -> None:
        schema = self.app.make("db").get_schema_builder().on("main")
        await CreateSubscriptionItemsTable("main", schema).down()
        await CreateSubscriptionsTable("main", schema).down()
        await AddCustomerColumns("main", schema).down()
        tables = _tables_in(self.tmp_path / "test.sqlite")
        self.assertNotIn("subscriptions", tables)
        self.assertNotIn("subscription_items", tables)


class TestInstallCommand(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._temp_dir.name)
        bootstrap = self.tmp_path / "bootstrap" / "application.py"
        bootstrap.parent.mkdir(parents=True, exist_ok=True)
        bootstrap.write_text(BOOTSTRAP_STUB, encoding="utf-8")
        sys.path.insert(0, str(self.tmp_path))

    def tearDown(self) -> None:
        if str(self.tmp_path) in sys.path:
            sys.path.remove(str(self.tmp_path))
        for name in [name for name in sys.modules if name.startswith("databases")]:
            del sys.modules[name]
        self._temp_dir.cleanup()

    def _build_app(self) -> Application:
        databases = DatabaseConfig(
            default="main",
            connections={
                "main": SQLiteConfig(database=str(self.tmp_path / "app.sqlite")),
                "billing": SQLiteConfig(database=str(self.tmp_path / "billing.sqlite")),
            },
        )
        return Application(
            base_path=self.tmp_path,
            providers=[
                FastAPIProvider,
                (DatabaseProvider, databases),
                (CashierProvider, CashierConfig(tables=DatabaseTablesConfig(), webhook=WebhookConfig())),
            ],
        )

    def test_install_publishes_stubs_and_registers_provider(self) -> None:
        app = self._build_app()
        names = {command.name for command in app.commands}
        self.assertIn("cashier:install", names)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            status = app.run("cashier:install")
        self.assertEqual(status, 0)
        self.assertTrue((self.tmp_path / CONFIG_PATH).exists())
        self.assertTrue((self.tmp_path / CUSTOMER_MIGRATION_PATH).exists())
        self.assertTrue((self.tmp_path / SUBSCRIPTIONS_MIGRATION_PATH).exists())
        self.assertTrue((self.tmp_path / SUBSCRIPTION_ITEMS_MIGRATION_PATH).exists())
        bootstrap_text = (self.tmp_path / "bootstrap" / "application.py").read_text(encoding="utf-8")
        self.assertIn("from fastapi_startkit_cashier import CashierProvider", bootstrap_text)
        self.assertIn("from config.cashier import CashierConfig", bootstrap_text)
        self.assertIn("(CashierProvider, CashierConfig)", bootstrap_text)
        self.assertIn("db:migrate", buffer.getvalue())

    def test_install_skips_existing_unless_forced(self) -> None:
        app = self._build_app()
        config_file = self.tmp_path / CONFIG_PATH
        config_file.parent.mkdir(parents=True, exist_ok=True)
        config_file.write_text("custom")
        with redirect_stdout(io.StringIO()):
            app.run("cashier:install")
        self.assertEqual(config_file.read_text(), "custom")
        with redirect_stdout(io.StringIO()):
            app.run("cashier:install", "--force")
        self.assertIn("class CashierConfig", config_file.read_text())

    def test_db_migrate_honors_connection_option(self) -> None:
        app = self._build_app()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(app.run("cashier:install"), 0)
            self.assertEqual(app.run("db:migrate", "--connection=billing"), 0)
        tables = _tables_in(self.tmp_path / "billing.sqlite")
        self.assertIn("subscriptions", tables)
        self.assertIn("subscription_items", tables)
