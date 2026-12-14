from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

PACKAGE_ROOT: Traversable = files("fastapi_startkit_cashier")
STUBS: Traversable = PACKAGE_ROOT / "stubs"

CONFIG_SOURCE: Traversable = STUBS / "config.py.stub"
CONFIG_PATH = "config/cashier.py"

CUSTOMER_MIGRATION_SOURCE: Traversable = STUBS / "migrations" / "add_customer_columns.py.stub"
CUSTOMER_MIGRATION_PATH = "databases/migrations/2026_12_14_000001_add_customer_columns.py"

SUBSCRIPTIONS_MIGRATION_SOURCE: Traversable = STUBS / "migrations" / "create_subscriptions_table.py.stub"
SUBSCRIPTIONS_MIGRATION_PATH = "databases/migrations/2026_12_14_000002_create_subscriptions_table.py"

SUBSCRIPTION_ITEMS_MIGRATION_SOURCE: Traversable = STUBS / "migrations" / "create_subscription_items_table.py.stub"
SUBSCRIPTION_ITEMS_MIGRATION_PATH = "databases/migrations/2026_12_14_000003_create_subscription_items_table.py"

PUBLISHABLE_STUBS: tuple[tuple[Traversable, str], ...] = (
    (CONFIG_SOURCE, CONFIG_PATH),
    (CUSTOMER_MIGRATION_SOURCE, CUSTOMER_MIGRATION_PATH),
    (SUBSCRIPTIONS_MIGRATION_SOURCE, SUBSCRIPTIONS_MIGRATION_PATH),
    (SUBSCRIPTION_ITEMS_MIGRATION_SOURCE, SUBSCRIPTION_ITEMS_MIGRATION_PATH),
)

PACKAGE_DIR = Path(__file__).resolve().parent
PUBLISHABLE_PATHS: dict[str | Path, str] = {
    PACKAGE_DIR / "stubs" / "config.py.stub": CONFIG_PATH,
    PACKAGE_DIR / "stubs" / "migrations" / "add_customer_columns.py.stub": CUSTOMER_MIGRATION_PATH,
    PACKAGE_DIR / "stubs" / "migrations" / "create_subscriptions_table.py.stub": SUBSCRIPTIONS_MIGRATION_PATH,
    PACKAGE_DIR / "stubs" / "migrations" / "create_subscription_items_table.py.stub": SUBSCRIPTION_ITEMS_MIGRATION_PATH,
}

__all__ = [
    "CONFIG_PATH",
    "CONFIG_SOURCE",
    "CUSTOMER_MIGRATION_PATH",
    "CUSTOMER_MIGRATION_SOURCE",
    "PACKAGE_DIR",
    "PACKAGE_ROOT",
    "PUBLISHABLE_PATHS",
    "PUBLISHABLE_STUBS",
    "STUBS",
    "SUBSCRIPTION_ITEMS_MIGRATION_PATH",
    "SUBSCRIPTION_ITEMS_MIGRATION_SOURCE",
    "SUBSCRIPTIONS_MIGRATION_PATH",
    "SUBSCRIPTIONS_MIGRATION_SOURCE",
]
