"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  LifeBuoy,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { EmptyState } from "@/components/common/empty-state";
import { ErrorState } from "@/components/common/error-state";
import { TableSkeleton } from "@/components/common/loading-skeletons";
import { PageHeader } from "@/components/common/page-header";
import {
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { CreateTicketDialog } from "@/components/tickets/create-ticket-dialog";
import { TicketInspector } from "@/components/tickets/ticket-inspector";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  ApiClientError,
  fetchTicketAssignees,
  fetchTicketDetail,
  fetchTickets,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import type { TicketAssigneeOption, TicketRecord } from "@/types/domain";

const PAGE_SIZE = 6;

const STATUS_LABELS: Record<string, string> = {
  all: "All statuses",
  open: "Open",
  in_progress: "In Progress",
  resolved: "Resolved",
  closed: "Closed",
};

const PRIORITY_LABELS: Record<string, string> = {
  all: "All priorities",
  urgent: "Urgent",
  high: "High",
  medium: "Medium",
  low: "Low",
};

function SupportTicketsContent() {
  const searchParams = useSearchParams();
  const deepLinkTicketId = searchParams.get("ticket");
  const { user, refreshSession } = useAuth();

  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [priorityFilter, setPriorityFilter] = useState("all");
  const [page, setPage] = useState(0);

  const [tickets, setTickets] = useState<TicketRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [assignees, setAssignees] = useState<TicketAssigneeOption[]>([]);
  const [selectedTicket, setSelectedTicket] = useState<TicketRecord | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const fetchKey = `${appliedSearch}|${statusFilter}|${priorityFilter}|${page}|${reloadTick}`;
  const loading = loadedKey !== fetchKey;

  const hasFilters =
    appliedSearch.trim() !== "" ||
    searchInput.trim() !== "" ||
    statusFilter !== "all" ||
    priorityFilter !== "all";

  // Debounce search input cleanly so typing doesn't spam requests
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setAppliedSearch(searchInput.trim());
      setPage(0);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  // Load eligible support assignees once
  useEffect(() => {
    let active = true;
    async function loadAssignees() {
      try {
        const list = await fetchTicketAssignees();
        if (active) setAssignees(list);
      } catch {
        // Assignees selector falls back gracefully if unavailable
      }
    }
    void loadAssignees();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    async function runFetch() {
      try {
        const res = await fetchTickets({
          q: appliedSearch || undefined,
          status: statusFilter,
          priority: priorityFilter,
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
        });
        if (!active) return;
        setTickets(res.items);
        setTotal(res.total);
        setErrorMsg(null);
        setLoadedKey(fetchKey);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.status === 401) {
          toast.error("Your session expired. Please sign in again.");
          await refreshSession();
          return;
        }
        setErrorMsg(
          err instanceof ApiClientError
            ? err.message
            : "Unable to load support tickets."
        );
        setLoadedKey(fetchKey);
      }
    }
    void runFetch();
    return () => {
      active = false;
    };
  }, [appliedSearch, statusFilter, priorityFilter, page, fetchKey, refreshSession]);

  const triggerReload = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  // Support deep linking from Manager Overview (/tickets?ticket=<id>)
  useEffect(() => {
    if (!deepLinkTicketId) return;
    let active = true;
    async function openDeepLinked(ticketId: string) {
      try {
        const detail = await fetchTicketDetail(ticketId);
        if (active) setSelectedTicket(detail);
      } catch {
        // Ignore stale or unknown query param
      }
    }
    void openDeepLinked(deepLinkTicketId);
    return () => {
      active = false;
    };
  }, [deepLinkTicketId]);

  function resetFilters() {
    setSearchInput("");
    setAppliedSearch("");
    setStatusFilter("all");
    setPriorityFilter("all");
    setPage(0);
  }

  function handleTicketCreated(created: TicketRecord) {
    setSelectedTicket(created);
    setPage(0);
    triggerReload();
  }

  function handleTicketUpdated(updated: TicketRecord) {
    setSelectedTicket(updated);
    setTickets((prev) =>
      prev.map((item) => (item.id === updated.id ? updated : item))
    );
    triggerReload();
  }

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const rangeStart = total === 0 ? 0 : page * PAGE_SIZE + 1;
  const rangeEnd = Math.min(total, (page + 1) * PAGE_SIZE);

  return (
    <div className="flex flex-1 flex-col">
      <PageHeader
        title="Support Tickets"
        description="Search, triage, update status and priority, and generate grounded AI summaries for authorized support tickets."
        badge={tickets.some((ticket) => ticket.title.endsWith("[Synthetic Demo]")) && (
          <span className="rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[11px] font-medium text-amber-800">
            Includes fictional tickets
          </span>
        )}
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={triggerReload}
              disabled={loading}
              className="gap-1.5"
            >
              <RefreshCw
                className={cn("size-3.5", loading && "animate-spin")}
                aria-hidden="true"
              />
              <span className="hidden sm:inline">Refresh</span>
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => setCreateOpen(true)}
              className="gap-1.5 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
            >
              <Plus className="size-3.5" aria-hidden="true" />
              New Ticket
            </Button>
          </div>
        }
      />

      <div className="mx-auto w-full max-w-6xl space-y-5 p-4 sm:p-6">
        {/* Search & Filter Toolbar */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1 sm:max-w-sm">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by ticket key, subject, or requester..."
              aria-label="Search support tickets"
              className="h-9 bg-card pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={statusFilter}
              onValueChange={(v) => {
                setStatusFilter(v ?? "all");
                setPage(0);
              }}
            >
              <SelectTrigger
                aria-label="Filter tickets by status"
                className="h-9 flex-1 bg-card sm:w-[144px] sm:flex-none"
              >
                <SelectValue>{STATUS_LABELS[statusFilter]}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                <SelectItem value="open">Open</SelectItem>
                <SelectItem value="in_progress">In Progress</SelectItem>
                <SelectItem value="resolved">Resolved</SelectItem>
                <SelectItem value="closed">Closed</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={priorityFilter}
              onValueChange={(v) => {
                setPriorityFilter(v ?? "all");
                setPage(0);
              }}
            >
              <SelectTrigger
                aria-label="Filter tickets by priority"
                className="h-9 flex-1 bg-card sm:w-[144px] sm:flex-none"
              >
                <SelectValue>{PRIORITY_LABELS[priorityFilter]}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All priorities</SelectItem>
                <SelectItem value="urgent">Urgent</SelectItem>
                <SelectItem value="high">High</SelectItem>
                <SelectItem value="medium">Medium</SelectItem>
                <SelectItem value="low">Low</SelectItem>
              </SelectContent>
            </Select>

            {hasFilters && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={resetFilters}
                className="gap-1.5 text-muted-foreground"
              >
                <RotateCcw className="size-3.5" aria-hidden="true" />
                Reset
              </Button>
            )}
          </div>
        </div>

        {/* Two-Pane Queue Table & Inspector */}
        <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
          {/* Ticket Queue Table + Pagination */}
          <div className="space-y-3 lg:col-span-7">
            {loading && tickets.length === 0 ? (
              <TableSkeleton rows={5} />
            ) : errorMsg ? (
              <ErrorState
                title="Unable to load support tickets"
                message={errorMsg}
                onRetry={triggerReload}
              />
            ) : (
              <div className="overflow-hidden rounded-lg border border-border bg-card">
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-background/70 hover:bg-background/70">
                        <TableHead className="w-24">Key</TableHead>
                        <TableHead>Subject &amp; Requester</TableHead>
                        <TableHead className="w-24">Priority</TableHead>
                        <TableHead className="w-28">Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {tickets.length === 0 ? (
                        <TableRow className="hover:bg-transparent">
                          <TableCell
                            colSpan={4}
                            className="p-0 whitespace-normal"
                          >
                            <EmptyState
                              icon={LifeBuoy}
                              title={
                                hasFilters
                                  ? "No matching support tickets"
                                  : "No support tickets found"
                              }
                              description={
                                hasFilters
                                  ? "Try adjusting your search query, status, or priority filters."
                                  : "Create a new support ticket or load the fictional sample tickets."
                              }
                              action={
                                hasFilters ? (
                                  <Button
                                    type="button"
                                    variant="outline"
                                    size="sm"
                                    onClick={resetFilters}
                                  >
                                    Clear filters
                                  </Button>
                                ) : (
                                  <Button
                                    type="button"
                                    size="sm"
                                    onClick={() => setCreateOpen(true)}
                                    className="bg-[#4F46E5] text-white hover:bg-[#4338CA]"
                                  >
                                    Create first ticket
                                  </Button>
                                )
                              }
                              className="rounded-none border-0 py-14"
                            />
                          </TableCell>
                        </TableRow>
                      ) : (
                        tickets.map((ticket) => {
                          const isSelected = selectedTicket?.id === ticket.id;
                          return (
                            <TableRow
                              key={ticket.id}
                              onClick={() => setSelectedTicket(ticket)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                  e.preventDefault();
                                  setSelectedTicket(ticket);
                                }
                              }}
                              tabIndex={0}
                              aria-selected={isSelected}
                              className={cn(
                                "cursor-pointer transition-colors focus-visible:bg-[#EEF2FF]/60 focus-visible:outline-none",
                                isSelected
                                  ? "bg-[#EEF2FF]/70 shadow-[inset_3px_0_0_#4F46E5] hover:bg-[#EEF2FF]/80"
                                  : "hover:bg-muted/50"
                              )}
                            >
                              <TableCell className="align-top font-mono text-xs font-semibold text-[#4F46E5]">
                                {ticket.ticket_key}
                              </TableCell>
                              <TableCell className="max-w-[260px] align-top whitespace-normal">
                                <p className="line-clamp-2 text-sm font-medium leading-snug text-foreground">
                                  {ticket.title}
                                </p>
                                <p className="mt-1 text-xs text-muted-foreground">
                                  {ticket.requester_name} ·{" "}
                                  {ticket.assignee_name ?? "Unassigned"}
                                </p>
                              </TableCell>
                              <TableCell className="align-top">
                                <TicketPriorityBadge priority={ticket.priority} />
                              </TableCell>
                              <TableCell className="align-top">
                                <TicketStatusBadge status={ticket.status} />
                              </TableCell>
                            </TableRow>
                          );
                        })
                      )}
                    </TableBody>
                  </Table>
                </div>

                {/* Pagination Footer */}
                {total > 0 && (
                  <div
                    aria-live="polite"
                    className="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-background/40 px-4 py-2.5 text-xs text-muted-foreground"
                  >
                    <span>
                      Showing{" "}
                      <span className="font-mono font-medium text-foreground">
                        {rangeStart}–{rangeEnd}
                      </span>{" "}
                      of{" "}
                      <span className="font-mono font-medium text-foreground">
                        {total}
                      </span>{" "}
                      tickets
                    </span>

                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={page === 0 || loading}
                        onClick={() => setPage((p) => Math.max(0, p - 1))}
                        aria-label="Previous page"
                        className="h-7 gap-1 px-2 text-xs"
                      >
                        <ChevronLeft className="size-3.5" aria-hidden="true" />
                        Prev
                      </Button>
                      <span className="px-1.5 font-mono text-[11px] text-foreground">
                        {page + 1} / {totalPages}
                      </span>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={page + 1 >= totalPages || loading}
                        onClick={() =>
                          setPage((p) => Math.min(totalPages - 1, p + 1))
                        }
                        aria-label="Next page"
                        className="h-7 gap-1 px-2 text-xs"
                      >
                        Next
                        <ChevronRight className="size-3.5" aria-hidden="true" />
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Right-hand Ticket Inspector & AI Panel */}
          <aside
            aria-label="Ticket inspector"
            className="rounded-lg border border-border bg-card p-5 lg:sticky lg:top-6 lg:col-span-5"
          >
            {selectedTicket && user ? (
              <TicketInspector
                key={`${selectedTicket.id}-${selectedTicket.updated_at}`}
                ticket={selectedTicket}
                assignees={assignees}
                currentUserId={user.id}
                currentUserRole={user.role}
                onUpdated={handleTicketUpdated}
              />
            ) : (
              <div className="flex flex-col items-center justify-center py-12 text-center">
                <div className="flex size-10 items-center justify-center rounded-lg border border-border bg-background text-[#4F46E5]">
                  <Sparkles className="size-5" aria-hidden="true" />
                </div>
                <p className="mt-3 text-sm font-medium text-foreground">
                  Select a ticket to inspect
                </p>
                <p className="mt-1 max-w-xs text-xs leading-relaxed text-muted-foreground">
                  Click any row in the support queue to inspect full details,
                  update status, priority, or ownership, generate an AI summary,
                  or ask targeted questions about the ticket.
                </p>
              </div>
            )}
          </aside>
        </div>
      </div>

      {user && (
        <CreateTicketDialog
          open={createOpen}
          onOpenChange={setCreateOpen}
          assignees={assignees}
          currentUserId={user.id}
          currentUserRole={user.role}
          onCreated={handleTicketCreated}
        />
      )}
    </div>
  );
}

export default function SupportTicketsPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto w-full max-w-6xl p-6">
          <TableSkeleton rows={5} />
        </div>
      }
    >
      <SupportTicketsContent />
    </Suspense>
  );
}
