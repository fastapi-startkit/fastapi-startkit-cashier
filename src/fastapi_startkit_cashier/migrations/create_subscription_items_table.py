from fastapi_startkit.container import Container
from fastapi_startkit.masoniteorm.migrations import Migration
from fastapi_startkit.masoniteorm.schema import Schema

from fastapi_startkit_cashier.config.cashier import DatabaseTablesConfig
from fastapi_startkit_cashier.config.protocol import DatabaseTablesConfigProtocol


def _configured_tables() -> DatabaseTablesConfigProtocol:
    try:
        container = Container.instance()
    except RuntimeError:
        container = None
    if container is not None and container.has("cashier.config"):
        return container.make("cashier.config").tables
    return DatabaseTablesConfig()


class CreateSubscriptionItemsTable(Migration):
    def __init__(
        self,
        connection: str,
        schema: Schema,
        tables: DatabaseTablesConfigProtocol | None = None,
    ) -> None:
        super().__init__(connection, schema.on(connection))
        resolved_tables = tables if tables is not None else _configured_tables()
        if not isinstance(resolved_tables, DatabaseTablesConfigProtocol):
            raise TypeError(f"Unsupported Cashier tables config {type(resolved_tables).__name__!r}")
        self.tables = resolved_tables

    async def up(self) -> None:
        if await self.schema.has_table(self.tables.subscription_items):
            return
        async with await self.schema.create(self.tables.subscription_items) as table:
            table.big_increments("id")
            table.unsigned_big_integer("subscription_id")
            table.string("stripe_id", 255)
            table.string("stripe_product", 255)
            table.string("stripe_price", 255)
            table.string("meter_id", 255, nullable=True)
            table.string("meter_event_name", 255, nullable=True)
            table.integer("quantity", nullable=True)
            table.timestamps()
            table.unique("stripe_id")
            table.index(["subscription_id", "stripe_price"])
            table.foreign("subscription_id").references("id").on(self.tables.subscriptions).on_delete("cascade")

    async def down(self) -> None:
        await self.schema.drop_table_if_exists(self.tables.subscription_items)


__all__ = ["CreateSubscriptionItemsTable"]
