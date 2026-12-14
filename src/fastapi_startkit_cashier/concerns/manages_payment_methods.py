from typing import TYPE_CHECKING, Any

from .._internal import cashier_manager, persist_attributes, stripe_get
from ..wrappers.payment_method import PaymentMethod


class ManagesPaymentMethods:
    if TYPE_CHECKING:
        stripe_id: str | None
        pm_type: str | None
        pm_last_four: str | None

        def has_stripe_id(self) -> bool: ...
        def assert_customer_exists(self) -> None: ...
        async def as_stripe_customer(self, expand: list[str] | None = None) -> Any: ...
        async def update_stripe_customer(self, options: dict[str, Any] | None = None) -> Any: ...
        async def update(self, values: dict[str, Any]) -> Any: ...

    async def create_setup_intent(self, options: dict[str, Any] | None = None) -> Any:
        params: dict[str, Any] = dict(options or {})
        if self.has_stripe_id():
            params.setdefault("customer", self.stripe_id)
        client = cashier_manager().stripe()
        return await client.v1.setup_intents.create_async(params=params)

    async def add_payment_method(self, payment_method: Any) -> PaymentMethod:
        self.assert_customer_exists()
        stripe_pm = await self._resolve_stripe_payment_method(payment_method)
        if stripe_get(stripe_pm, "customer") != self.stripe_id:
            client = cashier_manager().stripe()
            stripe_pm = await client.v1.payment_methods.attach_async(
                stripe_get(stripe_pm, "id"),
                params={"customer": self.stripe_id},
            )
        return PaymentMethod(self, stripe_pm)

    async def delete_payment_method(self, payment_method: Any) -> None:
        self.assert_customer_exists()
        stripe_pm = await self._resolve_stripe_payment_method(payment_method)
        pm_id = stripe_get(stripe_pm, "id")
        customer = await self.as_stripe_customer()
        invoice_settings = stripe_get(customer, "invoice_settings")
        default_pm = stripe_get(invoice_settings, "default_payment_method")
        default_pm_id = (
            stripe_get(default_pm, "id") if isinstance(default_pm, dict) or hasattr(default_pm, "id") else default_pm
        )
        client = cashier_manager().stripe()
        await client.v1.payment_methods.detach_async(pm_id)
        if default_pm_id == pm_id:
            await persist_attributes(self, {"pm_type": None, "pm_last_four": None})

    async def update_default_payment_method(self, payment_method: Any) -> PaymentMethod:
        self.assert_customer_exists()
        pm = await self.add_payment_method(payment_method)
        await self.update_stripe_customer({"invoice_settings": {"default_payment_method": pm.id}})
        await self._fill_payment_method_details(pm.as_stripe_payment_method())
        return pm

    async def update_default_payment_method_from_stripe(self) -> Any:
        default_pm = await self.default_payment_method()
        if default_pm is not None:
            await self._fill_payment_method_details(default_pm.as_stripe_payment_method())
        else:
            await persist_attributes(self, {"pm_type": None, "pm_last_four": None})
        return self

    async def default_payment_method(self) -> PaymentMethod | None:
        if not self.has_stripe_id():
            return None
        customer = await self.as_stripe_customer(expand=["invoice_settings.default_payment_method"])
        invoice_settings = stripe_get(customer, "invoice_settings")
        default_pm = stripe_get(invoice_settings, "default_payment_method")
        if not default_pm:
            return None
        if isinstance(default_pm, str):
            default_pm = await self._resolve_stripe_payment_method(default_pm)
        return PaymentMethod(self, default_pm)

    async def has_default_payment_method(self) -> bool:
        return bool(getattr(self, "pm_type", None))

    async def payment_methods(
        self,
        type: str | None = None,
        parameters: dict[str, Any] | None = None,
    ) -> list[PaymentMethod]:
        if not self.has_stripe_id():
            return []
        params: dict[str, Any] = {"customer": self.stripe_id, **(parameters or {})}
        if type is not None:
            params["type"] = type
        client = cashier_manager().stripe()
        result = await client.v1.payment_methods.list_async(params=params)
        data = stripe_get(result, "data", [])
        return [PaymentMethod(self, pm) for pm in data]

    async def find_payment_method(self, payment_method_id: str) -> PaymentMethod | None:
        if not self.has_stripe_id():
            return None
        stripe_pm = await self._resolve_stripe_payment_method(payment_method_id)
        if stripe_pm is None:
            return None
        return PaymentMethod(self, stripe_pm)

    async def has_payment_method(self, type: str | None = None) -> bool:
        return len(await self.payment_methods(type)) > 0

    async def delete_payment_methods(self, type: str | None = None) -> None:
        for pm in await self.payment_methods(type):
            await pm.delete()

    async def _resolve_stripe_payment_method(self, payment_method: Any) -> Any:
        if isinstance(payment_method, PaymentMethod):
            return payment_method.as_stripe_payment_method()
        if isinstance(payment_method, str):
            client = cashier_manager().stripe()
            return await client.v1.payment_methods.retrieve_async(payment_method)
        return payment_method

    async def _fill_payment_method_details(self, stripe_pm: Any) -> None:
        pm_type = stripe_get(stripe_pm, "type")
        if pm_type == "card":
            card = stripe_get(stripe_pm, "card")
            await persist_attributes(
                self,
                {
                    "pm_type": stripe_get(card, "brand"),
                    "pm_last_four": stripe_get(card, "last4"),
                },
            )
        else:
            type_data = stripe_get(stripe_pm, pm_type) if pm_type else None
            await persist_attributes(
                self,
                {
                    "pm_type": pm_type,
                    "pm_last_four": stripe_get(type_data, "last4"),
                },
            )


__all__ = ["ManagesPaymentMethods"]
