from fastapi_startkit.container import Container
from fastapi_startkit.masoniteorm.migrations import Migration
from fastapi_startkit.masoniteorm.schema import Schema

from fastapi_startkit_cashier.config.cashier import CashierConfig, DatabaseTablesConfig
from fastapi_startkit_cashier.config.protocol import DatabaseTablesConfigProtocol


def _configured_tables_and_fk() -> tuple[DatabaseTablesConfigProtocol, str]:
    try:
        container = Container.instance()
    except RuntimeError:
        container = None
    if container is not None and container.has("cashier.config"):
        config = container.make("cashier.config")
        return config.tables, config.foreign_key
    defaults = CashierConfig()
    return DatabaseTablesConfig(), defaults.foreign_key


class CreateSubscriptionsTable(Migration):
    def __init__(
        self,
        connection: str,
        schema: Schema,
        tables: DatabaseTablesConfigProtocol | None = None,
        foreign_key: str | None = None,
    ) -> None:
        super().__init__(connection, schema.on(connection))
        default_tables, default_fk = _configured_tables_and_fk()
        resolved_tables = tables if tables is not None else default_tables
        if not isinstance(resolved_tables, DatabaseTablesConfigProtocol):
            raise TypeError(f"Unsupported Cashier tables config {type(resolved_tables).__name__!r}")
        self.tables = resolved_tables
        self.foreign_key = foreign_key if foreign_key is not None else default_fk

    async def up(self) -> None:
        if await self.schema.has_table(self.tables.subscriptions):
            return
        async with await self.schema.create(self.tables.subscriptions) as table:
            table.big_increments("id")
            table.unsigned_big_integer(self.foreign_key)
            table.string("type", 255)
            table.string("stripe_id", 255)
            table.string("stripe_status", 255)
            table.string("stripe_price", 255, nullable=True)
            table.integer("quantity", nullable=True)
            table.datetime("trial_ends_at", nullable=True)
            table.datetime("ends_at", nullable=True)
            table.timestamps()
            table.unique("stripe_id")
            table.index([self.foreign_key, "stripe_status"])

    async def down(self) -> None:
        await self.schema.drop_table_if_exists(self.tables.subscriptions)


__all__ = ["CreateSubscriptionsTable"]
