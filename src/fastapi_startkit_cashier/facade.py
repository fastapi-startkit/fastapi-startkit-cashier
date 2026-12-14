from fastapi_startkit.facades.Facade import Facade


class Cashier(metaclass=Facade):
    key = "cashier"


__all__ = ["Cashier"]
