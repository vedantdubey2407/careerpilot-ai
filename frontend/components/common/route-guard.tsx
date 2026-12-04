"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";

import { useAuth } from "@/lib/auth";
import { useProfile } from "@/hooks/use-profile";
import { LogoMark } from "@/components/brand/logo";

function FullScreenLoader({ label }: { label: string }) {
  return (
    <div className="grid min-h-dvh place-items-center" role="status" aria-live="polite">
      <div className="flex flex-col items-center gap-3 text-muted-foreground">
        <LogoMark className="size-9 animate-pulse" />
        <span className="text-sm">{label}</span>
      </div>
    </div>
  );
}

/**
 * Client-side gate. `requireOnboarding`: signed-in users who haven't finished onboarding
 * are sent to /onboarding first.
 */
export function RequireAuth({
  children,
  requireOnboarding = true,
}: {
  children: React.ReactNode;
  requireOnboarding?: boolean;
}) {
  const { status } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const profile = useProfile();

  React.useEffect(() => {
    if (status === "anonymous") router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [status, router, pathname]);

  const needsOnboarding = requireOnboarding && profile.data && !profile.data.profile.onboarding_completed;
  React.useEffect(() => {
    if (needsOnboarding) router.replace("/onboarding");
  }, [needsOnboarding, router]);

  if (status !== "authenticated") return <FullScreenLoader label="Checking your session" />;
  if (profile.isPending) return <FullScreenLoader label="Loading your profile" />;
  if (profile.isError)
    return (
      <div className="grid min-h-dvh place-items-center p-6 text-center">
        <div className="max-w-sm space-y-2">
          <p className="font-medium">Your profile didn&apos;t load.</p>
          <p className="text-sm text-muted-foreground">{profile.error.message}</p>
          <button className="text-sm text-primary underline" onClick={() => profile.refetch()}>
            Try again
          </button>
        </div>
      </div>
    );
  if (needsOnboarding) return <FullScreenLoader label="Opening onboarding" />;
  return <>{children}</>;
}

/** For /login and /register: signed-in users go straight to the app. */
export function RedirectIfAuthed({ children }: { children: React.ReactNode }) {
  const { status } = useAuth();
  const router = useRouter();
  React.useEffect(() => {
    if (status === "authenticated") router.replace("/dashboard");
  }, [status, router]);
  if (status === "loading") return <FullScreenLoader label="Checking your session" />;
  if (status === "authenticated") return <FullScreenLoader label="Opening your dashboard" />;
  return <>{children}</>;
}
