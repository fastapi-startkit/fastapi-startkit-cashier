from fastapi_startkit_cashier import (
    IncompletePayment,
    InvalidCustomer,
    Payment,
    PaymentActionRequired,
    PaymentFailure,
    PaymentMethod,
)
from tests.base import CashierTestCase


class TestPerformsCharges(CashierTestCase):
    async def test_charge_creates_and_confirms_payment_intent(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        payment = await user.charge(2500, "pm_card_visa", options={"description": "One-time order"})
        self.assertIsInstance(payment, Payment)
        self.assertTrue(payment.is_succeeded())
        self.assertEqual(payment.raw_amount, 2500)
        self.assertEqual(payment.amount(), "$25.00")
        call = [c for c in self.fake_stripe.calls if c["method"] == "payment_intents.create"][-1]
        self.assertTrue(call["params"]["confirm"])
        self.assertEqual(call["params"]["payment_method"], "pm_card_visa")
        self.assertEqual(call["params"]["customer"], user.stripe_id)
        self.assertEqual(call["params"]["description"], "One-time order")

    async def test_charge_accepts_payment_method_wrapper(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        pm = PaymentMethod(user, self.fake_stripe.seed_payment_method("pm_wrapped", customer=user.stripe_id))
        payment = await user.charge(1200, pm)
        self.assertTrue(payment.is_succeeded())
        call = [c for c in self.fake_stripe.calls if c["method"] == "payment_intents.create"][-1]
        self.assertEqual(call["params"]["payment_method"], "pm_wrapped")

    async def test_charge_raises_payment_action_required_on_sca(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        self.fake_stripe.next_payment_intent_status = "requires_action"
        with self.assertRaises(PaymentActionRequired) as ctx:
            await user.charge(3000, "pm_3ds")
        self.assertIsInstance(ctx.exception, IncompletePayment)
        self.assertTrue(ctx.exception.payment.requires_action())
        self.assertIsNotNone(ctx.exception.payment.client_secret)

    async def test_charge_raises_payment_failure_when_payment_method_required(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        self.fake_stripe.next_payment_intent_status = "requires_payment_method"
        with self.assertRaises(PaymentFailure) as ctx:
            await user.charge(3000, "pm_declined")
        self.assertIsInstance(ctx.exception, IncompletePayment)
        self.assertTrue(ctx.exception.payment.requires_payment_method())

    async def test_pay_and_pay_with_and_find_payment(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        payment = await user.pay(1500, options={"metadata": {"order_id": "ord_1"}})
        self.assertEqual(payment.raw_amount, 1500)
        call = [c for c in self.fake_stripe.calls if c["method"] == "payment_intents.create"][-1]
        self.assertEqual(call["params"]["automatic_payment_methods"], {"enabled": True})
        self.assertEqual(call["params"]["metadata"], {"order_id": "ord_1"})

        card_payment = await user.pay_with(4200, ["card", "sepa_debit"])
        call2 = [c for c in self.fake_stripe.calls if c["method"] == "payment_intents.create"][-1]
        self.assertEqual(call2["params"]["payment_method_types"], ["card", "sepa_debit"])

        found = await user.find_payment(card_payment.id)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.id, card_payment.id)
        self.assertIsNone(await user.find_payment("pi_missing"))

    async def test_refund_accepts_id_or_payment_wrapper(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        payment = await user.charge(5000, "pm_refund_test")
        refund1 = await user.refund(payment)
        self.assertEqual(refund1["payment_intent"], payment.id)
        self.assertEqual(refund1["amount"], 5000)

        refund2 = await user.refund(payment.id, options={"amount": 1000, "reason": "requested_by_customer"})
        self.assertEqual(refund2["amount"], 1000)
        self.assertEqual(refund2["reason"], "requested_by_customer")

    async def test_tab_invoice_for_and_invoice_price(self) -> None:
        user = await self.create_user()
        with self.assertRaises(InvalidCustomer):
            await user.tab("Setup fee", 1000)

        await user.create_as_stripe_customer()
        item = await user.tab("Onboarding", 1500)
        self.assertEqual(item["description"], "Onboarding")
        self.assertEqual(item["amount"], 1500)

        inv = await user.invoice_for("Support hour", 2500)
        self.assertTrue(inv.paid())
        self.assertEqual(inv.raw_total(), 4000)
        self.assertEqual(inv.total(), "$40.00")
        self.assertEqual(len(inv.lines()), 2)

        price_inv = await user.invoice_price("price_addon", quantity=3)
        self.assertTrue(price_inv.paid())
        lines = price_inv.lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].price_id, "price_addon")
        self.assertEqual(lines[0].quantity, 3)
