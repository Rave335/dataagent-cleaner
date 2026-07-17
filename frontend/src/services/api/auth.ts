import { http, unwrapData } from "@/services/http";
import type { AuthSessionListResponse, AuthTokenPayload } from "@/types/api";

export function login(username: string, password: string, role = "admin"): Promise<AuthTokenPayload> {
  return unwrapData(
    http.post("/auth/token", {
      username,
      password,
      role
    })
  );
}

export function logout(refreshToken?: string | null): Promise<{ logged_out: boolean }> {
  return unwrapData(
    http.post("/auth/logout", {
      refresh_token: refreshToken
    })
  );
}

export function listAuthSessions(): Promise<AuthSessionListResponse> {
  return unwrapData(http.get("/auth/sessions"));
}

export function revokeAuthSession(sessionId: string): Promise<{ revoked: boolean; session_id: string }> {
  return unwrapData(http.delete(`/auth/sessions/${encodeURIComponent(sessionId)}`));
}
