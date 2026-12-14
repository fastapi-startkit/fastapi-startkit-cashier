from typing import TYPE_CHECKING, Any

from fastapi.responses import RedirectResponse

from .._internal import cashier_manager, persist_attributes, stripe_get
from ..exceptions import CustomerAlreadyCreated, InvalidCustomer


class ManagesCustomer:
    if TYPE_CHECKING:
        id: Any
        stripe_id: str | None
        pm_type: str | None
        pm_last_four: str | None
        trial_ends_at: Any

        async def update(self, values: dict[str, Any]) -> Any: ...

    def stripe_id_value(self) -> str | None:
        return getattr(self, "stripe_id", None)

    def has_stripe_id(self) -> bool:
        return bool(self.stripe_id_value())

    def assert_customer_exists(self) -> None:
        if not self.has_stripe_id():
            raise InvalidCustomer.not_yet_created(self)

    def stripe_name(self) -> str | None:
        return getattr(self, "name", None)

    def stripe_email(self) -> str | None:
        return getattr(self, "email", None)

    def stripe_phone(self) -> str | None:
        return getattr(self, "phone", None)

    def stripe_address(self) -> dict[str, Any] | None:
        return None

    def stripe_preferred_locales(self) -> list[str] | None:
        return None

    async def create_as_stripe_customer(self, options: dict[str, Any] | None = None) -> Any:
        if self.has_stripe_id():
            raise CustomerAlreadyCreated.exists(self)
        params: dict[str, Any] = {}
        if self.stripe_name() is not None:
            params["name"] = self.stripe_name()
        if self.stripe_email() is not None:
            params["email"] = self.stripe_email()
        if self.stripe_phone() is not None:
            params["phone"] = self.stripe_phone()
        if self.stripe_address() is not None:
            params["address"] = self.stripe_address()
        if self.stripe_preferred_locales() is not None:
            params["preferred_locales"] = self.stripe_preferred_locales()
        if options:
            params.update(options)
        client = cashier_manager().stripe()
        customer = await client.v1.customers.create_async(params=params)
        await persist_attributes(self, {"stripe_id": stripe_get(customer, "id")})
        return customer

    async def update_stripe_customer(self, options: dict[str, Any] | None = None) -> Any:
        self.assert_customer_exists()
        client = cashier_manager().stripe()
        return await client.v1.customers.update_async(self.stripe_id, params=options or {})

    async def create_or_get_stripe_customer(self, options: dict[str, Any] | None = None) -> Any:
        if self.has_stripe_id():
            return await self.as_stripe_customer()
        return await self.create_as_stripe_customer(options)

    async def as_stripe_customer(self, expand: list[str] | None = None) -> Any:
        self.assert_customer_exists()
        client = cashier_manager().stripe()
        params: dict[str, Any] = {}
        if expand:
            params["expand"] = expand
        return await client.v1.customers.retrieve_async(self.stripe_id, params=params or None)

    async def sync_stripe_customer_details(self) -> Any:
        params: dict[str, Any] = {}
        if self.stripe_name() is not None:
            params["name"] = self.stripe_name()
        if self.stripe_email() is not None:
            params["email"] = self.stripe_email()
        if self.stripe_phone() is not None:
            params["phone"] = self.stripe_phone()
        if self.stripe_address() is not None:
            params["address"] = self.stripe_address()
        if self.stripe_preferred_locales() is not None:
            params["preferred_locales"] = self.stripe_preferred_locales()
        return await self.update_stripe_customer(params)

    async def delete_stripe_customer(self) -> Any:
        self.assert_customer_exists()
        client = cashier_manager().stripe()
        deleted = await client.v1.customers.delete_async(self.stripe_id)
        await persist_attributes(
            self,
            {
                "stripe_id": None,
                "pm_type": None,
                "pm_last_four": None,
            },
        )
        return deleted

    async def billing_portal_url(
        self,
        return_url: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> str:
        self.assert_customer_exists()
        params: dict[str, Any] = {"customer": self.stripe_id}
        if return_url is not None:
            params["return_url"] = return_url
        if options:
            params.update(options)
        client = cashier_manager().stripe()
        session = await client.v1.billing_portal.sessions.create_async(params=params)
        return str(stripe_get(session, "url", ""))

    async def redirect_to_billing_portal(
        self,
        return_url: str | None = None,
        options: dict[str, Any] | None = None,
        status_code: int = 303,
    ) -> RedirectResponse:
        url = await self.billing_portal_url(return_url=return_url, options=options)
        return RedirectResponse(url=url, status_code=status_code)


__all__ = ["ManagesCustomer"]
