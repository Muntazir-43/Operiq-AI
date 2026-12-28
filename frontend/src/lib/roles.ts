import type { UserRole } from "@/types/domain";

export interface RoleDefinition {
  id: UserRole;
  label: string;
  shortLabel: string;
  description: string;
  permissionsSummary: string[];
  demoEmail: string;
}

export interface NavItemConfig {
  id: string;
  label: string;
  href: string;
  allowedRoles: UserRole[];
  description: string;
}

export const ROLE_DEFINITIONS: Record<UserRole, RoleDefinition> = {
  employee: {
    id: "employee",
    label: "Employee",
    shortLabel: "Employee",
    description: "Access company knowledge assistant and personal settings.",
    permissionsSummary: [
      "Ask questions in AI Knowledge Assistant (employee-accessible documents)",
      "Manage personal conversation history",
      "View account details and backend status in Settings",
    ],
    demoEmail: "employee@operiq.example.com",
  },
  support_agent: {
    id: "support_agent",
    label: "Support Agent",
    shortLabel: "Support",
    description: "Access AI Assistant and Support Ticket operations.",
    permissionsSummary: [
      "Ask questions in AI Knowledge Assistant (employee & support documents)",
      "Search, filter, inspect, and update support tickets",
      "Use AI ticket summarization and ticket Q&A",
    ],
    demoEmail: "support@operiq.example.com",
  },
  manager: {
    id: "manager",
    label: "Manager",
    shortLabel: "Manager",
    description: "Access AI Assistant, Support Tickets, and Manager Overview.",
    permissionsSummary: [
      "Ask questions in AI Knowledge Assistant (including manager documents)",
      "Access Support Tickets and AI ticket summaries",
      "View Manager Overview operational metrics",
    ],
    demoEmail: "manager@operiq.example.com",
  },
  admin: {
    id: "admin",
    label: "Administrator",
    shortLabel: "Admin",
    description: "Full access across all Operiq AI workspaces and Knowledge Base.",
    permissionsSummary: [
      "Full access to AI Knowledge Assistant across all document access tiers",
      "Upload, configure role visibility, and delete Knowledge Base documents",
      "Full access to Support Tickets, Manager Overview, and Settings",
    ],
    demoEmail: "admin@operiq.example.com",
  },
};

export const ALL_ROLES: UserRole[] = ["employee", "support_agent", "manager", "admin"];

export const NAV_ITEMS: NavItemConfig[] = [
  {
    id: "assistant",
    label: "AI Assistant",
    href: "/",
    allowedRoles: ["employee", "support_agent", "manager", "admin"],
    description: "Ask questions across authorized organizational documents",
  },
  {
    id: "knowledge-base",
    label: "Knowledge Base",
    href: "/knowledge-base",
    allowedRoles: ["admin"],
    description: "Upload, manage role visibility, and monitor indexed documents",
  },
  {
    id: "tickets",
    label: "Support Tickets",
    href: "/tickets",
    allowedRoles: ["support_agent", "manager", "admin"],
    description: "Review support tickets, update status, and generate AI summaries",
  },
  {
    id: "overview",
    label: "Manager Overview",
    href: "/overview",
    allowedRoles: ["manager", "admin"],
    description: "Operational metrics calculated from live ticket records",
  },
  {
    id: "settings",
    label: "Settings",
    href: "/settings",
    allowedRoles: ["employee", "support_agent", "manager", "admin"],
    description: "Account details, role permissions, and system connectivity",
  },
];

export function getNavItemsForRole(role: UserRole): NavItemConfig[] {
  return NAV_ITEMS.filter((item) => item.allowedRoles.includes(role));
}

export function canAccessRoute(role: UserRole, pathname: string): boolean {
  const normalized = pathname === "/" ? "/" : pathname.replace(/\/+$/, "");
  const matched = NAV_ITEMS.find((item) =>
    item.href === "/" ? normalized === "/" : normalized.startsWith(item.href)
  );
  if (!matched) return true;
  return matched.allowedRoles.includes(role);
}
