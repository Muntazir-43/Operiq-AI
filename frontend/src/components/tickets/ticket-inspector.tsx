"use client";

import { useState } from "react";
import {
  CalendarClock,
  Check,
  Loader2,
  Send,
  Sparkles,
  Tag,
  User as UserIcon,
} from "lucide-react";
import { toast } from "sonner";
import {
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import {
  ApiClientError,
  askSupportTicketQuestion,
  summarizeSupportTicket,
  updateSupportTicket,
} from "@/lib/api";
import type {
  TicketAssigneeOption,
  TicketCategory,
  TicketPriority,
  TicketRecord,
  TicketStatus,
  TicketUpdatePayload,
  UserRole,
} from "@/types/domain";

const STATUS_LABELS: Record<TicketStatus, string> = {
  open: "Open",
  in_progress: "In Progress",
  resolved: "Resolved",
  closed: "Closed",
};

const PRIORITY_LABELS: Record<TicketPriority, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  urgent: "Urgent",
};

const CATEGORY_LABELS: Record<TicketCategory, string> = {
  it_access: "IT & Access",
  hr_payroll: "HR & Payroll",
  billing: "Billing",
  bug: "Software Bug",
  general: "General",
};

function formatDateTime(iso: string): string {
  try {
    return new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

interface TicketInspectorProps {
  ticket: TicketRecord;
  assignees: TicketAssigneeOption[];
  currentUserId: string;
  currentUserRole: UserRole;
  onUpdated: (ticket: TicketRecord) => void;
}

export function TicketInspector({
  ticket,
  assignees,
  currentUserId,
  currentUserRole,
  onUpdated,
}: TicketInspectorProps) {
  const { refreshSession } = useAuth();
  const [status, setStatus] = useState<TicketStatus>(ticket.status);
  const [priority, setPriority] = useState<TicketPriority>(ticket.priority);
  const [assigneeId, setAssigneeId] = useState<string>(
    ticket.assignee_id ?? "unassigned"
  );
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [summarizing, setSummarizing] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [qaResult, setQaResult] = useState<{
    question: string;
    answer: string;
  } | null>(null);
  const [qaError, setQaError] = useState<string | null>(null);

  const canAssignAnyone =
    currentUserRole === "manager" || currentUserRole === "admin";
  const isAssignedToOther =
    ticket.assignee_id !== null && ticket.assignee_id !== currentUserId;
  const assigneeLockedForAgent = !canAssignAnyone && isAssignedToOther;

  const initialAssigneeKey = ticket.assignee_id ?? "unassigned";
  const hasChanges =
    status !== ticket.status ||
    priority !== ticket.priority ||
    assigneeId !== initialAssigneeKey;

  const selectableAssignees = canAssignAnyone
    ? assignees
    : assignees.filter(
        (a) => a.id === currentUserId || a.id === ticket.assignee_id
      );

  const selectedAssigneeLabel =
    assigneeId === "unassigned"
      ? "Unassigned"
      : selectableAssignees.find((a) => a.id === assigneeId)?.full_name ??
        ticket.assignee_name ??
        "Unassigned";

  async function handleSaveChanges() {
    if (!hasChanges || saving) return;

    const payload: TicketUpdatePayload = {};
    if (status !== ticket.status) payload.status = status;
    if (priority !== ticket.priority) payload.priority = priority;
    if (assigneeId !== initialAssigneeKey) {
      payload.assignee_id = assigneeId === "unassigned" ? null : assigneeId;
    }

    setSaving(true);
    setSaveError(null);
    try {
      const updated = await updateSupportTicket(ticket.id, payload);
      toast.success(`Updated ${updated.ticket_key}`);
      onUpdated(updated);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        toast.error("Your session expired. Please sign in again.");
        await refreshSession();
        return;
      }
      setSaveError(
        err instanceof ApiClientError
          ? err.message
          : "Could not save ticket updates."
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleSummarize() {
    if (summarizing) return;
    setSummarizing(true);
    setSummaryError(null);
    try {
      const res = await summarizeSupportTicket(ticket.id);
      toast.success(`AI summary saved for ${res.ticket.ticket_key}`);
      onUpdated(res.ticket);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        toast.error("Your session expired. Please sign in again.");
        await refreshSession();
        return;
      }
      setSummaryError(
        err instanceof ApiClientError
          ? err.message
          : "Unable to generate AI ticket summary."
      );
    } finally {
      setSummarizing(false);
    }
  }

  async function handleAskQuestion(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleaned = question.trim();
    if (!cleaned || asking) return;

    setAsking(true);
    setQaError(null);
    try {
      const res = await askSupportTicketQuestion(ticket.id, cleaned);
      setQaResult({ question: cleaned, answer: res.answer });
      setQuestion("");
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        toast.error("Your session expired. Please sign in again.");
        await refreshSession();
        return;
      }
      setQaError(
        err instanceof ApiClientError
          ? err.message
          : "Unable to answer question for this ticket."
      );
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="flex flex-col space-y-4">
      {/* Header & Metadata */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="rounded border border-[#4F46E5]/30 bg-[#EEF2FF] px-2 py-0.5 font-mono text-xs font-semibold text-[#4F46E5]">
              {ticket.ticket_key}
            </span>
            <TicketPriorityBadge priority={ticket.priority} />
            <TicketStatusBadge status={ticket.status} />
          </div>
        </div>

        <h3 className="text-sm font-semibold leading-snug text-foreground">
          {ticket.title}
        </h3>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <UserIcon className="size-3.5" aria-hidden="true" />
            {ticket.requester_name}
          </span>
          <span className="inline-flex items-center gap-1">
            <Tag className="size-3.5" aria-hidden="true" />
            {CATEGORY_LABELS[ticket.category] ?? ticket.category}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <CalendarClock className="size-3" aria-hidden="true" />
            Created {formatDateTime(ticket.created_at)}
          </span>
          <span>Updated {formatDateTime(ticket.updated_at)}</span>
        </div>
      </div>

      {/* Description */}
      <div className="rounded-md border border-border bg-background/70 p-3.5">
        <p className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
          Description
        </p>
        <p className="mt-1.5 text-sm leading-relaxed whitespace-pre-wrap text-foreground">
          {ticket.description}
        </p>
      </div>

      <Separator />

      {/* Lifecycle Controls */}
      <div className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <Label htmlFor="inspector-status" className="text-xs">
              Status
            </Label>
            <Select
              value={status}
              onValueChange={(v) => {
                setStatus((v as TicketStatus) ?? ticket.status);
                setSaveError(null);
              }}
              disabled={saving}
            >
              <SelectTrigger id="inspector-status" className="h-9 w-full bg-card">
                <SelectValue>{STATUS_LABELS[status]}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="open">Open</SelectItem>
                <SelectItem value="in_progress">In Progress</SelectItem>
                <SelectItem value="resolved">Resolved</SelectItem>
                <SelectItem value="closed">Closed</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="inspector-priority" className="text-xs">
              Priority
            </Label>
            <Select
              value={priority}
              onValueChange={(v) => {
                setPriority((v as TicketPriority) ?? ticket.priority);
                setSaveError(null);
              }}
              disabled={saving}
            >
              <SelectTrigger
                id="inspector-priority"
                className="h-9 w-full bg-card"
              >
                <SelectValue>{PRIORITY_LABELS[priority]}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="low">Low</SelectItem>
                <SelectItem value="medium">Medium</SelectItem>
                <SelectItem value="high">High</SelectItem>
                <SelectItem value="urgent">Urgent</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <div className="space-y-1">
          <Label htmlFor="inspector-assignee" className="text-xs">
            Assignee
          </Label>
          <Select
            value={assigneeId}
            onValueChange={(v) => {
              setAssigneeId(v ?? "unassigned");
              setSaveError(null);
            }}
            disabled={saving || assigneeLockedForAgent}
          >
            <SelectTrigger
              id="inspector-assignee"
              className="h-9 w-full bg-card"
            >
              <SelectValue>{selectedAssigneeLabel}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="unassigned">Unassigned</SelectItem>
              {selectableAssignees.map((staff) => (
                <SelectItem key={staff.id} value={staff.id}>
                  {staff.full_name}
                  {staff.id === currentUserId ? " (Me)" : ""}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {assigneeLockedForAgent && (
            <p className="text-[11px] text-muted-foreground">
              Assigned to another team member. Managers or administrators can
              reassign this ticket.
            </p>
          )}
        </div>

        {saveError && (
          <p
            role="alert"
            className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
          >
            {saveError}
          </p>
        )}

        <Button
          type="button"
          size="sm"
          disabled={!hasChanges || saving}
          onClick={() => void handleSaveChanges()}
          className="w-full gap-1.5 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
        >
          {saving ? (
            <>
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
              Saving Changes...
            </>
          ) : (
            <>
              <Check className="size-3.5" aria-hidden="true" />
              Save Changes
            </>
          )}
        </Button>
      </div>

      <Separator />

      {/* AI Ticket Summary */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <Sparkles className="size-3.5 text-[#4F46E5]" aria-hidden="true" />
            <h4 className="text-xs font-semibold text-foreground">
              AI Ticket Summary
            </h4>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={summarizing}
            onClick={() => void handleSummarize()}
            className="h-7 gap-1.5 px-2.5 text-xs"
          >
            {summarizing ? (
              <>
                <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                Summarizing...
              </>
            ) : (
              <>
                <Sparkles className="size-3 text-[#4F46E5]" aria-hidden="true" />
                {ticket.ai_summary ? "Regenerate" : "Generate Summary"}
              </>
            )}
          </Button>
        </div>

        {summaryError && (
          <p
            role="alert"
            className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
          >
            {summaryError}
          </p>
        )}

        {ticket.ai_summary ? (
          <div
            aria-live="polite"
            className="rounded-md border border-[#4F46E5]/20 bg-[#EEF2FF]/45 p-3 text-xs leading-relaxed text-foreground"
          >
            {ticket.ai_summary}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">
            No AI summary generated yet. Click{" "}
            <span className="font-medium text-foreground">Generate Summary</span>{" "}
            to summarize this ticket&apos;s issue, priority, and next step.
          </p>
        )}
      </div>

      <Separator />

      {/* Contextual Ticket Q&A */}
      <div className="space-y-2.5">
        <h4 className="text-xs font-semibold text-foreground">
          Ask AI About {ticket.ticket_key}
        </h4>
        <form onSubmit={handleAskQuestion} className="flex items-center gap-2">
          <Input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g., Who is impacted and what is blocking them?"
            aria-label={`Ask a question about ticket ${ticket.ticket_key}`}
            disabled={asking}
            className="h-8 bg-card text-xs"
          />
          <Button
            type="submit"
            size="sm"
            variant="outline"
            disabled={!question.trim() || asking}
            aria-label="Send ticket question"
            className="h-8 shrink-0 px-2.5"
          >
            {asking ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="size-3.5" aria-hidden="true" />
            )}
          </Button>
        </form>

        {qaError && (
          <p
            role="alert"
            className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
          >
            {qaError}
          </p>
        )}

        {qaResult && (
          <div
            aria-live="polite"
            className="space-y-1.5 rounded-md border border-border bg-background p-3 text-xs"
          >
            <p className="font-medium text-muted-foreground">
              Q: {qaResult.question}
            </p>
            <p className="leading-relaxed text-foreground">{qaResult.answer}</p>
          </div>
        )}
      </div>
    </div>
  );
}
