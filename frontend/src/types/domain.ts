export type UserRole = "employee" | "support_agent" | "manager" | "admin";

export interface Citation {
  index: number;
  document_id: string;
  document_title: string;
  page_or_section: string | null;
  snippet: string;
}

export interface AgentTicketReference {
  index: number;
  ticket_id: string;
  ticket_key: string;
  title: string;
}

export interface AgentReply {
  answer: string;
  citations: Citation[];
  ticket_references: AgentTicketReference[];
  abstained: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations_json?: Citation[] | null;
  citations?: Citation[];
  abstained?: boolean;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ChatMessage[];
}

export interface SendMessageResponse {
  conversation: ConversationSummary;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  retrieved_count: number;
  model_used?: string | null;
}

export type DocumentStatus =
  | "pending"
  | "processing"
  | "indexed"
  | "failed"
  | "deleting"
  | "delete_failed";

export interface DocumentRecord {
  id: string;
  title: string;
  original_filename: string;
  file_type: "pdf" | "docx" | "txt";
  file_size_bytes: number;
  allowed_roles: UserRole[];
  status: DocumentStatus;
  chunk_count: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export type TicketStatus = "open" | "in_progress" | "resolved" | "closed";
export type TicketPriority = "low" | "medium" | "high" | "urgent";
export type TicketCategory =
  | "it_access"
  | "hr_payroll"
  | "billing"
  | "bug"
  | "general";

export interface TicketAssigneeOption {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
}

export interface TicketRecord {
  id: string;
  ticket_key: string;
  title: string;
  description: string;
  status: TicketStatus;
  priority: TicketPriority;
  category: TicketCategory;
  requester_name: string;
  assignee_id: string | null;
  assignee_name?: string | null;
  assignee_email?: string | null;
  ai_summary?: string | null;
  created_at: string;
  updated_at: string;
}

export interface TicketListResponse {
  items: TicketRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface TicketCreatePayload {
  title: string;
  description: string;
  priority: TicketPriority;
  category: TicketCategory;
  requester_name: string;
  assignee_id?: string | null;
}

export interface TicketUpdatePayload {
  title?: string;
  description?: string;
  status?: TicketStatus;
  priority?: TicketPriority;
  category?: TicketCategory;
  assignee_id?: string | null;
}

export interface TicketSummaryResponse {
  ticket: TicketRecord;
  model_used?: string | null;
}

export interface TicketQuestionResponse {
  ticket_id: string;
  ticket_key: string;
  answer: string;
  model_used?: string | null;
}

export interface DistributionBucket {
  key: string;
  label: string;
  count: number;
}

export interface AgentWorkloadItem {
  assignee_id: string | null;
  assignee_name: string;
  assignee_role: UserRole | null;
  open_count: number;
  in_progress_count: number;
  resolved_count: number;
  closed_count: number;
  total_count: number;
}

export interface OverviewMetrics {
  total_tickets: number;
  open_tickets: number;
  in_progress_tickets: number;
  resolved_tickets: number;
  closed_tickets: number;
  high_priority_tickets: number;
  urgent_tickets: number;
  unassigned_tickets: number;
  indexed_documents: number;
  range_days: number | null;
  status_distribution: DistributionBucket[];
  priority_distribution: DistributionBucket[];
  agent_workload: AgentWorkloadItem[];
  attention_tickets: TicketRecord[];
  recent_tickets: TicketRecord[];
}
