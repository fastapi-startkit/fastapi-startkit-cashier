from collections.abc import Sequence
from typing import Any

from fastapi.responses import RedirectResponse

from .._internal import cashier_manager, stripe_get


def normalize_checkout_items(
    items: str | Sequence[str | dict[str, Any]] | dict[str, int],
) -> list[dict[str, Any]]:
    if isinstance(items, str):
        return [{"price": items, "quantity": 1}]
    if isinstance(items, dict):
        return [{"price": price_id, "quantity": quantity} for price_id, quantity in items.items()]
    line_items: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            line_items.append(dict(item))
        else:
            line_items.append({"price": item, "quantity": 1})
    return line_items


class GuestCheckout:
    def __init__(self) -> None:
        self._collect_tax_ids: bool = False

    def collect_tax_ids(self) -> "GuestCheckout":
        self._collect_tax_ids = True
        return self

    async def checkout(
        self,
        items: str | Sequence[str | dict[str, Any]] | dict[str, int],
        session_options: dict[str, Any] | None = None,
    ) -> "Checkout":
        data: dict[str, Any] = {
            "mode": "payment",
            "line_items": normalize_checkout_items(items),
        }
        if self._collect_tax_ids and "tax_id_collection" not in (session_options or {}):
            data["tax_id_collection"] = {"enabled": True}
        if session_options:
            data.update(session_options)
        return await Checkout.create(None, data)

    async def checkout_charge(
        self,
        amount: int,
        name: str,
        quantity: int = 1,
        session_options: dict[str, Any] | None = None,
    ) -> "Checkout":
        line_items: list[dict[str, Any]] = [
            {
                "price_data": {
                    "currency": cashier_manager().config.currency,
                    "product_data": {"name": name},
                    "unit_amount": amount,
                },
                "quantity": quantity,
            }
        ]
        return await self.checkout(line_items, session_options=session_options)


class Checkout:
    def __init__(self, owner: Any, session: Any) -> None:
        self._owner = owner
        self._session = session

    @classmethod
    def guest(cls) -> GuestCheckout:
        return GuestCheckout()

    @classmethod
    async def create(
        cls,
        owner: Any,
        session_options: dict[str, Any] | None = None,
        customer_options: dict[str, Any] | None = None,
        collect_tax_ids: bool = False,
    ) -> "Checkout":
        data: dict[str, Any] = dict(session_options or {})
        if owner is not None and "customer" not in data:
            customer = await owner.create_or_get_stripe_customer(customer_options)
            data["customer"] = stripe_get(customer, "id")
        if collect_tax_ids and "tax_id_collection" not in data:
            data["tax_id_collection"] = {"enabled": True}
            if data.get("customer") and "customer_update" not in data:
                data["customer_update"] = {"name": "auto", "address": "auto"}
        if cashier_manager().should_calculate_taxes() and "automatic_tax" not in data:
            data["automatic_tax"] = {"enabled": True}
        client = cashier_manager().stripe()
        session = await client.v1.checkout.sessions.create_async(params=data)
        return cls(owner, session)

    @property
    def id(self) -> str:
        return str(stripe_get(self._session, "id", ""))

    @property
    def url(self) -> str | None:
        return stripe_get(self._session, "url")

    def redirect(self, status_code: int = 303) -> RedirectResponse:
        if not self.url:
            raise ValueError(f'Checkout session "{self.id}" does not have a redirect URL.')
        return RedirectResponse(url=self.url, status_code=status_code)

    def as_stripe_checkout_session(self) -> Any:
        return self._session

    def __getattr__(self, key: str) -> Any:
        value = stripe_get(self._session, key)
        if value is not None:
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {key!r}")


__all__ = [
    "Checkout",
    "GuestCheckout",
    "normalize_checkout_items",
]
