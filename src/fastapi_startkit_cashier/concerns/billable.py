from .manages_customer import ManagesCustomer
from .manages_payment_methods import ManagesPaymentMethods
from .manages_subscriptions import ManagesSubscriptions


class Billable(ManagesCustomer, ManagesPaymentMethods, ManagesSubscriptions):
    pass


__all__ = ["Billable"]
