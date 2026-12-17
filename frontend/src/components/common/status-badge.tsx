import { cn } from "@/lib/utils";
import type {
  DocumentStatus,
  TicketPriority,
  TicketStatus,
  UserRole,
} from "@/types/domain";

const DOCUMENT_STATUS_STYLES: Record<
  DocumentStatus,
  { label: string; className: string }
> = {
  pending: {
    label: "Pending",
    className: "border-slate-200 bg-slate-50 text-slate-700",
  },
  processing: {
    label: "Indexing",
    className: "border-indigo-200 bg-indigo-50 text-indigo-700",
  },
  indexed: {
    label: "Indexed",
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
  },
  failed: {
    label: "Failed",
    className: "border-red-200 bg-red-50 text-red-700",
  },
  deleting: {
    label: "Deleting",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  delete_failed: {
    label: "Delete Failed",
    className: "border-red-200 bg-red-50 text-red-700",
  },
};

const TICKET_STATUS_STYLES: Record<
  TicketStatus,
  { label: string; className: string }
> = {
  open: {
    label: "Open",
    className: "border-indigo-200 bg-indigo-50 text-indigo-700",
  },
  in_progress: {
    label: "In Progress",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  resolved: {
    label: "Resolved",
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
  },
  closed: {
    label: "Closed",
    className: "border-slate-200 bg-slate-100 text-slate-600",
  },
};

const TICKET_PRIORITY_STYLES: Record<
  TicketPriority,
  { label: string; className: string }
> = {
  low: {
    label: "Low",
    className: "border-slate-200 bg-slate-50 text-slate-600",
  },
  medium: {
    label: "Medium",
    className: "border-sky-200 bg-sky-50 text-sky-700",
  },
  high: {
    label: "High",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  urgent: {
    label: "Urgent",
    className: "border-red-200 bg-red-50 text-red-700",
  },
};

const ROLE_STYLES: Record<UserRole, { label: string; className: string }> = {
  employee: {
    label: "Employee",
    className: "border-slate-200 bg-slate-50 text-slate-700",
  },
  support_agent: {
    label: "Support Agent",
    className: "border-sky-200 bg-sky-50 text-sky-700",
  },
  manager: {
    label: "Manager",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  admin: {
    label: "Administrator",
    className: "border-indigo-200 bg-indigo-50 text-indigo-700",
  },
};

function Pill({
  label,
  className,
}: {
  label: string;
  className: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium whitespace-nowrap",
        className
      )}
    >
      {label}
    </span>
  );
}

export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const cfg = DOCUMENT_STATUS_STYLES[status];
  return <Pill label={cfg.label} className={cfg.className} />;
}

export function TicketStatusBadge({ status }: { status: TicketStatus }) {
  const cfg = TICKET_STATUS_STYLES[status];
  return <Pill label={cfg.label} className={cfg.className} />;
}

export function TicketPriorityBadge({ priority }: { priority: TicketPriority }) {
  const cfg = TICKET_PRIORITY_STYLES[priority];
  return <Pill label={cfg.label} className={cfg.className} />;
}

export function RoleBadge({ role }: { role: UserRole }) {
  const cfg = ROLE_STYLES[role];
  return <Pill label={cfg.label} className={cfg.className} />;
}
