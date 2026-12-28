"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Menu } from "lucide-react";
import { BrandMark } from "@/components/common/brand-mark";
import { RoleBadge } from "@/components/common/status-badge";
import { AppSidebar } from "@/components/layout/app-sidebar";
import { RoleRouteGuard } from "@/components/layout/role-route-guard";
import { useAuth } from "@/components/providers/auth-context";
import { ConversationsProvider } from "@/components/providers/conversations-context";
import { useWorkspaceUi } from "@/components/providers/workspace-ui-context";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { user, status } = useAuth();
  const { sidebarCollapsed, mobileNavOpen, setMobileNavOpen } = useWorkspaceUi();

  useEffect(() => {
    if (status === "unauthenticated") {
      router.replace("/login");
    }
  }, [status, router]);

  if (status === "loading" || !user) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-background px-4">
        <BrandMark size="lg" />
        <div className="mt-4 flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin text-[#4F46E5]" aria-hidden="true" />
          <span>Verifying session...</span>
        </div>
      </div>
    );
  }

  return (
    <ConversationsProvider>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-[#4F46E5] focus:px-3 focus:py-2 focus:text-xs focus:font-medium focus:text-white focus:shadow-md focus:outline-none"
      >
        Skip to main content
      </a>
      <div className="flex h-screen overflow-hidden bg-background">
        {/* Desktop Collapsible Sidebar (lg+ so 768px tablets get full width via drawer) */}
        <aside
          aria-label="Sidebar navigation"
          className={cn(
            "hidden shrink-0 border-r border-sidebar-border bg-sidebar transition-[width] duration-200 lg:block",
            sidebarCollapsed ? "w-[68px]" : "w-[260px]"
          )}
        >
          <AppSidebar collapsed={sidebarCollapsed} showCollapseToggle />
        </aside>

        {/* Mobile & Tablet Navigation Drawer */}
        <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
          <SheetContent
            side="left"
            showCloseButton={false}
            className="w-[272px] p-0"
          >
            <SheetTitle className="sr-only">Operiq AI Navigation</SheetTitle>
            <AppSidebar
              collapsed={false}
              showCollapseToggle={false}
              onNavigate={() => setMobileNavOpen(false)}
            />
          </SheetContent>
        </Sheet>

        {/* Main Column */}
        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {/* Mobile & Tablet Header Bar */}
          <header className="flex h-14 shrink-0 items-center justify-between border-b border-border bg-card px-4 lg:hidden">
            <div className="flex items-center gap-2.5">
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={() => setMobileNavOpen(true)}
                aria-label="Open navigation menu"
                className="size-9"
              >
                <Menu className="size-5" aria-hidden="true" />
              </Button>
              <BrandMark size="sm" />
              <span className="text-sm font-semibold tracking-tight text-foreground">
                Operiq AI
              </span>
            </div>
            <RoleBadge role={user.role} />
          </header>

          {/* Scrollable Workspace Content */}
          <main
            id="main-content"
            tabIndex={-1}
            className="flex min-h-0 flex-1 flex-col overflow-y-auto focus:outline-none"
          >
            <RoleRouteGuard>{children}</RoleRouteGuard>
          </main>
        </div>
      </div>
    </ConversationsProvider>
  );
}
