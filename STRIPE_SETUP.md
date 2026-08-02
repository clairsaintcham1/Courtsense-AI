# Stripe Setup Guide

CourtSense AI billing runs on Stripe (Checkout + Subscriptions + Customer Portal).
This guide walks through the one-time Stripe configuration. After it's done,
subscribers can upgrade to Pro ($19/mo) or Team ($49/mo) from the in-app
billing page.

---

## 1. Create an account & get API keys

1. Sign up at https://dashboard.stripe.com (or use a test account — see **Testing** below).
2. Go to **Developers → API keys**.
3. Copy the **Secret key** (`sk_live_...` or `sk_test_...`).

> Never commit the secret key. It is provided to the backend via the
> `STRIPE_SECRET_KEY` environment variable only.

---

## 2. Create the products & prices

Create two recurring prices in **Product catalog → Add product**:

### Pro — $19/month
- **Name:** `CourtSense Pro`
- **Pricing:** Recurring, **$19.00 / month**
- **Metadata → Tier:** `pro`   ← *required — the webhook uses this to set the DB tier*

### Team — $49/month
- **Name:** `CourtSense Team`
- **Pricing:** Recurring, **$49.00 / month**
- **Metadata → Tier:** `team`  ← *required*

> The metadata key/value is what ties a Stripe price to our `pro`/`team` tiers:
> the checkout endpoint looks up the price whose **product** metadata `tier`
> matches the requested plan. You can add more prices (annual, student, etc.)
> later with different metadata names — just update
> `backend/app/services/billing_service.py` accordingly.

---

## 3. Set up the webhook endpoint

1. Go to **Developers → Webhooks → Add endpoint**.
2. **Endpoint URL:** `https://<your-backend-host>/api/v1/webhooks/stripe`
   (locally with Stripe CLI: `stripe listen --forward-to localhost:8000/api/v1/webhooks/stripe`)
3. **Events to send** (select at minimum):
   - `checkout.session.completed`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
4. After saving, copy the **Signing secret** (`whsec_...`).

---

## 4. Environment variables

Add these to the backend's environment (`.env`, docker-compose, or the host):

| Variable                | Example                          | Purpose                                        |
| ----------------------- | -------------------------------- | ---------------------------------------------- |
| `STRIPE_SECRET_KEY`     | `sk_test_51...`                  | Server-side Stripe API calls                   |
| `STRIPE_WEBHOOK_SECRET` | `whsec_abc...`                   | Verifies webhook signatures                    |
| `FRONTEND_URL`          | `https://56da3f6c...ctonew.app`  | Success/cancel & portal return URLs            |

**Important:** access enforcement (free tier = 3 analyses/month, chat and
training gated to Pro+) only activates when `STRIPE_SECRET_KEY` is set.
Without it the app runs in demo mode with everything open.

---

## 5. How it works

- **Subscribe** → frontend calls `POST /api/v1/billing/checkout` → Stripe
  Checkout session is created → user is redirected to Stripe's hosted page.
- **After payment** → Stripe fires `checkout.session.completed` → the webhook
  matches the session to the user via `metadata.user_id` (set when the session
  is created) and sets their DB subscription to `active`.
- **Changes/cancellation** → `customer.subscription.updated` syncs status,
  billing period, and tier; `customer.subscription.deleted` downgrades the user
  to Free.
- **Manage billing** → `POST /api/v1/billing/portal-session` opens Stripe's
  Customer Portal (change payment method, cancel, upgrade/downgrade).

### Webhook event → DB mapping

| Event                          | DB change                                                          |
| ------------------------------ | ------------------------------------------------------------------ |
| `checkout.session.completed`   | tier=metadata.tier, status=active, stripe ids, current_period_end  |
| `customer.subscription.updated`| status (active/past_due/canceled), current_period_end, tier        |
| `customer.subscription.deleted`| status=canceled, tier=free, current_period_end=null                |

---

## 6. Testing

1. Use **test mode** keys (`sk_test_...` / `whsec_...`) — no real charges.
2. Use Stripe's test card `4242 4242 4242 4242` for successful payments
   (or `4000 0000 0000 0002` to simulate a declined card).
3. For local webhook testing:
   ```bash
   stripe login
   stripe listen --forward-to localhost:8000/api/v1/webhooks/stripe
   ```
   The CLI prints a `whsec_...` secret — put it in `STRIPE_WEBHOOK_SECRET`.
4. Trigger events manually from the Stripe dashboard (Webhooks → your endpoint →
   "Send test event") to verify the DB updates.

---

## 7. Going live checklist

- [ ] Real products/prices created with correct `tier` metadata
- [ ] Production webhook endpoint registered with the 3 events
- [ ] `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `FRONTEND_URL` set
- [ ] Billing enforcement active (verify a free account is limited to 3 analyses)
- [ ] Test a real checkout end-to-end
