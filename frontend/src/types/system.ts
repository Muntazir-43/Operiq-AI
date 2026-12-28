export interface SystemStatus {
  app_name: string;
  version: string;
  environment: string;
  llm_configured: boolean;
  llm_model: string;
  embedding_model: string;
  agent_enabled?: boolean;
}

export interface ReadinessStatus {
  status: "ok" | "degraded";
  checks: {
    sqlite: "ok" | "error";
    chroma: "ok" | "error";
  };
}

export interface ApiErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    request_id?: string;
    details?: unknown;
  };
}
