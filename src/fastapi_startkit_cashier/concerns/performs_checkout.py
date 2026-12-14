from collections.abc import Sequence
from typing import Any

from .._internal import cashier_manager
from ..wrappers.checkout import Checkout, normalize_checkout_items


class PerformsCheckout:
    async def checkout(
        self,
        items: str | Sequence[str | dict[str, Any]] | dict[str, int],
        session_options: dict[str, Any] | None = None,
        customer_options: dict[str, Any] | None = None,
        collect_tax_ids: bool = False,
    ) -> Checkout:
        data: dict[str, Any] = {
            "mode": "payment",
            "line_items": normalize_checkout_items(items),
        }
        if session_options:
            data.update(session_options)
        return await Checkout.create(self, data, customer_options, collect_tax_ids=collect_tax_ids)

    async def checkout_charge(
        self,
        amount: int,
        name: str,
        quantity: int = 1,
        session_options: dict[str, Any] | None = None,
        customer_options: dict[str, Any] | None = None,
        collect_tax_ids: bool = False,
    ) -> Checkout:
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
        return await self.checkout(
            line_items,
            session_options=session_options,
            customer_options=customer_options,
            collect_tax_ids=collect_tax_ids,
        )


__all__ = ["PerformsCheckout"]
