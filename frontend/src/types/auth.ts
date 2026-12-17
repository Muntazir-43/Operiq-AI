import type { UserRole } from "@/types/domain";

export interface AuthenticatedUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  allowed_modules: string[];
  created_at: string;
}

export interface AuthSessionResponse {
  user: AuthenticatedUser;
}

export interface CsrfTokenResponse {
  csrf_token: string;
}

export interface LogoutResponse {
  status: string;
}
