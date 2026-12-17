"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  CheckCircle2,
  Clock,
  Flame,
  FolderOpen,
  RefreshCw,
  Ticket,
  Users,
} from "lucide-react";
import { toast } from "sonner";
import { EmptyState } from "@/components/common/empty-state";
import { ErrorState } from "@/components/common/error-state";
import { MetricCardsSkeleton } from "@/components/common/loading-skeletons";
import { PageHeader } from "@/components/common/page-header";
import {
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { Button } from "@/components/ui/button";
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
import { ApiClientError, fetchOverviewMetrics } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { DistributionBucket, OverviewMetrics } from "@/types/domain";

const RANGE_LABELS: Record<string, string> = {
  all: "All time",
  "30": "Created: Last 30 days",
  "7": "Created: Last 7 days",
};

const RANGE_DESCRIPTIONS: Record<string, string> = {
  all: "All tickets (all time)",
  "30": "Tickets created in last 30 days",
  "7": "Tickets created in last 7 days",
};

const STATUS_BAR_COLORS: Record<string, string> = {
  open: "bg-[#4F46E5]",
  in_progress: "bg-amber-500",
  resolved: "bg-emerald-600",
  closed: "bg-slate-400",
};

const PRIORITY_BAR_COLORS: Record<string, string> = {
  urgent: "bg-red-600",
  high: "bg-amber-500",
  medium: "bg-sky-500",
  low: "bg-slate-400",
};

function formatShortDate(iso: string): string {
  try {
    return new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function DistributionChart({
  buckets,
  total,
  colorMap,
}: {
  buckets: DistributionBucket[];
  total: number;
  colorMap: Record<string, string>;
}) {
  return (
    <div className="mt-4 space-y-3.5" role="list">
      {buckets.map((bucket) => {
        const pct = total > 0 ? Math.round((bucket.count / total) * 100) : 0;
        const barColor = colorMap[bucket.key] ?? "bg-[#4F46E5]";
        return (
          <div key={bucket.key} role="listitem" className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-foreground">{bucket.label}</span>
              <span className="font-mono text-muted-foreground tabular-nums">
                <strong className="font-semibold text-foreground">
                  {bucket.count}
                </strong>{" "}
                ({pct}%)
              </span>
            </div>
            <div
              className="h-2 w-full overflow-hidden rounded-full bg-muted"
              aria-hidden="true"
            >
              <div
                className={cn(
                  "h-full rounded-full transition-all duration-300",
                  barColor
                )}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function ManagerOverviewPage() {
  const { refreshSession } = useAuth();
  const [rangeKey, setRangeKey] = useState<string>("all");
  const [reloadTick, setReloadTick] = useState(0);
  const [metrics, setMetrics] = useState<OverviewMetrics | null>(null);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fetchKey = `${rangeKey}|${reloadTick}`;
  const loading = loadedKey !== fetchKey;

  useEffect(() => {
    let active = true;
    async function runFetch() {
      try {
        const days = rangeKey === "all" ? null : Number(rangeKey);
        const data = await fetchOverviewMetrics({ days });
        if (!active) return;
        setMetrics(data);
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
            : "Unable to load operational metrics."
        );
        setLoadedKey(fetchKey);
      }
    }
    void runFetch();
    return () => {
      active = false;
    };
  }, [rangeKey, fetchKey, refreshSession]);

  const triggerReload = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  const activeCount = metrics
    ? metrics.open_tickets + metrics.in_progress_tickets
    : 0;
  const completedCount = metrics
    ? metrics.resolved_tickets + metrics.closed_tickets
    : 0;
  const completionPct =
    metrics && metrics.total_tickets > 0
      ? Math.round((completedCount / metrics.total_tickets) * 100)
      : null;

  return (
    <div className="flex flex-1 flex-col">
      <PageHeader
        title="Manager Overview"
        description="Operational metrics computed directly from live SQLite ticket and knowledge-base records."
        badge={
          <span className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[11px] font-medium text-slate-700">
            Live SQLite Aggregates
          </span>
        }
        actions={
          <div className="flex items-center gap-2">
            <Select
              value={rangeKey}
              onValueChange={(v) => setRangeKey(v ?? "all")}
            >
              <SelectTrigger
                aria-label="Filter metrics by ticket creation date"
                className="h-8 w-[176px] bg-card text-xs sm:w-[190px]"
              >
                <SelectValue>{RANGE_LABELS[rangeKey]}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All time</SelectItem>
                <SelectItem value="30">Created: Last 30 days</SelectItem>
                <SelectItem value="7">Created: Last 7 days</SelectItem>
              </SelectContent>
            </Select>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={loading}
              onClick={triggerReload}
              className="gap-1.5"
            >
              <RefreshCw
                className={cn("size-3.5", loading && "animate-spin")}
                aria-hidden="true"
              />
              <span className="hidden sm:inline">Refresh</span>
            </Button>
          </div>
        }
      />

      <div className="mx-auto w-full max-w-6xl space-y-6 p-4 sm:p-6">
        {loading && !metrics ? (
          <MetricCardsSkeleton count={4} />
        ) : errorMsg ? (
          <ErrorState
            title="Unable to load Manager Overview"
            message={errorMsg}
            onRetry={triggerReload}
          />
        ) : metrics ? (
          <>
            {/* KPI Summary Row */}
            <section aria-label="Key operational metrics">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-lg border border-border bg-card p-5 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-muted-foreground">
                      Total Tickets
                    </span>
                    <Ticket
                      className="size-4 text-muted-foreground"
                      aria-hidden="true"
                    />
                  </div>
                  <p className="mt-2 font-mono text-2xl font-semibold text-foreground tabular-nums">
                    {metrics.total_tickets}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {metrics.unassigned_tickets} unassigned ·{" "}
                    {RANGE_DESCRIPTIONS[rangeKey]}
                  </p>
                </div>

                <div className="rounded-lg border border-border bg-card p-5 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-muted-foreground">
                      Active Queue
                    </span>
                    <FolderOpen
                      className="size-4 text-[#4F46E5]"
                      aria-hidden="true"
                    />
                  </div>
                  <p className="mt-2 font-mono text-2xl font-semibold text-foreground tabular-nums">
                    {activeCount}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {metrics.open_tickets} open · {metrics.in_progress_tickets}{" "}
                    in progress
                  </p>
                </div>

                <div className="rounded-lg border border-border bg-card p-5 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-muted-foreground">
                      Resolved &amp; Closed
                    </span>
                    <CheckCircle2
                      className="size-4 text-emerald-600"
                      aria-hidden="true"
                    />
                  </div>
                  <p className="mt-2 font-mono text-2xl font-semibold text-foreground tabular-nums">
                    {completedCount}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {metrics.resolved_tickets} resolved ·{" "}
                    {metrics.closed_tickets} closed
                    {completionPct !== null ? ` (${completionPct}%)` : ""}
                  </p>
                </div>

                <div className="rounded-lg border border-border bg-card p-5 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-muted-foreground">
                      High &amp; Urgent Priority
                    </span>
                    <Flame
                      className="size-4 text-amber-600"
                      aria-hidden="true"
                    />
                  </div>
                  <p className="mt-2 font-mono text-2xl font-semibold text-foreground tabular-nums">
                    {metrics.high_priority_tickets}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {metrics.urgent_tickets} urgent ·{" "}
                    {metrics.high_priority_tickets - metrics.urgent_tickets} high
                  </p>
                </div>
              </div>
            </section>

            {/* Distribution Charts Row */}
            <section className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              <div className="rounded-lg border border-border bg-card p-5">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <div className="flex items-center gap-2">
                    <BarChart3
                      className="size-4 text-[#4F46E5]"
                      aria-hidden="true"
                    />
                    <h2 className="text-sm font-semibold text-foreground">
                      Ticket Distribution by Status
                    </h2>
                  </div>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {metrics.total_tickets} total
                  </span>
                </div>
                {metrics.total_tickets === 0 ? (
                  <EmptyState
                    icon={BarChart3}
                    title="No tickets in this period"
                    description="Create tickets or expand the date filter to view status distribution."
                    className="mt-4 border-0 py-8"
                  />
                ) : (
                  <DistributionChart
                    buckets={metrics.status_distribution}
                    total={metrics.total_tickets}
                    colorMap={STATUS_BAR_COLORS}
                  />
                )}
              </div>

              <div className="rounded-lg border border-border bg-card p-5">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <div className="flex items-center gap-2">
                    <Flame
                      className="size-4 text-amber-600"
                      aria-hidden="true"
                    />
                    <h2 className="text-sm font-semibold text-foreground">
                      Ticket Distribution by Priority
                    </h2>
                  </div>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {metrics.urgent_tickets} urgent
                  </span>
                </div>
                {metrics.total_tickets === 0 ? (
                  <EmptyState
                    icon={Flame}
                    title="No priority records yet"
                    description="Priority counts are calculated directly from stored ticket records."
                    className="mt-4 border-0 py-8"
                  />
                ) : (
                  <DistributionChart
                    buckets={metrics.priority_distribution}
                    total={metrics.total_tickets}
                    colorMap={PRIORITY_BAR_COLORS}
                  />
                )}
              </div>
            </section>

            {/* Attention Queue & Recent Activity Row */}
            <section className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              <div className="rounded-lg border border-border bg-card p-5">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <h2 className="text-sm font-semibold text-foreground">
                    Active High &amp; Urgent Queue
                  </h2>
                  <Link
                    href="/tickets"
                    className="inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:underline"
                  >
                    Open queue
                    <ArrowRight className="size-3" aria-hidden="true" />
                  </Link>
                </div>

                {metrics.attention_tickets.length === 0 ? (
                  <EmptyState
                    icon={CheckCircle2}
                    title="No active escalations"
                    description="There are no open or in-progress urgent/high-priority tickets in the selected period."
                    className="mt-4 border-0 py-8"
                  />
                ) : (
                  <ul className="mt-3 divide-y divide-border">
                    {metrics.attention_tickets.map((t) => (
                      <li key={t.id} className="py-2.5 first:pt-1 last:pb-0">
                        <Link
                          href={`/tickets?ticket=${encodeURIComponent(t.id)}`}
                          className="group flex items-start justify-between gap-3 rounded-md p-1.5 -mx-1.5 transition-colors hover:bg-muted/60"
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-xs font-semibold text-[#4F46E5]">
                                {t.ticket_key}
                              </span>
                              <TicketPriorityBadge priority={t.priority} />
                            </div>
                            <p className="mt-1 truncate text-sm font-medium text-foreground group-hover:text-[#4F46E5]">
                              {t.title}
                            </p>
                            <p className="mt-0.5 text-xs text-muted-foreground">
                              {t.requester_name} ·{" "}
                              {t.assignee_name ?? "Unassigned"}
                            </p>
                          </div>
                          <TicketStatusBadge status={t.status} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-lg border border-border bg-card p-5">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <div className="flex items-center gap-2">
                    <Clock
                      className="size-4 text-muted-foreground"
                      aria-hidden="true"
                    />
                    <h2 className="text-sm font-semibold text-foreground">
                      Recent Ticket Activity
                    </h2>
                  </div>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    Latest {metrics.recent_tickets.length}
                  </span>
                </div>

                {metrics.recent_tickets.length === 0 ? (
                  <EmptyState
                    icon={Clock}
                    title="No recent activity"
                    description="Recently created or updated support tickets will appear here."
                    className="mt-4 border-0 py-8"
                  />
                ) : (
                  <ul className="mt-3 divide-y divide-border">
                    {metrics.recent_tickets.map((t) => (
                      <li key={t.id} className="py-2.5 first:pt-1 last:pb-0">
                        <Link
                          href={`/tickets?ticket=${encodeURIComponent(t.id)}`}
                          className="group flex items-start justify-between gap-3 rounded-md p-1.5 -mx-1.5 transition-colors hover:bg-muted/60"
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-xs font-semibold text-[#4F46E5]">
                                {t.ticket_key}
                              </span>
                              <span className="font-mono text-[11px] text-muted-foreground">
                                Updated {formatShortDate(t.updated_at)}
                              </span>
                            </div>
                            <p className="mt-1 truncate text-sm font-medium text-foreground group-hover:text-[#4F46E5]">
                              {t.title}
                            </p>
                            <p className="mt-0.5 text-xs text-muted-foreground">
                              Owner: {t.assignee_name ?? "Unassigned"}
                            </p>
                          </div>
                          <TicketStatusBadge status={t.status} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>

            {/* Agent Workload & Knowledge Base Summary */}
            <section className="rounded-lg border border-border bg-card p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <Users
                    className="size-4 text-[#4F46E5]"
                    aria-hidden="true"
                  />
                  <h2 className="text-sm font-semibold text-foreground">
                    Team Workload Distribution
                  </h2>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-background px-2.5 py-1 font-mono text-[11px] text-muted-foreground">
                  <BookOpen className="size-3 text-[#4F46E5]" aria-hidden="true" />
                  Indexed Knowledge Docs:{" "}
                  <strong className="text-foreground">
                    {metrics.indexed_documents}
                  </strong>
                </span>
              </div>

              {metrics.agent_workload.length === 0 ? (
                <EmptyState
                  icon={Users}
                  title="No workload data available"
                  description="Assignee ticket distribution is calculated automatically when tickets exist in SQLite."
                  className="mt-4 border-0 py-8"
                />
              ) : (
                <div className="mt-3 overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-background/70 hover:bg-background/70">
                        <TableHead>Assignee</TableHead>
                        <TableHead className="text-right">Open</TableHead>
                        <TableHead className="text-right">In Progress</TableHead>
                        <TableHead className="text-right">Resolved</TableHead>
                        <TableHead className="text-right">Closed</TableHead>
                        <TableHead className="text-right">Total</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {metrics.agent_workload.map((row) => (
                        <TableRow key={row.assignee_id ?? "unassigned"}>
                          <TableCell className="font-medium text-foreground">
                            {row.assignee_name}
                          </TableCell>
                          <TableCell className="text-right font-mono text-xs tabular-nums">
                            {row.open_count}
                          </TableCell>
                          <TableCell className="text-right font-mono text-xs tabular-nums">
                            {row.in_progress_count}
                          </TableCell>
                          <TableCell className="text-right font-mono text-xs tabular-nums">
                            {row.resolved_count}
                          </TableCell>
                          <TableCell className="text-right font-mono text-xs tabular-nums">
                            {row.closed_count}
                          </TableCell>
                          <TableCell className="text-right font-mono text-xs font-semibold text-foreground tabular-nums">
                            {row.total_count}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </section>
          </>
        ) : null}
      </div>
    </div>
  );
}
