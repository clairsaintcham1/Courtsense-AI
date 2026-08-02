"""
Billing endpoints — subscription status, checkout, customer portal, and the
Stripe webhook handler.

Routes (all under /api/v1):
  GET  /billing/subscription   — current user's subscription info
  POST /billing/checkout       — create a Stripe Checkout session (tier: pro|team)
  POST /billing/portal-session — create a Stripe Customer Portal session
  POST /webhooks/stripe        — Stripe webhook (signature verified)
"""
import uuid
from typing import Annotated

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.config import settings
from app.database import get_db
from app.models import User
from app.services import billing_service

router = APIRouter(prefix="/billing", tags=["billing"])
webhook_router = APIRouter(tags=["stripe"])


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------
class CheckoutRequest(BaseModel):
    tier: str = Field(description="Tier to subscribe to: 'pro' or 'team'")


class CheckoutResponse(BaseModel):
    checkout_url: str


class PortalSessionResponse(BaseModel):
    portal_url: str


class SubscriptionResponse(BaseModel):
    tier: str
    status: str
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    current_period_end: str | None = None
    analyses_used: int = 0
    analyses_limit: int | None = None
    analyses_remaining: int | None = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.get("/subscription", response_model=SubscriptionResponse)
async def get_subscription(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SubscriptionResponse:
    """Return the current user's subscription (tier, status, next billing date)."""
    info = await billing_service.get_subscription(db, current_user.id)
    return SubscriptionResponse(
        tier=info["tier"],
        status=info["status"],
        stripe_customer_id=info["stripe_customer_id"],
        stripe_subscription_id=info["stripe_subscription_id"],
        current_period_end=(
            info["current_period_end"].isoformat()
            if info["current_period_end"]
            else None
        ),
        analyses_used=info["analyses_used"],
        analyses_limit=info["analyses_limit"],
        analyses_remaining=info["analyses_remaining"],
    )


@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout(
    body: CheckoutRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CheckoutResponse:
    """Create a Stripe Checkout Session for the requested tier."""
    try:
        url = await billing_service.create_checkout_session(
            db, current_user, body.tier
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        )
    except RuntimeError as exc:
        # Stripe not configured or price missing — surface a clear message
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Stripe checkout could not be created. Please try again.",
        )
    return CheckoutResponse(checkout_url=url)


@router.post("/portal-session", response_model=PortalSessionResponse)
async def create_portal_session(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PortalSessionResponse:
    """Create a Stripe Customer Portal session for managing the subscription."""
    try:
        url = await billing_service.create_portal_session(db, current_user)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Billing portal could not be opened. Please try again.",
        )
    return PortalSessionResponse(portal_url=url)


# ---------------------------------------------------------------------------
# Webhook
# ---------------------------------------------------------------------------
@webhook_router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Verify the Stripe signature and process subscription events.

    Returns 200 quickly for verified events; 400 for bad signatures/payloads.
    """
    payload = await request.body()
    sig_header = request.headers.get("Stripe-Signature", "")
    if not settings.STRIPE_WEBHOOK_SECRET:
        # Webhook secret not configured — refuse silently (misconfiguration).
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook secret not configured",
        )
    try:
        stripe.api_key = settings.STRIPE_SECRET_KEY
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except (ValueError, stripe.error.SignatureVerificationError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid signature",
        )

    await billing_service.handle_stripe_webhook(db, event)
    await db.commit()
    return {"received": True}
