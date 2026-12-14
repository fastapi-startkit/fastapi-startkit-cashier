from datetime import datetime, timezone
from typing import Any

from fastapi_startkit.container import Container

from .manager import CashierManager


def cashier_manager() -> CashierManager:
    return Container.instance().make("cashier")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def to_timestamp(value: datetime | int) -> int:
    if isinstance(value, int):
        return value
    dt = parse_datetime(value)
    if dt is None:
        raise ValueError(f"Unsupported datetime value {value!r}")
    return int(dt.timestamp())


def from_timestamp(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value, tz=timezone.utc)


def stripe_get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    value = getattr(obj, key, default)
    if value is default and hasattr(obj, "get"):
        try:
            return obj.get(key, default)
        except Exception:
            return default
    return value


async def persist_attributes(model: Any, values: dict[str, Any]) -> Any:
    for key, value in values.items():
        model.set_attribute(key, value)
    await model.save()
    return model


__all__ = [
    "cashier_manager",
    "from_timestamp",
    "parse_datetime",
    "persist_attributes",
    "stripe_get",
    "to_timestamp",
    "utc_now",
]
