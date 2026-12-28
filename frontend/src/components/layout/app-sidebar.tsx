"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import {
  BarChart3,
  BookOpen,
  ChevronsUpDown,
  LifeBuoy,
  LogOut,
  MessageSquare,
  MessageSquarePlus,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Settings,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { BrandMark } from "@/components/common/brand-mark";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { RoleBadge } from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { useConversations } from "@/components/providers/conversations-context";
import { useWorkspaceUi } from "@/components/providers/workspace-ui-context";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { getNavItemsForRole, ROLE_DEFINITIONS } from "@/lib/roles";
import type { ConversationSummary } from "@/types/domain";
import { cn } from "@/lib/utils";

const NAV_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  assistant: MessageSquare,
  "knowledge-base": BookOpen,
  tickets: LifeBuoy,
  overview: BarChart3,
  settings: Settings,
};

interface AppSidebarProps {
  collapsed?: boolean;
  onNavigate?: () => void;
  showCollapseToggle?: boolean;
}

function getInitials(fullName: string): string {
  const parts = fullName.trim().split(/\s+/);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
  }
  return fullName.slice(0, 2).toUpperCase();
}

export function AppSidebar({
  collapsed = false,
  onNavigate,
  showCollapseToggle = true,
}: AppSidebarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const { toggleSidebar } = useWorkspaceUi();
  const {
    conversations,
    loadingList,
    listError,
    activeConversationId,
    setActiveConversationId,
    removeConversation,
    refreshConversations,
  } = useConversations();

  const [signingOut, setSigningOut] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ConversationSummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  if (!user) return null;

  const navItems = getNavItemsForRole(user.role);
  const roleDef = ROLE_DEFINITIONS[user.role];

  function handleNewChat() {
    setActiveConversationId(null);
    onNavigate?.();
    router.push("/");
    window.dispatchEvent(new CustomEvent("nexus:new-chat"));
  }

  function handleOpenConversation(convId: string) {
    setActiveConversationId(convId);
    onNavigate?.();
    router.push(`/?c=${encodeURIComponent(convId)}`);
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    const targetId = deleteTarget.id;
    const wasActive = activeConversationId === targetId;
    setDeleting(true);
    try {
      await removeConversation(targetId);
      setDeleteTarget(null);
      if (wasActive) {
        router.replace("/");
      }
    } catch {
      // Toast already surfaced by removeConversation
    } finally {
      setDeleting(false);
    }
  }

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await logout();
      onNavigate?.();
      toast.success("Signed out");
      router.replace("/login");
    } catch {
      toast.error("Sign out failed");
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <>
      <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
        {/* Brand header */}
        <div
          className={cn(
            "flex h-14 shrink-0 items-center border-b border-sidebar-border px-3",
            collapsed ? "justify-center" : "justify-between"
          )}
        >
          <Link
            href="/"
            onClick={() => {
              setActiveConversationId(null);
              onNavigate?.();
            }}
            aria-label={collapsed ? "Operiq AI Home" : undefined}
            className="flex min-w-0 items-center gap-2.5 rounded-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <BrandMark size="md" />
            {!collapsed && (
              <div className="min-w-0 leading-tight">
                <span className="block truncate text-sm font-semibold tracking-tight text-foreground">
                  Operiq AI
                </span>
                <span className="block truncate font-mono text-[10px] text-muted-foreground">
                  Enterprise Assistant
                </span>
              </div>
            )}
          </Link>

          {showCollapseToggle && !collapsed && (
            <Tooltip>
              <TooltipTrigger
                render={
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    onClick={toggleSidebar}
                    aria-label="Collapse sidebar"
                    className="text-muted-foreground hover:text-foreground"
                  />
                }
              >
                <PanelLeftClose className="size-4" aria-hidden="true" />
              </TooltipTrigger>
              <TooltipContent side="right">Collapse sidebar</TooltipContent>
            </Tooltip>
          )}
        </div>

        {/* Expand button when collapsed */}
        {showCollapseToggle && collapsed && (
          <div className="flex justify-center pt-3">
            <Tooltip>
              <TooltipTrigger
                render={
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    onClick={toggleSidebar}
                    aria-label="Expand sidebar"
                    className="text-muted-foreground hover:text-foreground"
                  />
                }
              >
                <PanelLeftOpen className="size-4" aria-hidden="true" />
              </TooltipTrigger>
              <TooltipContent side="right">Expand sidebar</TooltipContent>
            </Tooltip>
          </div>
        )}

        {/* Primary New Chat CTA */}
        <div className={cn("px-3 pt-3 pb-2", collapsed && "flex justify-center px-2")}>
          {collapsed ? (
            <Tooltip>
              <TooltipTrigger
                render={
                  <Button
                    type="button"
                    size="icon"
                    onClick={handleNewChat}
                    aria-label="New chat"
                    className="bg-[#4F46E5] text-white hover:bg-[#4338CA]"
                  />
                }
              >
                <MessageSquarePlus className="size-4" aria-hidden="true" />
              </TooltipTrigger>
              <TooltipContent side="right">New chat</TooltipContent>
            </Tooltip>
          ) : (
            <Button
              type="button"
              onClick={handleNewChat}
              className="w-full justify-start gap-2 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
            >
              <MessageSquarePlus className="size-4" aria-hidden="true" />
              New Chat
            </Button>
          )}
        </div>

        {/* Workspace Navigation & Persisted Recent Chats */}
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-2.5 py-2">
          <nav aria-label="Primary navigation">
            {!collapsed && (
              <p className="px-2 pb-1.5 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
                Workspace
              </p>
            )}
            <ul className="space-y-0.5">
              {navItems.map((item) => {
                const Icon = NAV_ICONS[item.id] ?? MessageSquare;
                const isActive =
                  item.href === "/"
                    ? pathname === "/" && !activeConversationId
                    : pathname.startsWith(item.href);

                const linkEl = (
                  <Link
                    href={item.href}
                    onClick={() => {
                      if (item.href === "/") {
                        setActiveConversationId(null);
                      }
                      onNavigate?.();
                    }}
                    aria-label={collapsed ? item.label : undefined}
                    aria-current={isActive ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                      collapsed && "justify-center px-2",
                      isActive
                        ? "bg-[#EEF2FF] font-medium text-[#4F46E5]"
                        : "text-slate-700 hover:bg-slate-100 hover:text-foreground"
                    )}
                  >
                    <Icon
                      className={cn(
                        "size-4 shrink-0",
                        isActive ? "text-[#4F46E5]" : "text-slate-500"
                      )}
                      aria-hidden="true"
                    />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                );

                return (
                  <li key={item.id}>
                    {collapsed ? (
                      <Tooltip>
                        <TooltipTrigger render={linkEl} />
                        <TooltipContent side="right">{item.label}</TooltipContent>
                      </Tooltip>
                    ) : (
                      linkEl
                    )}
                  </li>
                );
              })}
            </ul>
          </nav>

          {/* Persisted Recent Chats */}
          {!collapsed && (
            <section aria-label="Recent chats" className="mt-5 flex min-h-0 flex-1 flex-col">
              <Separator className="mb-4" />
              <div className="flex items-center justify-between px-2 pb-1.5">
                <p className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
                  Recent Chats
                </p>
                {conversations.length > 0 && (
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {conversations.length}
                  </span>
                )}
              </div>

              {loadingList && (
                <div className="space-y-1.5 px-1 pt-1">
                  <Skeleton className="h-8 w-full rounded-md" />
                  <Skeleton className="h-8 w-full rounded-md" />
                  <Skeleton className="h-8 w-4/5 rounded-md" />
                </div>
              )}

              {!loadingList && listError && (
                <div className="rounded-lg border border-red-200 bg-red-50/70 p-2.5 text-xs text-red-800">
                  <p>{listError}</p>
                  <button
                    type="button"
                    onClick={() => void refreshConversations()}
                    className="mt-1.5 inline-flex items-center gap-1 font-medium underline underline-offset-2"
                  >
                    <RefreshCw className="size-3" aria-hidden="true" />
                    Retry
                  </button>
                </div>
              )}

              {!loadingList && !listError && conversations.length === 0 && (
                <div className="rounded-lg border border-dashed border-border bg-background/70 px-3 py-3 text-xs leading-relaxed text-muted-foreground">
                  No saved conversations yet. Ask a question to start your first chat.
                </div>
              )}

              {!loadingList && !listError && conversations.length > 0 && (
                <ul className="space-y-0.5 pb-2">
                  {conversations.map((conv) => {
                    const isSelected =
                      pathname === "/" && activeConversationId === conv.id;
                    return (
                      <li
                        key={conv.id}
                        className="group relative flex items-center"
                      >
                        <button
                          type="button"
                          onClick={() => handleOpenConversation(conv.id)}
                          aria-current={isSelected ? "page" : undefined}
                          title={conv.title}
                          className={cn(
                            "flex min-w-0 flex-1 items-center gap-2 rounded-lg py-1.5 pr-8 pl-2.5 text-left text-xs transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                            isSelected
                              ? "bg-[#EEF2FF] font-medium text-[#4F46E5]"
                              : "text-slate-700 hover:bg-slate-100 hover:text-foreground"
                          )}
                        >
                          <MessageSquare
                            className={cn(
                              "size-3.5 shrink-0",
                              isSelected ? "text-[#4F46E5]" : "text-slate-400"
                            )}
                            aria-hidden="true"
                          />
                          <span className="truncate">{conv.title}</span>
                        </button>

                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setDeleteTarget(conv);
                          }}
                          aria-label={`Delete conversation ${conv.title}`}
                          className={cn(
                            "absolute right-1.5 rounded p-1 text-muted-foreground transition-opacity hover:bg-red-50 hover:text-destructive focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                            isSelected
                              ? "opacity-80 hover:opacity-100"
                              : "opacity-0 group-hover:opacity-100"
                          )}
                        >
                          <Trash2 className="size-3.5" aria-hidden="true" />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          )}
        </div>

        {/* Authenticated User Account Menu */}
        <div className="border-t border-sidebar-border p-2.5">
          <DropdownMenu>
            <DropdownMenuTrigger
              render={
                <button
                  type="button"
                  aria-label="Open account menu"
                  className={cn(
                    "flex w-full items-center gap-2.5 rounded-lg p-2 text-left transition-colors hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                    collapsed && "justify-center"
                  )}
                />
              }
            >
              <span className="flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-background font-mono text-xs font-semibold text-[#4F46E5]">
                {getInitials(user.full_name)}
              </span>
              {!collapsed && (
                <>
                  <div className="min-w-0 flex-1 leading-tight">
                    <p className="truncate text-xs font-medium text-foreground">
                      {user.full_name}
                    </p>
                    <p className="truncate font-mono text-[11px] text-muted-foreground">
                      {roleDef.shortLabel}
                    </p>
                  </div>
                  <ChevronsUpDown
                    className="size-3.5 shrink-0 text-muted-foreground"
                    aria-hidden="true"
                  />
                </>
              )}
            </DropdownMenuTrigger>

            <DropdownMenuContent side="top" align="start" className="w-60">
              <DropdownMenuGroup>
                <DropdownMenuLabel className="space-y-1.5 py-1.5">
                  <p className="truncate text-xs font-semibold text-foreground">
                    {user.full_name}
                  </p>
                  <p className="truncate font-mono text-[11px] font-normal text-muted-foreground">
                    {user.email}
                  </p>
                  <div className="pt-0.5">
                    <RoleBadge role={user.role} />
                  </div>
                </DropdownMenuLabel>
              </DropdownMenuGroup>
              <DropdownMenuSeparator />
              <DropdownMenuGroup>
                <DropdownMenuItem
                  onClick={() => {
                    onNavigate?.();
                    router.push("/settings");
                  }}
                >
                  <Settings className="size-4" aria-hidden="true" />
                  Settings
                </DropdownMenuItem>
                <DropdownMenuItem
                  variant="destructive"
                  disabled={signingOut}
                  onClick={handleSignOut}
                >
                  <LogOut className="size-4" aria-hidden="true" />
                  {signingOut ? "Signing out..." : "Sign out"}
                </DropdownMenuItem>
              </DropdownMenuGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {/* Delete Conversation Confirmation */}
      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && !deleting && setDeleteTarget(null)}
        title="Delete conversation?"
        description={
          deleteTarget
            ? `Permanently delete "${deleteTarget.title}" and all of its messages? This action cannot be undone.`
            : ""
        }
        confirmLabel="Delete Conversation"
        destructive
        pending={deleting}
        onConfirm={handleConfirmDelete}
      />
    </>
  );
}
