"use client";
/**
 * Billing dashboard — current plan, upgrade options (Pro / Team), and a
 * "Manage Billing" link to the Stripe Customer Portal.
 */
import { useUser, useClerk } from "@clerk/nextjs";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  ArrowLeft,
  Check,
  CreditCard,
  Loader2,
  LogOut,
  Sparkles,
  Users,
  Zap,
  ExternalLink,
  AlertTriangle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useSubscription } from "@/lib/use-subscription";

const PLAN_FEATURES: Record<string, { name: string; features: string[] }> = {
  free: {
    name: "Free",
    features: [
      "3 video analyses per month",
      "Basic drill library",
      "Community challenges & leaderboard",
    ],
  },
  pro: {
    name: "Pro",
    features: [
      "Unlimited video analyses",
      "Personalized AI training plans",
      "Unlimited AI coach chat",
      "Full progress tracking & streaks",
      "Skill spider charts & trends",
      "Parent dashboard access",
      "Priority processing",
    ],
  },
  team: {
    name: "Team",
    features: [
      "Everything in Pro for 15 athletes",
      "Coach dashboard & analytics",
      "Team roster management",
      "Assign custom workouts",
      "Attendance & completion tracking",
      "Bulk athlete management",
    ],
  },
};

function BillingInner() {
  const { user, isLoaded } = useUser();
  const { signOut } = useClerk();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { subscription, loading, refresh, isFree, tier, startCheckout, openPortal } =
    useSubscription();
  const [checkoutTier, setCheckoutTier] = useState<string | null>(null);
  const [portalLoading, setPortalLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Show a one-time success/cancelled banner after Stripe redirects back
  const checkout = searchParams.get("checkout");
  useEffect(() => {
    if (checkout === "success" || checkout === "cancelled") {
      refresh();
      router.replace("/dashboard/billing");
    }
  }, [checkout, refresh, router]);

  const handleCheckout = async (t: "pro" | "team") => {
    setError(null);
    setCheckoutTier(t);
    try {
      await startCheckout(t);
    } catch (err: any) {
      setError(err?.message || "Couldn't start checkout.");
      setCheckoutTier(null);
    }
  };

  const handlePortal = async () => {
    setError(null);
    setPortalLoading(true);
    try {
      await openPortal();
    } catch (err: any) {
      setError(err?.message || "Couldn't open the billing portal.");
      setPortalLoading(false);
    }
  };

  if (!isLoaded || loading) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-orange-500 animate-spin" />
      </div>
    );
  }

  const displayName = user?.fullName || user?.firstName || "Athlete";
  const currentPlan = PLAN_FEATURES[tier] || PLAN_FEATURES.free;
  const nextBilling = subscription?.current_period_end
    ? new Date(subscription.current_period_end).toLocaleDateString(undefined, {
        year: "numeric",
        month: "long",
        day: "numeric",
      })
    : null;

  return (
    <div className="min-h-screen bg-black">
      {/* Header */}
      <header className="border-b border-zinc-800 bg-zinc-950/50 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-4 h-16 flex items-center justify-between">
          <Link
            href="/dashboard"
            className="flex items-center gap-2 text-zinc-400 hover:text-zinc-200 transition-colors"
          >
            <ArrowLeft className="w-5 h-5" />
            <span className="text-sm font-medium">Dashboard</span>
          </Link>
          <div className="flex items-center gap-4">
            <span className="text-sm text-zinc-400 hidden sm:inline">{displayName}</span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => signOut({ redirectUrl: "/" })}
              className="text-zinc-400 hover:text-zinc-100 gap-2"
            >
              <LogOut className="w-4 h-4" />
              <span className="hidden sm:inline">Sign Out</span>
            </Button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-4 py-8 sm:py-12">
        <div className="mb-10">
          <Badge variant="default" className="mb-4 text-sm px-4 py-1.5">
            <CreditCard className="w-3.5 h-3.5 mr-1.5" />
            Billing
          </Badge>
          <h1 className="text-3xl sm:text-4xl font-bold text-white mb-2">
            Your Plan
          </h1>
          <p className="text-zinc-400 text-lg max-w-xl">
            Manage your subscription, upgrade for unlimited coaching, or update
            your payment details.
          </p>
        </div>

        {checkout === "success" && (
          <div className="mb-8 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 flex items-start gap-3">
            <Check className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
            <p className="text-sm text-emerald-200">
              Your subscription is active. Welcome aboard — your upgraded
              features are ready to use.
            </p>
          </div>
        )}
        {checkout === "cancelled" && (
          <div className="mb-8 rounded-xl border border-zinc-700 bg-zinc-800/40 p-4 flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-zinc-400 shrink-0 mt-0.5" />
            <p className="text-sm text-zinc-300">
              Checkout was cancelled. No changes were made to your plan.
            </p>
          </div>
        )}
        {error && (
          <div className="mb-8 rounded-xl border border-red-500/30 bg-red-500/10 p-4 flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
            <p className="text-sm text-red-200">{error}</p>
          </div>
        )}

        {/* Current plan */}
        <Card className="border-zinc-800 bg-zinc-900/60 mb-10">
          <CardHeader>
            <div className="flex items-center justify-between flex-wrap gap-3">
              <div>
                <CardTitle className="text-white flex items-center gap-2">
                  Current Plan: {currentPlan.name}
                  {isFree ? (
                    <Badge variant="secondary">Free</Badge>
                  ) : (
                    <Badge variant="success">Active</Badge>
                  )}
                </CardTitle>
                <CardDescription className="mt-2">
                  {isFree
                    ? "You're on the free plan — 3 video analyses per month."
                    : `Next billing date: ${nextBilling ?? "—"}`}
                </CardDescription>
              </div>
              {!isFree && (
                <Button
                  variant="outline"
                  onClick={handlePortal}
                  disabled={portalLoading}
                  className="gap-2"
                >
                  {portalLoading ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <ExternalLink className="w-4 h-4" />
                  )}
                  Manage Billing
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent>
            <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {currentPlan.features.map((f) => (
                <li key={f} className="flex items-start gap-2 text-sm text-zinc-300">
                  <Check className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  {f}
                </li>
              ))}
            </ul>
            {/* Usage meter for free tier */}
            {isFree && subscription && (
              <div className="mt-6 rounded-xl border border-zinc-800 bg-black/40 p-4">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-sm font-medium text-zinc-300">
                    Free analyses used this month
                  </span>
                  <span className="text-sm font-bold text-white">
                    {subscription.analyses_used} / {subscription.analyses_limit ?? 3}
                  </span>
                </div>
                <div className="h-2 rounded-full bg-zinc-800 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      (subscription.analyses_remaining ?? 0) === 0
                        ? "bg-red-500"
                        : "bg-orange-500"
                    }`}
                    style={{
                      width: `${Math.min(
                        ((subscription.analyses_used ?? 0) /
                          (subscription.analyses_limit ?? 3)) *
                          100,
                        100
                      )}%`,
                    }}
                  />
                </div>
                <p className="mt-2 text-xs text-zinc-500">
                  {subscription.analyses_remaining === 0
                    ? "You've used all your free analyses. Upgrade for unlimited."
                    : `Upgrade to Pro for unlimited analyses, AI training plans, and Coach AI chat.`}
                </p>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Upgrade options */}
        <h2 className="text-xl font-semibold text-white mb-4">
          {isFree ? "Upgrade your plan" : "Explore other plans"}
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Pro */}
          <Card className="border-zinc-800 bg-zinc-900/60 relative flex flex-col">
            {tier === "pro" && (
              <Badge variant="success" className="absolute top-4 right-4">
                Current
              </Badge>
            )}
            <CardHeader>
              <CardTitle className="text-white flex items-center gap-2">
                <Zap className="w-5 h-5 text-orange-400" />
                Pro
              </CardTitle>
              <CardDescription className="text-2xl font-bold text-white">
                $19
                <span className="text-sm font-normal text-zinc-500">/month</span>
              </CardDescription>
            </CardHeader>
            <CardContent className="flex-1">
              <ul className="space-y-2.5">
                {PLAN_FEATURES.pro.features.map((f) => (
                  <li key={f} className="flex items-start gap-2 text-sm text-zinc-300">
                    <Check className="w-4 h-4 text-orange-400 shrink-0 mt-0.5" />
                    {f}
                  </li>
                ))}
              </ul>
            </CardContent>
            <CardFooter>
              {tier === "pro" ? (
                <Button variant="outline" onClick={handlePortal} className="w-full" disabled={portalLoading}>
                  Manage Subscription
                </Button>
              ) : (
                <Button
                  className="w-full"
                  onClick={() => handleCheckout("pro")}
                  disabled={checkoutTier !== null}
                >
                  {checkoutTier === "pro" ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" /> Starting…
                    </>
                  ) : (
                    "Subscribe to Pro"
                  )}
                </Button>
              )}
            </CardFooter>
          </Card>

          {/* Team */}
          <Card className="border-zinc-800 bg-zinc-900/60 relative flex flex-col">
            {tier === "team" && (
              <Badge variant="success" className="absolute top-4 right-4">
                Current
              </Badge>
            )}
            <CardHeader>
              <CardTitle className="text-white flex items-center gap-2">
                <Users className="w-5 h-5 text-orange-400" />
                Team
              </CardTitle>
              <CardDescription className="text-2xl font-bold text-white">
                $49
                <span className="text-sm font-normal text-zinc-500">/month</span>
              </CardDescription>
            </CardHeader>
            <CardContent className="flex-1">
              <ul className="space-y-2.5">
                {PLAN_FEATURES.team.features.map((f) => (
                  <li key={f} className="flex items-start gap-2 text-sm text-zinc-300">
                    <Check className="w-4 h-4 text-orange-400 shrink-0 mt-0.5" />
                    {f}
                  </li>
                ))}
              </ul>
            </CardContent>
            <CardFooter>
              {tier === "team" ? (
                <Button variant="outline" onClick={handlePortal} className="w-full" disabled={portalLoading}>
                  Manage Subscription
                </Button>
              ) : (
                <Button
                  variant="secondary"
                  className="w-full"
                  onClick={() => handleCheckout("team")}
                  disabled={checkoutTier !== null}
                >
                  {checkoutTier === "team" ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" /> Starting…
                    </>
                  ) : (
                    "Subscribe to Team"
                  )}
                </Button>
              )}
            </CardFooter>
          </Card>
        </div>

        <p className="mt-10 text-xs text-zinc-600 text-center">
          Subscriptions are billed monthly via Stripe and can be cancelled
          anytime from the billing portal. Prices in USD.
        </p>
      </main>
    </div>
  );
}

export default function BillingPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-black flex items-center justify-center">
          <Loader2 className="w-8 h-8 text-orange-500 animate-spin" />
        </div>
      }
    >
      <BillingInner />
    </Suspense>
  );
}
