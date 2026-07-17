import { http, unwrapData } from "@/services/http";
import type {
  ApiAuditLogRead,
  ApiAuditLogSummary,
  PageResponse,
  PermissionCatalogRead,
  RoleRead,
  RolePermissionUpdateRequest,
  RolePermissionUpdateResponse,
  UserAccountRead,
  UserRegisterRequest,
  UserRegisterResponse,
  UserRolePermissionRead
} from "@/types/api";

export function listRoles(): Promise<RoleRead[]> {
  return unwrapData(http.get("/admin/roles"));
}

export function getRole(roleName: string): Promise<RoleRead> {
  return unwrapData(http.get(`/admin/roles/${encodeURIComponent(roleName)}`));
}

export function getRolePermissions(roleName: string): Promise<UserRolePermissionRead> {
  return unwrapData(http.get(`/admin/roles/${encodeURIComponent(roleName)}/permissions`));
}

export function listPermissions(): Promise<PermissionCatalogRead> {
  return unwrapData(http.get("/admin/permissions"));
}

export function updateRolePermissions(roleName: string, payload: RolePermissionUpdateRequest): Promise<RolePermissionUpdateResponse> {
  return unwrapData(http.put(`/admin/roles/${encodeURIComponent(roleName)}/permissions`, payload));
}

export function listUsers(): Promise<UserAccountRead[]> {
  return unwrapData(http.get("/admin/users"));
}

export function getUser(userId: string): Promise<UserAccountRead> {
  return unwrapData(http.get(`/admin/users/${encodeURIComponent(userId)}`));
}

export function updateUserRole(userId: string, role: string): Promise<{ id: string; username: string; role: string; updated_at: string }> {
  return unwrapData(http.put(`/admin/users/${encodeURIComponent(userId)}/role`, { role }));
}

export function registerUser(payload: UserRegisterRequest): Promise<UserRegisterResponse> {
  return unwrapData(http.post("/admin/users/register", payload));
}

export function listAudits(params: { page?: number; page_size?: number; username?: string; path?: string; method?: string; user_id?: string }): Promise<PageResponse<ApiAuditLogSummary>> {
  const searchParams = new URLSearchParams();
  if (params.page) searchParams.set("page", String(params.page));
  if (params.page_size) searchParams.set("page_size", String(params.page_size));
  if (params.username) searchParams.set("username", params.username);
  if (params.path) searchParams.set("path", params.path);
  if (params.method) searchParams.set("method", params.method);
  if (params.user_id) searchParams.set("user_id", params.user_id);
  const query = searchParams.toString();
  return unwrapData(http.get(`/admin/audits${query ? `?${query}` : ""}`));
}

export function getAudit(auditId: string): Promise<ApiAuditLogRead> {
  return unwrapData(http.get(`/admin/audits/${encodeURIComponent(auditId)}`));
}
