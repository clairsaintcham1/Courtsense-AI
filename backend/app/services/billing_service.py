"""
Billing service — Stripe subscription logic for CourtSense AI.

Tiers:
  - free: 3 video analyses / month, no training plans, no AI coach chat
  - pro  ($19/mo per athlete): unlimited analyses, training plans, chat, progress
  - team ($49/mo per coach, up to 15 athletes): everything in pro + coach dashboard

Feature keys used with ``check_feature_access``:
  - "video_analysis"   (free: limited to 3/month)
  - "training_plans"   (pro+)
  - "ai_coach_chat"    (pro+)
  - "progress_tracking"(pro+)
  - "coach_dashboard"  (team only)

Enforcement note: access checks are only enforced once a real Stripe secret key is
configured (``STRIPE_SECRET_KEY`` set). Until then the platform runs in "demo mode"
where every feature is open — this keeps development and owner testing frictionless.
Set ``STRIPE_SECRET_KEY`` when the platform is ready to charge real users.
"""
import uuid
from datetime import datetime

import stripe
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Analysis, Athlete, Subscription, User
from app.models.subscription import SubscriptionStatus, SubscriptionTier

# ---------------------------------------------------------------------------
# Tier configuration
# ---------------------------------------------------------------------------

# Features granted by each tier (keys defined in the module docstring).
TIER_FEATURES: dict[str, set[str]] = {
    "free": {"video_analysis"},
    "pro": {
        "video_analysis",
        "training_plans",
        "ai_coach_chat",
        "progress_tracking",
    },
    "team": {
        "video_analysis",
        "training_plans",
        "ai_coach_chat",
        "progress_tracking",
        "coach_dashboard",
    },
}

# Monthly video analysis allowance per tier (None = unlimited).
ANALYSES_LIMIT: dict[str, int | None] = {
    "free": 3,
    "pro": None,
    "team": None,
}

# Map tier -> Stripe Price ID lookup key. Prices are created in the Stripe
# dashboard (see STRIPE_SETUP.md); the webhook reads product metadata "tier".
TIER_TO_PRICE_METADATA = "tier"


def billing_enforced() -> bool:
    """True when a real Stripe secret key is configured (production billing)."""
    return bool(settings.STRIPE_SECRET_KEY)


def _effective_tier(sub: Subscription | None) -> str:
    """Tier that actually applies, accounting for subscription status.

    A paid tier only grants features while the subscription is active.
    Free is always "active" (there is nothing to lapse).
    """
    if sub is None:
        return SubscriptionTier.free.value
    if sub.tier == SubscriptionTier.free:
        return SubscriptionTier.free.value
    if sub.status == SubscriptionStatus.active:
        return sub.tier.value
    return SubscriptionTier.free.value


# ---------------------------------------------------------------------------
# Subscription CRUD
# ---------------------------------------------------------------------------

async def get_or_create_subscription(
    db: AsyncSession, user_id: uuid.UUID
) -> Subscription:
    """Return the user's subscription row, creating a default free one if needed."""
    result = await db.execute(
        select(Subscription).where(Subscription.user_id == user_id)
    )
    sub = result.scalar_one_or_none()
    if sub is not None:
        return sub
    sub = Subscription(
        user_id=user_id,
        tier=SubscriptionTier.free,
        status=SubscriptionStatus.incomplete,
    )
    db.add(sub)
    await db.flush()
    return sub


async def get_subscription(
    db: AsyncSession, user_id: uuid.UUID
) -> dict:
    """Return subscription info for the current user.

    Shape: {tier, status, current_period_end, analyses_used, analyses_limit}
    """
    sub = await get_or_create_subscription(db, user_id)
    usage = await get_remaining_analyses(db, user_id)
    return {
        "tier": _effective_tier(sub),
        "status": sub.status.value,
        "stripe_customer_id": sub.stripe_customer_id,
        "stripe_subscription_id": sub.stripe_subscription_id,
        "current_period_end": sub.current_period_end,
        "analyses_used": usage["used"],
        "analyses_limit": usage["limit"],
        "analyses_remaining": usage["remaining"],
    }


# ---------------------------------------------------------------------------
# Feature access
# ---------------------------------------------------------------------------

async def check_feature_access(
    db: AsyncSession, user_id: uuid.UUID, feature: str
) -> bool:
    """Return True if the user's effective tier grants ``feature``.

    When billing is not enforced (dev mode), every feature is granted.
    """
    if not billing_enforced():
        return True
    sub = await get_or_create_subscription(db, user_id)
    tier = _effective_tier(sub)
    return feature in TIER_FEATURES.get(tier, set())


# ---------------------------------------------------------------------------
# Analysis quota
# ---------------------------------------------------------------------------

async def get_remaining_analyses(db: AsyncSession, user_id: uuid.UUID) -> dict:
    """Count analyses used this calendar month vs the tier allowance.

    Only athlete users upload videos, so the count is scoped to the user's
    athlete profile (if any). Parents/coaches get no quota (unlimited, 0 used).
    Returns: {used, limit, remaining} where limit/remaining are None = unlimited.
    """
    sub = await get_or_create_subscription(db, user_id)
    tier = _effective_tier(sub)
    limit = ANALYSES_LIMIT.get(tier)

    # Find the user's athlete profile
    result = await db.execute(
        select(Athlete.id).where(Athlete.user_id == user_id)
    )
    athlete_id = result.scalar_one_or_none()
    if athlete_id is None:
        return {"used": 0, "limit": limit, "remaining": None}

    # Analyses created since the start of the current calendar month
    now = datetime.now(datetime.timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    count_q = (
        select(func.count(Analysis.id))
        .where(
            Analysis.athlete_id == athlete_id,
            Analysis.created_at >= month_start,
        )
    )
    used = (await db.execute(count_q)).scalar() or 0

    remaining = None if limit is None else max(limit - used, 0)
    return {"used": used, "limit": limit, "remaining": remaining}


async def ensure_analysis_available(db: AsyncSession, user_id: uuid.UUID) -> dict:
    """Check whether the user may run another analysis this month.

    Returns the usage dict on success. Raises a ``QuotaExceeded`` error
    (defined below) when the free-tier monthly allowance is used up and
    billing is enforced.
    """
    usage = await get_remaining_analyses(db, user_id)
    if billing_enforced() and usage["remaining"] == 0:
        raise QuotaExceeded(
            "You've used all your free analyses this month. Upgrade to Pro for unlimited analysis."
        )
    return usage


class QuotaExceeded(Exception):
    """Raised when a user hits a paid-feature quota."""


# ---------------------------------------------------------------------------
# Stripe helpers
# ---------------------------------------------------------------------------

def _stripe() -> stripe.StripeObject:
    stripe.api_key = settings.STRIPE_SECRET_KEY
    return stripe


async def create_checkout_session(
    db: AsyncSession, user: User, tier: str
) -> str:
    """Create a Stripe Checkout Session (subscription mode) for the user.

    Returns the hosted checkout URL. The webhook matches the session back to
    the user via ``metadata.user_id``.
    """
    if tier not in ("pro", "team"):
        raise ValueError("Tier must be 'pro' or 'team'")

    price_lookup = await _find_price_for_tier(tier)
    if price_lookup is None:
        raise RuntimeError(
            f"No Stripe price found for tier '{tier}'. "
            "Create the price and set its product metadata tier='{tier}' — see STRIPE_SETUP.md."
        )

    sub = await get_or_create_subscription(db, user.id)
    if sub.stripe_customer_id:
        customer = sub.stripe_customer_id
    else:
        customer = _stripe().Customer.create(
            email=user.email,
            name=user.full_name,
            metadata={"user_id": str(user.id)},
        )
        sub.stripe_customer_id = customer.id
        await db.flush()

    frontend_url = (settings.FRONTEND_URL or "http://localhost:3000").rstrip("/")
    session = _stripe().checkout.Session.create(
        mode="subscription",
        customer=customer,
        line_items=[{"price": price_lookup, "quantity": 1}],
        metadata={"user_id": str(user.id), "tier": tier},
        subscription_data={"metadata": {"user_id": str(user.id), "tier": tier}},
        success_url=f"{frontend_url}/dashboard/billing?checkout=success",
        cancel_url=f"{frontend_url}/dashboard/billing?checkout=cancelled",
        allow_promotion_codes=True,
    )
    return session.url


async def _find_price_for_tier(tier: str) -> str | None:
    """Find the active recurring price whose product metadata tier matches."""
    try:
        prices = _stripe().Price.list(active=True, limit=100, type="recurring")
    except Exception:
        return None
    for price in prices.data:
        try:
            product = _stripe().Product.retrieve(price.product)
        except Exception:
            continue
        if product.metadata.get("tier") == tier:
            return price.id
    return None


async def create_portal_session(db: AsyncSession, user: User) -> str:
    """Create a Stripe Customer Portal session for the user (manage billing)."""
    sub = await get_or_create_subscription(db, user.id)
    if not sub.stripe_customer_id:
        raise RuntimeError("No Stripe customer exists yet for this user.")
    frontend_url = (settings.FRONTEND_URL or "http://localhost:3000").rstrip("/")
    session = _stripe().billing_portal.Session.create(
        customer=sub.stripe_customer_id,
        return_url=f"{frontend_url}/dashboard/billing",
    )
    return session.url


# ---------------------------------------------------------------------------
# Webhook processing
# ---------------------------------------------------------------------------

async def handle_stripe_webhook(db: AsyncSession, event: dict) -> None:
    """Process a verified Stripe event, keeping subscriptions in sync.

    Supported events:
      - checkout.session.completed     → activate subscription for the user
      - customer.subscription.updated  → status / period / tier changes
      - customer.subscription.deleted  → downgrade to free
    Unknown events are ignored (Stripe sends many unrelated ones).
    """
    event_type = event.get("type", "")
    data = event.get("data", {}).get("object", {})

    if event_type == "checkout.session.completed":
        await _on_checkout_completed(db, data)
    elif event_type == "customer.subscription.updated":
        await _on_subscription_updated(db, data)
    elif event_type == "customer.subscription.deleted":
        await _on_subscription_deleted(db, data)
    # else: ignore (payment_intent.*, invoice.*, etc. — not needed for MVP)


async def _on_checkout_completed(db: AsyncSession, session: dict) -> None:
    """checkout.session.completed — create/activate the user's subscription."""
    user_id = session.get("metadata", {}).get("user_id")
    if not user_id:
        return  # not one of our sessions; nothing to do
    try:
        user_id = uuid.UUID(user_id)
    except ValueError:
        return

    sub = await get_or_create_subscription(db, user_id)
    sub.stripe_customer_id = session.get("customer")
    sub.stripe_subscription_id = session.get("subscription")
    tier = session.get("metadata", {}).get("tier", "pro")
    if tier not in ("pro", "team"):
        tier = "pro"
    sub.tier = SubscriptionTier(tier)
    sub.status = SubscriptionStatus.active

    # Pull the current period end from the Stripe subscription if available
    sub_id = session.get("subscription")
    if sub_id and settings.STRIPE_SECRET_KEY:
        try:
            stripe_sub = _stripe().Subscription.retrieve(sub_id)
            sub.current_period_end = datetime.fromtimestamp(
                stripe_sub.current_period_end, tz=datetime.timezone.utc
            )
        except Exception:
            sub.current_period_end = None
    await db.flush()


async def _on_subscription_updated(db: AsyncSession, sub_data: dict) -> None:
    """customer.subscription.updated — sync status, period end, and tier."""
    stripe_sub_id = sub_data.get("id")
    if not stripe_sub_id:
        return
    result = await db.execute(
        select(Subscription).where(
            Subscription.stripe_subscription_id == stripe_sub_id
        )
    )
    sub = result.scalar_one_or_none()
    if sub is None:
        return  # subscription not tracked (e.g., created outside our checkout)

    status = sub_data.get("status")
    sub.status = _map_stripe_status(status)
    period_end = sub_data.get("current_period_end")
    sub.current_period_end = (
        datetime.fromtimestamp(period_end, tz=datetime.timezone.utc) if period_end else None
    )
    # Tier can change if the customer switches plans mid-subscription.
    tier = sub_data.get("metadata", {}).get("tier")
    if tier in ("pro", "team"):
        sub.tier = SubscriptionTier(tier)
    elif sub_data.get("items", {}).get("data"):
        # Fallback: derive tier from the price's product metadata
        try:
            price = sub_data["items"]["data"][0].get("price", {})
            product_id = price.get("product")
            if product_id:
                product = _stripe().Product.retrieve(product_id)
                ptier = product.metadata.get("tier")
                if ptier in ("pro", "team"):
                    sub.tier = SubscriptionTier(ptier)
        except Exception:
            pass
    await db.flush()


async def _on_subscription_deleted(db: AsyncSession, sub_data: dict) -> None:
    """customer.subscription.deleted — downgrade to free."""
    stripe_sub_id = sub_data.get("id")
    if not stripe_sub_id:
        return
    result = await db.execute(
        select(Subscription).where(
            Subscription.stripe_subscription_id == stripe_sub_id
        )
    )
    sub = result.scalar_one_or_none()
    if sub is None:
        return
    sub.status = SubscriptionStatus.canceled
    sub.tier = SubscriptionTier.free
    sub.current_period_end = None
    await db.flush()


def _map_stripe_status(status: str | None) -> SubscriptionStatus:
    mapping = {
        "active": SubscriptionStatus.active,
        "canceled": SubscriptionStatus.canceled,
        "past_due": SubscriptionStatus.past_due,
        "incomplete": SubscriptionStatus.incomplete,
        "incomplete_expired": SubscriptionStatus.incomplete,
        "trialing": SubscriptionStatus.active,  # treat trial as active for MVP
        "unpaid": SubscriptionStatus.past_due,
        "paused": SubscriptionStatus.past_due,
    }
    return mapping.get(status or "", SubscriptionStatus.incomplete)
