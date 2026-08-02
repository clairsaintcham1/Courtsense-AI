"use client";
/**
 * Shared client-side hook for subscription state.
 * Fetches GET /api/v1/billing/subscription and exposes helpers to check
 * feature access and kick off Stripe checkout / portal flows.
 */
import { useAuth } from "@clerk/nextjs";
import { useCallback, useEffect, useState } from "react";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export interface SubscriptionInfo {
  tier: "free" | "pro" | "team";
  status: string;
  stripe_customer_id: string | null;
  stripe_subscription_id: string | null;
  current_period_end: string | null;
  analyses_used: number;
  analyses_limit: number | null;
  analyses_remaining: number | null;
}

export const FREE_MONTHLY_ANALYSES = 3;

export function useSubscription() {
  const { getToken } = useAuth();
  const [subscription, setSubscription] = useState<SubscriptionInfo | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const token = await getToken();
      const res = await fetch(`${API_URL}/billing/subscription`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setSubscription(await res.json());
      }
    } catch {
      // Non-critical — pages degrade gracefully without subscription info
    } finally {
      setLoading(false);
    }
  }, [getToken]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const tier = subscription?.tier ?? "free";
  const isFree = tier === "free";
  const hasAccess = useCallback(
    (feature: string) => {
      // Dev-mode (no real Stripe key): everything is open. The backend
      // returns the effective tier; treat pro/team as full access.
      if (!subscription) return true;
      if (tier === "team") return true;
      if (tier === "pro") {
        return feature !== "coach_dashboard";
      }
      // free
      return feature === "video_analysis";
    },
    [subscription, tier]
  );

  /** Start Stripe checkout for a tier. Redirects to Stripe's hosted page. */
  const startCheckout = useCallback(
    async (tierToBuy: "pro" | "team") => {
      const token = await getToken();
      const res = await fetch(`${API_URL}/billing/checkout`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ tier: tierToBuy }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(
          err.detail ||
            (res.status === 503
              ? "Billing isn't configured yet — the team needs to add Stripe keys."
              : "Couldn't start checkout. Please try again.")
        );
      }
      const data = await res.json();
      if (data.checkout_url) {
        window.location.href = data.checkout_url;
      }
    },
    [getToken]
  );

  /** Open the Stripe Customer Portal (manage billing). */
  const openPortal = useCallback(async () => {
    const token = await getToken();
    const res = await fetch(`${API_URL}/billing/portal-session`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Couldn't open billing portal.");
    }
    const data = await res.json();
    if (data.portal_url) {
      window.location.href = data.portal_url;
    }
  }, [getToken]);

  return { subscription, loading, refresh, isFree, tier, hasAccess, startCheckout, openPortal };
}
