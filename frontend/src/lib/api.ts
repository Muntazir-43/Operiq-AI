import type {
  AuthSessionResponse,
  CsrfTokenResponse,
  LogoutResponse,
} from "@/types/auth";
import type {
  AgentReply,
  ConversationDetail,
  ConversationSummary,
  DocumentRecord,
  OverviewMetrics,
  SendMessageResponse,
  TicketAssigneeOption,
  TicketCreatePayload,
  TicketListResponse,
  TicketQuestionResponse,
  TicketRecord,
  TicketSummaryResponse,
  TicketUpdatePayload,
} from "@/types/domain";
import type { ApiErrorEnvelope, ReadinessStatus, SystemStatus } from "@/types/system";

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly requestId?: string;

  constructor(message: string, status: number, code = "api_error", requestId?: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();

  if (!(init.body instanceof FormData) && !headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrfToken = getCookie("nexus_csrf_token");
    if (csrfToken && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrfToken);
    }
  }

  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    let code = "http_error";
    let requestId: string | undefined;

    try {
      const data = (await response.json()) as ApiErrorEnvelope;
      if (data.error?.message) message = data.error.message;
      if (data.error?.code) code = data.error.code;
      requestId = data.error?.request_id;
    } catch {
      // Non-JSON error response
    }

    throw new ApiClientError(message, response.status, code, requestId);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function fetchSystemStatus(): Promise<SystemStatus> {
  return apiRequest<SystemStatus>("/api/v1/system/status", { cache: "no-store" });
}

export function queryAgent(question: string, signal: AbortSignal): Promise<AgentReply> {
  return apiRequest<AgentReply>("/api/v1/agent/query", {
    method: "POST",
    body: JSON.stringify({ question }),
    cache: "no-store",
    signal,
  });
}

export function fetchReadiness(): Promise<ReadinessStatus> {
  return apiRequest<ReadinessStatus>("/health/ready");
}

export function fetchCsrfToken(): Promise<CsrfTokenResponse> {
  return apiRequest<CsrfTokenResponse>("/api/v1/auth/csrf");
}

export function fetchCurrentUser(): Promise<AuthSessionResponse> {
  return apiRequest<AuthSessionResponse>("/api/v1/auth/me");
}

export async function loginWithCredentials(
  email: string,
  password: string
): Promise<AuthSessionResponse> {
  const { csrf_token } = await fetchCsrfToken();
  return apiRequest<AuthSessionResponse>("/api/v1/auth/login", {
    method: "POST",
    headers: { "X-CSRF-Token": csrf_token },
    body: JSON.stringify({ email, password }),
  });
}

export function logoutSession(): Promise<LogoutResponse> {
  return apiRequest<LogoutResponse>("/api/v1/auth/logout", {
    method: "POST",
  });
}

export interface DocumentListResponse {
  items: DocumentRecord[];
  total: number;
}

export function fetchDocuments(params?: {
  q?: string;
  file_type?: string;
  status?: string;
}): Promise<DocumentListResponse> {
  const query = new URLSearchParams();
  if (params?.q?.trim()) query.set("q", params.q.trim());
  if (params?.file_type && params.file_type !== "all") {
    query.set("file_type", params.file_type);
  }
  if (params?.status && params.status !== "all") {
    query.set("status", params.status);
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<DocumentListResponse>(`/api/v1/documents${suffix}`);
}

export function uploadKnowledgeDocument(
  formData: FormData
): Promise<DocumentRecord> {
  return apiRequest<DocumentRecord>("/api/v1/documents", {
    method: "POST",
    body: formData,
  });
}

export function deleteKnowledgeDocument(documentId: string): Promise<void> {
  return apiRequest<void>(`/api/v1/documents/${documentId}`, {
    method: "DELETE",
  });
}

export interface ConversationListResponse {
  items: ConversationSummary[];
  total: number;
}

export function fetchConversations(): Promise<ConversationListResponse> {
  return apiRequest<ConversationListResponse>("/api/v1/conversations");
}

export function fetchConversationDetail(
  conversationId: string
): Promise<ConversationDetail> {
  return apiRequest<ConversationDetail>(`/api/v1/conversations/${conversationId}`, {
    cache: "no-store",
  });
}

export function startConversationWithMessage(
  content: string
): Promise<SendMessageResponse> {
  return apiRequest<SendMessageResponse>("/api/v1/conversations/start", {
    method: "POST",
    body: JSON.stringify({ content }),
  });
}

export function sendConversationMessage(
  conversationId: string,
  content: string
): Promise<SendMessageResponse> {
  return apiRequest<SendMessageResponse>(
    `/api/v1/conversations/${conversationId}/messages`,
    {
      method: "POST",
      body: JSON.stringify({ content }),
    }
  );
}

export function deleteConversationById(conversationId: string): Promise<void> {
  return apiRequest<void>(`/api/v1/conversations/${conversationId}`, {
    method: "DELETE",
  });
}

export function fetchTickets(params?: {
  q?: string;
  status?: string;
  priority?: string;
  category?: string;
  assignee_id?: string;
  limit?: number;
  offset?: number;
}): Promise<TicketListResponse> {
  const query = new URLSearchParams();
  if (params?.q?.trim()) query.set("q", params.q.trim());
  if (params?.status && params.status !== "all") query.set("status", params.status);
  if (params?.priority && params.priority !== "all") {
    query.set("priority", params.priority);
  }
  if (params?.category && params.category !== "all") {
    query.set("category", params.category);
  }
  if (params?.assignee_id && params.assignee_id !== "all") {
    query.set("assignee_id", params.assignee_id);
  }
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  if (params?.offset !== undefined) query.set("offset", String(params.offset));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<TicketListResponse>(`/api/v1/tickets${suffix}`);
}

export function fetchTicketAssignees(): Promise<TicketAssigneeOption[]> {
  return apiRequest<TicketAssigneeOption[]>("/api/v1/tickets/assignees");
}

export function fetchTicketDetail(ticketId: string): Promise<TicketRecord> {
  return apiRequest<TicketRecord>(`/api/v1/tickets/${ticketId}`);
}

export function createSupportTicket(
  payload: TicketCreatePayload
): Promise<TicketRecord> {
  return apiRequest<TicketRecord>("/api/v1/tickets", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateSupportTicket(
  ticketId: string,
  payload: TicketUpdatePayload
): Promise<TicketRecord> {
  return apiRequest<TicketRecord>(`/api/v1/tickets/${ticketId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function summarizeSupportTicket(
  ticketId: string
): Promise<TicketSummaryResponse> {
  return apiRequest<TicketSummaryResponse>(`/api/v1/tickets/${ticketId}/summarize`, {
    method: "POST",
  });
}

export function askSupportTicketQuestion(
  ticketId: string,
  question: string
): Promise<TicketQuestionResponse> {
  return apiRequest<TicketQuestionResponse>(`/api/v1/tickets/${ticketId}/ask`, {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

export function fetchOverviewMetrics(params?: {
  days?: number | null;
}): Promise<OverviewMetrics> {
  const query = new URLSearchParams();
  if (params?.days !== undefined && params.days !== null) {
    query.set("days", String(params.days));
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<OverviewMetrics>(`/api/v1/overview/metrics${suffix}`);
}
