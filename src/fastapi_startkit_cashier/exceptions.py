from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .wrappers.payment import Payment


class CashierException(Exception):
    pass


class CustomerAlreadyCreated(CashierException):
    @classmethod
    def exists(cls, owner: Any) -> "CustomerAlreadyCreated":
        return cls(f"{type(owner).__name__} is already a Stripe customer with ID {owner.stripe_id}.")


class InvalidCustomer(CashierException):
    @classmethod
    def not_yet_created(cls, owner: Any) -> "InvalidCustomer":
        return cls(f"{type(owner).__name__} is not a Stripe customer yet. See the create_as_stripe_customer method.")


class IncompletePayment(CashierException):
    def __init__(self, payment: "Payment", message: str = "The payment attempt failed.") -> None:
        super().__init__(message)
        self.payment = payment

    @classmethod
    def payment_action_required(cls, payment: "Payment") -> "PaymentActionRequired":
        return PaymentActionRequired(
            payment,
            "The payment attempt failed because additional action is required before it can be completed.",
        )

    @classmethod
    def payment_failure(cls, payment: "Payment") -> "PaymentFailure":
        return PaymentFailure(
            payment,
            "The payment attempt failed because of an invalid payment method.",
        )


class PaymentActionRequired(IncompletePayment):
    pass


class PaymentFailure(IncompletePayment):
    pass


class SubscriptionUpdateFailure(CashierException):
    @classmethod
    def incomplete_subscription(cls, subscription: Any) -> "SubscriptionUpdateFailure":
        return cls(f'The subscription "{subscription.stripe_id}" cannot be updated because its payment is incomplete.')

    @classmethod
    def duplicate_price(cls, subscription: Any, price: str) -> "SubscriptionUpdateFailure":
        return cls(f'The price "{price}" is already attached to subscription "{subscription.stripe_id}".')

    @classmethod
    def cannot_delete_last_price(cls, subscription: Any) -> "SubscriptionUpdateFailure":
        return cls(
            f'The price on subscription "{subscription.stripe_id}" cannot be removed because it is the last price.'
        )


class InvalidPaymentMethod(CashierException):
    @classmethod
    def invalid_owner(cls, payment_method: Any, owner: Any) -> "InvalidPaymentMethod":
        pm_id = getattr(payment_method, "id", payment_method)
        return cls(
            f'The payment method "{pm_id}"\'s customer does not match the expected customer "{owner.stripe_id}".'
        )


class InvalidCoupon(CashierException):
    @classmethod
    def not_found(cls, coupon_id: str) -> "InvalidCoupon":
        return cls(f'The coupon "{coupon_id}" could not be found or is invalid.')

    @classmethod
    def invalid_code(cls, code: str) -> "InvalidCoupon":
        return cls(f'The promotion code "{code}" is invalid.')

    @classmethod
    def inactive(cls, code: str) -> "InvalidCoupon":
        return cls(f'The promotion code "{code}" is no longer active.')


class InvalidInvoice(CashierException):
    @classmethod
    def invalid_owner(cls, invoice: Any, owner: Any) -> "InvalidInvoice":
        invoice_id = getattr(invoice, "id", invoice)
        return cls(f'The invoice "{invoice_id}" does not belong to customer "{owner.stripe_id}".')

    @classmethod
    def not_found(cls, invoice_id: str) -> "InvalidInvoice":
        return cls(f'The invoice "{invoice_id}" could not be found.')

    @classmethod
    def missing_pdf(cls, invoice: Any) -> "InvalidInvoice":
        invoice_id = getattr(invoice, "id", invoice)
        return cls(f'The invoice "{invoice_id}" does not have a downloadable PDF URL.')


__all__ = [
    "CashierException",
    "CustomerAlreadyCreated",
    "IncompletePayment",
    "InvalidCoupon",
    "InvalidCustomer",
    "InvalidInvoice",
    "InvalidPaymentMethod",
    "PaymentActionRequired",
    "PaymentFailure",
    "SubscriptionUpdateFailure",
]
