"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ShieldAlert } from "lucide-react";
import { RoleBadge } from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { Button } from "@/components/ui/button";
import { canAccessRoute, NAV_ITEMS } from "@/lib/roles";

export function RoleRouteGuard({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user } = useAuth();

  if (!user) return null;

  if (canAccessRoute(user.role, pathname)) {
    return <>{children}</>;
  }

  const matchedItem = NAV_ITEMS.find((item) =>
    item.href === "/" ? pathname === "/" : pathname.startsWith(item.href)
  );

  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 text-center">
        <div className="mx-auto flex size-11 items-center justify-center rounded-lg border border-amber-200 bg-amber-50 text-amber-700">
          <ShieldAlert className="size-5" aria-hidden="true" />
        </div>
        <h1 className="mt-4 text-base font-semibold text-foreground">
          Access restricted
        </h1>
        <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
          {matchedItem
            ? `Your account does not have permission to access ${matchedItem.label}.`
            : "Your account does not have permission to access this workspace."}
        </p>

        <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-xs text-muted-foreground">
          <span>Your role:</span>
          <RoleBadge role={user.role} />
        </div>

        {matchedItem && (
          <div className="mt-3 rounded-lg border border-border bg-background p-3">
            <p className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
              Permitted Roles
            </p>
            <div className="mt-2 flex flex-wrap justify-center gap-1.5">
              {matchedItem.allowedRoles.map((role) => (
                <RoleBadge key={role} role={role} />
              ))}
            </div>
          </div>
        )}

        <div className="mt-5 flex justify-center">
          <Button
            nativeButton={false}
            render={<Link href="/" />}
            className="bg-[#4F46E5] text-white hover:bg-[#4338CA]"
          >
            Return to AI Assistant
          </Button>
        </div>
      </div>
    </div>
  );
}
