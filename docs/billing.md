# FastAPI Startkit Cashier (Stripe)

- [Introduction](#introduction)
- [Installation](#installation)
- [Configuration](#configuration)
- [Customers](#customers)
- [Payment Methods](#payment-methods)
- [Subscriptions](#subscriptions)
- [Coupons & Promotion Codes](#coupons--promotion-codes)
- [Taxes & Customer Balance](#taxes--customer-balance)
- [Metered Billing & Multi-Price Subscriptions](#metered-billing--multi-price-subscriptions)
- [Single Charges](#single-charges)
- [Stripe Checkout](#stripe-checkout)
- [Invoices](#invoices)
- [Billing Portal](#billing-portal)
- [Handling Stripe Webhooks](#handling-stripe-webhooks)
- [Testing](#testing)

---

## Introduction

FastAPI Startkit Cashier provides an expressive, fluent interface to Stripe's subscription billing services for `fastapi-startkit` applications. It manages customers, payment methods, subscriptions, trials, quantity changes, plan swaps, coupons and promotion codes, Stripe Tax, customer balance transactions, metered billing, single charges, Stripe Checkout, invoices, billing portal redirects, and webhooks.

---

## Installation

Install the package with `uv` or `pip`:

```bash
uv add fastapi-startkit-cashier
```

Register `CashierProvider` in your `Application` bootstrap:

```python
from fastapi_startkit.application import Application
from fastapi_startkit.events import EventServiceProvider
from fastapi_startkit.fastapi.providers.fastapi_provider import FastAPIProvider
from fastapi_startkit.masoniteorm.providers.DatabaseProvider import DatabaseProvider
from fastapi_startkit_cashier import CashierConfig, CashierProvider

app = Application(
    base_path=BASE_PATH,
    providers=[
        FastAPIProvider,
        (DatabaseProvider, db_config),
        EventServiceProvider,
        (CashierProvider, CashierConfig(customer_model="app.models.user.User")),
    ],
)
```

### Publishing Config & Migrations

Run the install command to publish the Cashier configuration and database migrations into your application:

```bash
uv run python artisan cashier:install
uv run python artisan db:migrate
```

The migrations add `stripe_id`, `pm_type`, `pm_last_four`, and `trial_ends_at` to your customers table, and create the `subscriptions` and `subscription_items` tables.

---

## Configuration

### Billable Model

Add the `Billable` mixin to your customer model (typically `User`):

```python
from fastapi_startkit.masoniteorm.models import Model
from fastapi_startkit_cashier import Billable


class User(Billable, Model):
    __table__ = "users"
    __fillable__ = [
        "name",
        "email",
        "stripe_id",
        "pm_type",
        "pm_last_four",
        "trial_ends_at",
    ]
```

### Environment Variables

Configure your Stripe keys and Cashier defaults in `.env`:

```env
STRIPE_KEY=pk_test_...
STRIPE_SECRET=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...
STRIPE_WEBHOOK_TOLERANCE=300
CASHIER_PATH=/stripe
CASHIER_CURRENCY=usd
CASHIER_CURRENCY_LOCALE=en
CASHIER_FOREIGN_KEY=user_id
CASHIER_CALCULATE_TAXES=false
```

### `CashierSettings` Dependency Injection

`CashierProvider` validates your configuration against the `CashierSettings` protocol and binds it under `"cashier.config"`. You can inject `CashierSettings` into route handlers via FastAPI `Depends`:

```python
from fastapi import Depends
from fastapi_startkit_cashier import CashierSettings


def cashier_settings() -> CashierSettings:
    return app.make("cashier.config")


async def billing_config(settings: CashierSettings = Depends(cashier_settings)):
    return {"currency": settings.currency, "calculate_taxes": settings.calculate_taxes}
```

### Custom Models & Currency Formatting

```python
from fastapi_startkit_cashier import Cashier

Cashier.use_customer_model(User)
Cashier.use_subscription_model(CustomSubscription)
Cashier.use_subscription_item_model(CustomSubscriptionItem)

formatted = Cashier.format_amount(2000, "usd")  # "$20.00"
```

---

## Customers

### Retrieving & Creating Customers

```python
stripe_customer = await user.create_as_stripe_customer()
stripe_customer = await user.create_or_get_stripe_customer()
stripe_customer = await user.as_stripe_customer()

await user.update_stripe_customer({"description": "Enterprise account"})
await user.sync_stripe_customer_details()
await user.delete_stripe_customer()
```

You can find a local billable model by its Stripe customer ID:

```python
user = await Cashier.find_billable("cus_123")
```

Customize synced customer attributes by overriding `stripe_name()`, `stripe_email()`, `stripe_phone()`, `stripe_address()`, or `stripe_preferred_locales()` on your `Billable` model.

---

## Payment Methods

### Setup Intents

Create a `SetupIntent` to securely collect payment method details on the frontend with Stripe Elements:

```python
intent = await user.create_setup_intent()
client_secret = intent["client_secret"]
```

### Managing Payment Methods

```python
pm = await user.add_payment_method("pm_card_visa")
await user.update_default_payment_method("pm_card_visa")
await user.update_default_payment_method_from_stripe()

default_pm = await user.default_payment_method()
all_pms = await user.payment_methods()
found = await user.find_payment_method("pm_card_visa")

if await user.has_default_payment_method():
    await user.delete_payment_method("pm_card_visa")

await user.delete_payment_methods()
```

---

## Subscriptions

### Creating Subscriptions

```python
subscription = await user.new_subscription("default", "price_monthly").create(payment_method_id)
```

Create a subscription with metadata, billing cycle anchor, or custom options:

```python
subscription = await (
    user.new_subscription("default", "price_monthly")
    .quantity(5)
    .trial_days(14)
    .with_metadata({"plan_tier": "pro"})
    .create(payment_method_id)
)
```

Other creation helpers:

- `.add()` — create a subscription without supplying a payment method.
- `.create_and_send_invoice()` — create a subscription using `collection_method="send_invoice"`.
- `.trial_until(dt)` / `.skip_trial()` — control trial period.
- `.anchor_billing_cycle_on(dt)` — set `billing_cycle_anchor`.
- `.no_prorate()` / `.proration_behavior("always_invoice")` — control proration.

### Checking Subscription Status

```python
if await user.subscribed("default"):
    ...

if await user.subscribed_to_price("price_monthly", "default"):
    ...

if await user.subscribed_to_product("prod_pro", "default"):
    ...

if await user.on_trial("default"):
    ...

sub = await user.subscription("default")
sub.valid()
sub.active()
sub.on_trial()
sub.has_expired_trial()
sub.canceled()
sub.on_grace_period()
sub.ended()
sub.recurring()
sub.incomplete()
sub.past_due()
```

### Changing Plans & Quantities

```python
await sub.swap("price_yearly")
await sub.swap_and_invoice("price_yearly")

await sub.update_quantity(10)
await sub.increment_quantity(2)
await sub.decrement_quantity(1)
```

### Canceling, Resuming & Trials

```python
await sub.cancel()
await sub.cancel_at(future_datetime)
await sub.cancel_now()
await sub.cancel_now_and_invoice()

if sub.on_grace_period():
    await sub.resume()

await sub.extend_trial(new_trial_end)
await sub.end_trial()
await sub.sync_stripe_status()
```

---

## Coupons & Promotion Codes

### Applying During Subscription Creation or Checkout

```python
sub = await user.new_subscription("default", "price_monthly").with_coupon("SAVE20").create(payment_method_id)

sub = await user.new_subscription("default", "price_monthly").with_promotion_code("promo_123").create(payment_method_id)

checkout = await (
    user.new_subscription("default", "price_monthly")
    .allow_promotion_codes()
    .checkout(session_options={"success_url": "...", "cancel_url": "..."})
)
```

### Applying to Existing Subscriptions & Customers

```python
await sub.apply_coupon("SAVE20")
await sub.apply_promotion_code("promo_123")

discount = await sub.discount()
all_discounts = await sub.discounts()
if discount is not None:
    coupon = discount.coupon()
    percent = coupon.percent_off()
    amount = coupon.amount_off()

promo = await user.find_promotion_code("SPRING25")
active_promo = await user.find_active_promotion_code("SPRING25")
await user.apply_coupon("SAVE20")
await user.apply_promotion_code("promo_123")
customer_discount = await user.discount()
```

Invalid coupons or promotion codes raise `InvalidCoupon`, which `CashierProvider` renders as an HTTP `400` JSON response.

---

## Taxes & Customer Balance

### Automatic Tax (Stripe Tax)

Enable Stripe Tax globally via `Cashier.calculate_taxes()` or `CashierConfig(calculate_taxes=True)`:

```python
from fastapi_startkit_cashier import Cashier

Cashier.calculate_taxes()
```

When enabled, `automatic_tax={"enabled": True}` is automatically passed to `SubscriptionBuilder`, `Checkout`, and `Invoice` creation.

### Manual Tax Rates & Tax Status

Override `tax_rates()` or `price_tax_rates()` on your `Billable` model:

```python
class User(Billable, Model):
    def tax_rates(self) -> list[str]:
        return ["txr_eu_vat"]

    def price_tax_rates(self) -> dict[str, list[str]]:
        return {"price_pro": ["txr_digital_services"]}
```

Inspect tax exemption status:

```python
await user.is_tax_exempt()
await user.is_not_tax_exempt()
await user.reverse_charge_applies()
```

### Tax IDs & Checkout Collection

```python
tax_id = await user.create_tax_id("eu_vat", "DE123456789")
all_tax_ids = await user.tax_ids()
found = await user.find_tax_id(tax_id["id"])
await user.delete_tax_id(tax_id["id"])

checkout = await (
    user.new_subscription("default", "price_monthly")
    .collect_tax_ids()
    .checkout(session_options={"success_url": "...", "cancel_url": "..."})
)
```

### Customer Balance

```python
current = await user.balance()  # "$0.00"
raw = await user.raw_balance()  # 0

tx = await user.credit_balance(500, description="Promotional credit")
tx = await user.debit_balance(200, description="Manual adjustment")
tx = await user.apply_balance(-300, description="Custom adjustment")

transactions = await user.balance_transactions(limit=10)
for tx in transactions:
    print(tx.id, tx.amount(), tx.ending_balance())
```

---

## Metered Billing & Multi-Price Subscriptions

### Stripe Billing Meters

Report meter events and query summaries directly from a `Billable` model:

```python
await user.report_meter_event(
    "api_requests",
    payload={"value": "15"},
    identifier="req_batch_001",
)

summaries = await user.meter_event_summaries(
    "mtr_123",
    start_time=start_dt,
    end_time=end_dt,
)
```

### Metered & Multi-Price Subscriptions

```python
sub = await (
    user.new_subscription("default", ["price_base", "price_seats"])
    .metered_price("price_api_calls")
    .create(payment_method_id)
)

await sub.add_price("price_addon", quantity=2)
await sub.add_price_and_invoice("price_priority_support")
await sub.add_metered_price("price_storage_gb")
await sub.remove_price("price_addon")

item = await sub.find_item_or_fail("price_api_calls")
await item.report_usage(quantity=50)

await sub.swap(["price_enterprise", "price_support"])
```

Local `SubscriptionItem` rows stay synchronized automatically on `add_price`, `remove_price`, and multi-price `swap`.

---

## Single Charges

```python
payment = await user.charge(1500, payment_method_id)
payment = await user.pay(1500)
payment = await user.pay_with(1500, ["card", "bancontact"])

await user.tab("Setup Fee", 2500)
invoice = await user.invoice_for("One-time Audit", 5000)
invoice = await user.invoice_price("price_ebook", quantity=2)

refund = await user.refund(payment.id, {"amount": 500})
```

If a payment requires additional customer authentication (SCA / 3D Secure) or fails, Cashier raises `PaymentActionRequired` or `PaymentFailure` (subclasses of `IncompletePayment`), which `CashierProvider` renders as HTTP `402` with `payment_intent_id` and `client_secret`.

---

## Stripe Checkout

```python
checkout = await user.checkout(
    "price_tshirt",
    session_options={
        "success_url": "https://example.com/success",
        "cancel_url": "https://example.com/cancel",
    },
)
return checkout.redirect()

checkout = await user.checkout_charge(
    1999,
    "T-Shirt",
    quantity=2,
    session_options={
        "success_url": "https://example.com/success",
        "cancel_url": "https://example.com/cancel",
    },
)

guest_checkout = await (
    Checkout.guest()
    .collect_tax_ids()
    .checkout(
        "price_tshirt",
        session_options={
            "success_url": "https://example.com/success",
            "cancel_url": "https://example.com/cancel",
        },
    )
)
```

---

## Invoices

```python
invoices = await user.invoices()
all_invoices = await user.invoices_including_pending()
upcoming = await user.upcoming_invoice()
invoice = await user.find_invoice_or_fail("in_123")

for line in invoice.lines():
    print(line.description, line.amount())

for tax in invoice.taxes():
    print(tax.display_name, tax.amount())

return await user.download_invoice("in_123")
```

To customize PDF rendering, implement `InvoiceRenderer` and register it with `Cashier.use_invoice_renderer(...)`.

---

## Billing Portal

```python
url = await user.billing_portal_url(return_url="https://example.com/account")
return await user.redirect_to_billing_portal(return_url="https://example.com/account")
```

---

## Handling Stripe Webhooks

`CashierProvider` automatically mounts `POST {CASHIER_PATH}/webhook` (default `/stripe/webhook`) with HMAC-SHA256 signature verification using `STRIPE_WEBHOOK_SECRET`.

Register your webhook endpoint in Stripe using the CLI command:

```bash
uv run python artisan cashier:webhook --url https://example.com/stripe/webhook
```

Cashier dispatches `WebhookReceived` and `WebhookHandled` events on the `fastapi-startkit` event bus so your application can react to any Stripe event without subclassing `WebhookController`.

---

## Testing

Use `FakeStripeClient` and `sign_webhook_payload` from `fastapi_startkit_cashier.testing` to test billing flows without network calls:

```python
from fastapi_startkit_cashier import Cashier
from fastapi_startkit_cashier.testing import FakeStripeClient, sign_webhook_payload

fake_stripe = FakeStripeClient()
Cashier.set_stripe_client(fake_stripe)
```

A runnable minimal example application is included in [`examples/demo/`](../examples/demo/).
