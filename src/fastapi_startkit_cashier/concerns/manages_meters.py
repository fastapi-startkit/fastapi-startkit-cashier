from datetime import datetime
from typing import TYPE_CHECKING, Any

from .._internal import cashier_manager, stripe_get, to_timestamp


class ManagesMeters:
    if TYPE_CHECKING:
        stripe_id: str | None

        def assert_customer_exists(self) -> None: ...

    async def report_meter_event(
        self,
        event_name: str,
        payload: dict[str, Any] | None = None,
        identifier: str | None = None,
        timestamp: datetime | int | None = None,
    ) -> Any:
        self.assert_customer_exists()
        event_payload: dict[str, Any] = {
            "stripe_customer_id": self.stripe_id,
            **(payload or {}),
        }
        params: dict[str, Any] = {
            "event_name": event_name,
            "payload": event_payload,
        }
        if identifier is not None:
            params["identifier"] = identifier
        if timestamp is not None:
            params["timestamp"] = to_timestamp(timestamp)
        client = cashier_manager().stripe()
        return await client.v1.billing.meter_events.create_async(params=params)

    async def meter_event_summaries(
        self,
        meter_id: str,
        start_time: datetime | int,
        end_time: datetime | int,
        options: dict[str, Any] | None = None,
    ) -> list[Any]:
        self.assert_customer_exists()
        params: dict[str, Any] = {
            "customer": self.stripe_id,
            "start_time": to_timestamp(start_time),
            "end_time": to_timestamp(end_time),
            **(options or {}),
        }
        client = cashier_manager().stripe()
        response = await client.v1.billing.meters.event_summaries.list_async(meter_id, params=params)
        return list(stripe_get(response, "data", []) or [])


__all__ = ["ManagesMeters"]
