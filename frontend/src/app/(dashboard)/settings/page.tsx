"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Server, ShieldCheck, UserCircle2 } from "lucide-react";
import { ErrorState } from "@/components/common/error-state";
import { PageHeader } from "@/components/common/page-header";
import { RoleBadge } from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiClientError, fetchReadiness, fetchSystemStatus } from "@/lib/api";
import { ROLE_DEFINITIONS } from "@/lib/roles";
import type { ReadinessStatus, SystemStatus } from "@/types/system";
import { cn } from "@/lib/utils";

export default function SettingsPage() {
  const { user } = useAuth();

  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [readiness, setReadiness] = useState<ReadinessStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const handleRefresh = useCallback(() => {
    setLoading(true);
    setError(null);
    setRefreshTick((n) => n + 1);
  }, []);

  useEffect(() => {
    let active = true;
    async function fetchStatus() {
      try {
        const [sysRes, readyRes] = await Promise.all([
          fetchSystemStatus(),
          fetchReadiness(),
        ]);
        if (!active) return;
        setSystem(sysRes);
        setReadiness(readyRes);
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiClientError
            ? err.message
            : "Unable to reach the Operiq AI backend API."
        );
      } finally {
        if (active) setLoading(false);
      }
    }
    void fetchStatus();
    return () => {
      active = false;
    };
  }, [refreshTick]);

  if (!user) return null;

  const roleDef = ROLE_DEFINITIONS[user.role];

  return (
    <div className="flex flex-1 flex-col">
      <PageHeader
        title="Settings"
        description="Review your authenticated account profile, role permissions, and backend service status."
      />

      <div className="mx-auto w-full max-w-4xl space-y-6 p-4 sm:p-6">
        {/* Authenticated Account Profile */}
        <section className="rounded-lg border border-border bg-card p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-4">
            <div className="flex items-center gap-2">
              <UserCircle2 className="size-4 text-[#4F46E5]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-foreground">
                Account &amp; Role Permissions
              </h2>
            </div>
            <RoleBadge role={user.role} />
          </div>

          <dl className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-border bg-background p-3.5">
              <dt className="text-xs text-muted-foreground">Full Name</dt>
              <dd className="mt-1 text-sm font-medium text-foreground">
                {user.full_name}
              </dd>
            </div>
            <div className="rounded-lg border border-border bg-background p-3.5">
              <dt className="text-xs text-muted-foreground">Work Email</dt>
              <dd className="mt-1 font-mono text-sm text-foreground">
                {user.email}
              </dd>
            </div>
          </dl>

          <div className="mt-4 rounded-lg border border-border bg-background p-4">
            <div className="flex items-center gap-1.5 text-xs font-medium text-foreground">
              <ShieldCheck className="size-3.5 text-[#4F46E5]" aria-hidden="true" />
              <span>Authorized capabilities for {roleDef.label}</span>
            </div>
            <ul className="mt-2 space-y-1.5 text-xs text-muted-foreground">
              {roleDef.permissionsSummary.map((line) => (
                <li key={line} className="flex items-start gap-2">
                  <span
                    className="mt-1.5 size-1.5 shrink-0 rounded-full bg-[#4F46E5]"
                    aria-hidden="true"
                  />
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Live Backend System Connectivity */}
        <section className="rounded-lg border border-border bg-card p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-4">
            <div className="flex items-center gap-2">
              <Server className="size-4 text-[#4F46E5]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-foreground">
                Backend Service Status
              </h2>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleRefresh}
              disabled={loading}
              className="gap-1.5"
            >
              <RefreshCw
                className={cn("size-3.5", loading && "animate-spin")}
                aria-hidden="true"
              />
              Refresh
            </Button>
          </div>

          <div className="mt-4">
            {loading && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {Array.from({ length: 4 }).map((_, idx) => (
                  <div
                    key={idx}
                    className="space-y-2 rounded-lg border border-border bg-background p-3.5"
                  >
                    <Skeleton className="h-3 w-24" />
                    <Skeleton className="h-4 w-36" />
                  </div>
                ))}
              </div>
            )}

            {!loading && error && (
              <ErrorState
                title="Backend API unreachable"
                message={error}
                onRetry={handleRefresh}
              />
            )}

            {!loading && system && readiness && (
              <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-border bg-background p-3.5">
                  <dt className="text-xs text-muted-foreground">API Service</dt>
                  <dd className="mt-1 font-mono text-sm text-foreground">
                    {system.app_name} v{system.version} ({system.environment})
                  </dd>
                </div>
                <div className="rounded-lg border border-border bg-background p-3.5">
                  <dt className="text-xs text-muted-foreground">
                    SQLite &amp; ChromaDB Readiness
                  </dt>
                  <dd className="mt-1 font-mono text-sm text-emerald-700">
                    sqlite: {readiness.checks.sqlite} · chroma:{" "}
                    {readiness.checks.chroma}
                  </dd>
                </div>
                <div className="rounded-lg border border-border bg-background p-3.5">
                  <dt className="text-xs text-muted-foreground">
                    Configured LLM Model
                  </dt>
                  <dd className="mt-1 font-mono text-xs text-foreground">
                    {system.llm_model}{" "}
                    <span className="text-muted-foreground">
                      ({system.llm_configured ? "API key set" : "API key not set"})
                    </span>
                  </dd>
                </div>
                <div className="rounded-lg border border-border bg-background p-3.5">
                  <dt className="text-xs text-muted-foreground">
                    ONNX Embedding Model
                  </dt>
                  <dd className="mt-1 font-mono text-xs text-foreground">
                    {system.embedding_model}
                  </dd>
                </div>
              </dl>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
