from .manages_customer import ManagesCustomer
from .manages_invoices import ManagesInvoices
from .manages_payment_methods import ManagesPaymentMethods
from .manages_subscriptions import ManagesSubscriptions
from .performs_charges import PerformsCharges
from .performs_checkout import PerformsCheckout


class Billable(
    ManagesCustomer,
    ManagesPaymentMethods,
    ManagesSubscriptions,
    PerformsCharges,
    PerformsCheckout,
    ManagesInvoices,
):
    pass


__all__ = ["Billable"]
