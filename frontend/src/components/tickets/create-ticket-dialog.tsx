"use client";

import { useState } from "react";
import { Loader2, Plus } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/components/providers/auth-context";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, createSupportTicket } from "@/lib/api";
import type {
  TicketAssigneeOption,
  TicketCategory,
  TicketPriority,
  TicketRecord,
  UserRole,
} from "@/types/domain";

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

interface CreateTicketDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  assignees: TicketAssigneeOption[];
  currentUserId: string;
  currentUserRole: UserRole;
  onCreated: (ticket: TicketRecord) => void;
}

export function CreateTicketDialog({
  open,
  onOpenChange,
  assignees,
  currentUserId,
  currentUserRole,
  onCreated,
}: CreateTicketDialogProps) {
  const { refreshSession } = useAuth();
  const [title, setTitle] = useState("");
  const [requesterName, setRequesterName] = useState("");
  const [priority, setPriority] = useState<TicketPriority>("medium");
  const [category, setCategory] = useState<TicketCategory>("general");
  const [assigneeId, setAssigneeId] = useState<string>("unassigned");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const canAssignOthers =
    currentUserRole === "manager" || currentUserRole === "admin";

  const availableAssignees = canAssignOthers
    ? assignees
    : assignees.filter((a) => a.id === currentUserId);

  function resetForm() {
    setTitle("");
    setRequesterName("");
    setPriority("medium");
    setCategory("general");
    setAssigneeId("unassigned");
    setDescription("");
    setErrorMsg(null);
  }

  function handleOpenChange(nextOpen: boolean) {
    if (!nextOpen && !submitting) {
      resetForm();
    }
    onOpenChange(nextOpen);
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanedTitle = title.trim();
    const cleanedRequester = requesterName.trim();
    const cleanedDesc = description.trim();

    if (cleanedTitle.length < 3) {
      setErrorMsg("Subject must be at least 3 characters.");
      return;
    }
    if (cleanedRequester.length < 2) {
      setErrorMsg("Requester name must be at least 2 characters.");
      return;
    }
    if (cleanedDesc.length < 5) {
      setErrorMsg("Description must be at least 5 characters.");
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const created = await createSupportTicket({
        title: cleanedTitle,
        requester_name: cleanedRequester,
        priority,
        category,
        description: cleanedDesc,
        assignee_id: assigneeId === "unassigned" ? null : assigneeId,
      });
      toast.success(`Created ticket ${created.ticket_key}`);
      resetForm();
      onOpenChange(false);
      onCreated(created);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        toast.error("Your session expired. Please sign in again.");
        await refreshSession();
        return;
      }
      setErrorMsg(
        err instanceof ApiClientError
          ? err.message
          : "Unable to create support ticket."
      );
    } finally {
      setSubmitting(false);
    }
  }

  const selectedAssigneeLabel =
    assigneeId === "unassigned"
      ? "Unassigned"
      : availableAssignees.find((a) => a.id === assigneeId)?.full_name ??
        "Unassigned";

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>New Support Ticket</DialogTitle>
          <DialogDescription>
            Log a new internal support request in SQLite. Ticket keys are
            generated sequentially.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="ticket-title">Subject</Label>
            <Input
              id="ticket-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., VPN access token reset needed for new laptop"
              maxLength={255}
              required
              disabled={submitting}
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="ticket-requester">Requester</Label>
              <Input
                id="ticket-requester"
                value={requesterName}
                onChange={(e) => setRequesterName(e.target.value)}
                placeholder="e.g., Sara Ahmed"
                maxLength={120}
                required
                disabled={submitting}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ticket-category">Category</Label>
              <Select
                value={category}
                onValueChange={(v) =>
                  setCategory((v as TicketCategory) ?? "general")
                }
                disabled={submitting}
              >
                <SelectTrigger id="ticket-category" className="w-full">
                  <SelectValue>{CATEGORY_LABELS[category]}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="it_access">IT &amp; Access</SelectItem>
                  <SelectItem value="hr_payroll">HR &amp; Payroll</SelectItem>
                  <SelectItem value="billing">Billing</SelectItem>
                  <SelectItem value="bug">Software Bug</SelectItem>
                  <SelectItem value="general">General</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="ticket-priority">Priority</Label>
              <Select
                value={priority}
                onValueChange={(v) =>
                  setPriority((v as TicketPriority) ?? "medium")
                }
                disabled={submitting}
              >
                <SelectTrigger id="ticket-priority" className="w-full">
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

            <div className="space-y-1.5">
              <Label htmlFor="ticket-assignee">Assignee</Label>
              <Select
                value={assigneeId}
                onValueChange={(v) => setAssigneeId(v ?? "unassigned")}
                disabled={submitting}
              >
                <SelectTrigger id="ticket-assignee" className="w-full">
                  <SelectValue>{selectedAssigneeLabel}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="unassigned">Unassigned</SelectItem>
                  {availableAssignees.map((staff) => (
                    <SelectItem key={staff.id} value={staff.id}>
                      {staff.full_name}
                      {staff.id === currentUserId ? " (Me)" : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="ticket-description">Description</Label>
            <Textarea
              id="ticket-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Include key issue details, user impact, and steps already tried..."
              rows={4}
              maxLength={4000}
              required
              disabled={submitting}
            />
          </div>

          {errorMsg && (
            <p
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
            >
              {errorMsg}
            </p>
          )}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => handleOpenChange(false)}
              disabled={submitting}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={submitting}
              className="gap-1.5 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
            >
              {submitting ? (
                <>
                  <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                  Creating...
                </>
              ) : (
                <>
                  <Plus className="size-3.5" aria-hidden="true" />
                  Create Ticket
                </>
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
