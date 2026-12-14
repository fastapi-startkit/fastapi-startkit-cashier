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


class AddCustomerColumns(Migration):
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
        if not await self.schema.has_table(self.tables.customers):
            return
        async with await self.schema.table(self.tables.customers) as table:
            if not await self.schema.has_column(self.tables.customers, "stripe_id"):
                table.string("stripe_id", 255, nullable=True)
                table.index("stripe_id")
            if not await self.schema.has_column(self.tables.customers, "pm_type"):
                table.string("pm_type", 255, nullable=True)
            if not await self.schema.has_column(self.tables.customers, "pm_last_four"):
                table.string("pm_last_four", 4, nullable=True)
            if not await self.schema.has_column(self.tables.customers, "trial_ends_at"):
                table.datetime("trial_ends_at", nullable=True)

    async def down(self) -> None:
        if not await self.schema.has_table(self.tables.customers):
            return
        columns = [
            col
            for col in ("stripe_id", "pm_type", "pm_last_four", "trial_ends_at")
            if await self.schema.has_column(self.tables.customers, col)
        ]
        if not columns:
            return
        async with await self.schema.table(self.tables.customers) as table:
            table.drop_column(*columns)


__all__ = ["AddCustomerColumns"]
