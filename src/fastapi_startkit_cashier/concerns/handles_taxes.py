from typing import TYPE_CHECKING, Any

from .._internal import stripe_get


class HandlesTaxes:
    if TYPE_CHECKING:
        stripe_id: str | None

        def has_stripe_id(self) -> bool: ...
        async def as_stripe_customer(self, expand: list[str] | None = None) -> Any: ...

    def tax_rates(self) -> list[str]:
        return []

    def price_tax_rates(self) -> dict[str, list[str]]:
        return {}

    async def is_tax_exempt(self) -> bool:
        if not self.has_stripe_id():
            return False
        customer = await self.as_stripe_customer()
        return stripe_get(customer, "tax_exempt") == "exempt"

    async def is_not_tax_exempt(self) -> bool:
        if not self.has_stripe_id():
            return True
        customer = await self.as_stripe_customer()
        return stripe_get(customer, "tax_exempt", "none") == "none"

    async def reverse_charge_applies(self) -> bool:
        if not self.has_stripe_id():
            return False
        customer = await self.as_stripe_customer()
        return stripe_get(customer, "tax_exempt") == "reverse"


__all__ = ["HandlesTaxes"]
