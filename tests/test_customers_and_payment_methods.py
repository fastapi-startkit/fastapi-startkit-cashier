from fastapi_startkit_cashier import (
    Cashier,
    CustomerAlreadyCreated,
    InvalidCustomer,
    InvalidPaymentMethod,
    PaymentMethod,
)
from tests.base import CashierTestCase


class TestCustomersAndPaymentMethods(CashierTestCase):
    async def test_customer_lifecycle(self) -> None:
        user = await self.create_user(name="Grace Hopper", email="grace@example.com")
        self.assertFalse(user.has_stripe_id())
        with self.assertRaises(InvalidCustomer):
            user.assert_customer_exists()
        customer = await user.create_as_stripe_customer()
        self.assertTrue(user.has_stripe_id())
        self.assertEqual(user.stripe_id, customer.id)
        with self.assertRaises(CustomerAlreadyCreated):
            await user.create_as_stripe_customer()
        fetched = await user.create_or_get_stripe_customer()
        self.assertEqual(fetched.id, customer.id)
        found = await Cashier.find_billable(customer.id)
        self.assertIsNotNone(found)
        self.assertEqual(found.id, user.id)
        self.assertIsNone(await Cashier.find_billable(None))
        user.set_attribute("name", "Admiral Grace")
        await user.save()
        updated = await user.sync_stripe_customer_details()
        self.assertEqual(updated.name, "Admiral Grace")
        deleted = await user.delete_stripe_customer()
        self.assertTrue(deleted.deleted)
        self.assertFalse(user.has_stripe_id())

    async def test_payment_methods_management(self) -> None:
        user = await self.create_user()
        self.assertFalse(await user.has_payment_method())
        self.assertFalse(await user.has_default_payment_method())
        self.assertIsNone(await user.default_payment_method())
        self.assertIsNone(await user.find_payment_method("pm_missing"))
        await user.create_as_stripe_customer()
        setup_intent = await user.create_setup_intent()
        self.assertEqual(setup_intent.customer, user.stripe_id)
        self.fake_stripe.seed_payment_method("pm_card_visa", brand="visa", last4="4242")
        pm = await user.update_default_payment_method("pm_card_visa")
        self.assertIsInstance(pm, PaymentMethod)
        self.assertEqual(pm.id, "pm_card_visa")
        self.assertEqual(pm.type, "card")
        self.assertEqual(pm.card.last4, "4242")
        self.assertIs(pm.owner(), user)
        self.assertEqual(user.pm_type, "visa")
        self.assertEqual(user.pm_last_four, "4242")
        self.assertTrue(await user.has_default_payment_method())
        self.assertTrue(await user.has_payment_method("card"))
        default_pm = await user.default_payment_method()
        self.assertIsNotNone(default_pm)
        assert default_pm is not None
        self.assertEqual(default_pm.id, "pm_card_visa")
        found_pm = await user.find_payment_method("pm_card_visa")
        self.assertIsNotNone(found_pm)
        self.fake_stripe.seed_payment_method("pm_sepa", pm_type="sepa_debit", last4="3000")
        await user.update_default_payment_method("pm_sepa")
        self.assertEqual(user.pm_type, "sepa_debit")
        self.assertEqual(user.pm_last_four, "3000")
        await user.delete_payment_methods()
        self.assertFalse(await user.has_payment_method())
        self.assertIsNone(user.pm_type)
        self.assertIsNone(user.pm_last_four)

    async def test_payment_method_owner_validation(self) -> None:
        user = await self.create_user()
        await user.create_as_stripe_customer()
        unattached = self.fake_stripe.seed_payment_method("pm_unattached", customer=None)
        with self.assertRaises(InvalidPaymentMethod):
            PaymentMethod(user, unattached)
        wrong_owner = self.fake_stripe.seed_payment_method("pm_other", customer="cus_someone_else")
        with self.assertRaises(InvalidPaymentMethod):
            PaymentMethod(user, wrong_owner)
