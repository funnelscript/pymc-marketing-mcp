export interface ActivationUserRow {
  id: string;
  code: string;
  is_used: boolean;
  account_id: string | null;
  email: string | null;
  display_name: string | null;
  tenant_id: string | null;
  used_calls: number;
  max_calls: number;
  remaining: number;
  activated_at: string | null;
  label: string | null;
  call_cost: number;
  suspended: boolean;
  created_at: string;
}

export interface AdminOverview {
  total_members: number;
  total_codes: number;
  active_codes: number;
  total_calls_used: number;
  total_calls_allocated: number;
  total_tool_events: number;
  global_call_cost: number;
  recent_activity: Array<{
    id: string;
    member_id: string | null;
    tenant_id: string;
    tool_name: string;
    status: string;
    duration_ms: number;
    created_at: string;
  }>;
}

export interface SystemHealthResponse {
  status: string;
  version: string;
  checks: {
    database?: { status: string };
    artifact_storage?: { status: string };
    interaction_engine?: { rust_accelerated: boolean; version: string; backend: string };
  };
  endpoints: {
    mcp: string;
    oauth_metadata: string;
    dcr: string;
    health_ready: string;
  };
  overview: AdminOverview;
}

export interface ToolAnalyticsRow {
  tool_name: string;
  total_calls: number;
  success_calls: number;
  error_calls: number;
  avg_duration_ms: number;
}

export interface MemberOverview {
  id: string;
  email: string;
  display_name: string;
  role: string;
  tenant_id: string;
  suspended: boolean;
  created_at: string;
  last_login_at: string | null;
  credits: {
    code: string | null;
    max_calls: number;
    used_calls: number;
    remaining: number;
    call_cost: number;
  };
  recent_activity: Array<{
    id: string;
    tool_name: string;
    status: string;
    duration_ms: number;
    credits_charged: number;
    created_at: string;
  }>;
}

export interface CredentialItem {
  credential_id: string;
  name: string;
  key_prefix: string;
  scopes: string[];
  status: string;
  created_at: string;
  last_used_at: string | null;
}

export interface SupportedClientManifest {
  id: string;
  name: string;
  variants: string[];
  auth_mode: string;
  oauth_supported: boolean;
  summary: string;
  cli_command?: string;
  json_config: Record<string, unknown>;
}

export interface McpConfigResponse {
  base_url: string;
  mcp_url: string;
  oauth_authorization_server: string;
  oauth_registration: string;
  auth_enabled: boolean;
  free_credits: number;
  supabase_enabled: boolean;
  supabase_url: string | null;
  supabase_anon_key: string | null;
  supported_clients: SupportedClientManifest[];
}

const ADMIN_TOKEN_KEY = "pymc_admin_token";
const MEMBER_TOKEN_KEY = "pymc_member_token";

export function getAdminToken(): string | null {
  return localStorage.getItem(ADMIN_TOKEN_KEY);
}

export function setAdminToken(token: string | null): void {
  if (token) localStorage.setItem(ADMIN_TOKEN_KEY, token);
  else localStorage.removeItem(ADMIN_TOKEN_KEY);
}

export function getMemberToken(): string | null {
  return localStorage.getItem(MEMBER_TOKEN_KEY);
}

export function setMemberToken(token: string | null): void {
  if (token) localStorage.setItem(MEMBER_TOKEN_KEY, token);
  else localStorage.removeItem(MEMBER_TOKEN_KEY);
}

async function apiFetch<T>(path: string, init: RequestInit = {}, token?: string | null): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(path, { ...init, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data?.error?.message || data?.detail || `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export const portalClient = {
  // Admin
  adminLogin: (secret: string) =>
    apiFetch<{ token: string; role: string; email: string }>("/admin-api/login", {
      method: "POST",
      body: JSON.stringify({ secret }),
    }),
  adminOverview: () => apiFetch<AdminOverview>("/admin-api/overview", {}, getAdminToken()),
  adminUsers: () => apiFetch<{ users: ActivationUserRow[] }>("/admin-api/users", {}, getAdminToken()),
  adminCreateCode: (label: string, max_calls: number) =>
    apiFetch<{ code: string; record: ActivationUserRow }>(
      "/admin-api/codes",
      { method: "POST", body: JSON.stringify({ label, max_calls }) },
      getAdminToken()
    ),
  adminUpdateCode: (id: string, max_calls: number, used_calls: number) =>
    apiFetch<{ success: boolean }>(
      `/admin-api/codes/${id}`,
      { method: "PUT", body: JSON.stringify({ max_calls, used_calls }) },
      getAdminToken()
    ),
  adminPatchCodeRate: (id: string, rate: number) =>
    apiFetch<{ success: boolean }>(
      `/admin-api/codes/${id}/rate`,
      { method: "PATCH", body: JSON.stringify({ rate }) },
      getAdminToken()
    ),
  adminPatchCodeSuspend: (id: string, suspended: boolean) =>
    apiFetch<{ success: boolean }>(
      `/admin-api/codes/${id}/suspend`,
      { method: "PATCH", body: JSON.stringify({ suspended }) },
      getAdminToken()
    ),
  adminDeleteCode: (id: string) =>
    apiFetch<{ success: boolean }>(`/admin-api/codes/${id}`, { method: "DELETE" }, getAdminToken()),
  adminPatchGlobalRate: (rate: number) =>
    apiFetch<{ success: boolean; rate: number }>(
      "/admin-api/settings/rate",
      { method: "PATCH", body: JSON.stringify({ rate }) },
      getAdminToken()
    ),
  adminSystemHealth: () => apiFetch<SystemHealthResponse>("/admin-api/system-health", {}, getAdminToken()),
  adminAnalytics: () => apiFetch<{ tools: ToolAnalyticsRow[] }>("/admin-api/analytics", {}, getAdminToken()),

  // Member
  memberRegister: (payload: {
    email: string;
    password: string;
    display_name: string;
    activation_code?: string;
  }) =>
    apiFetch<{
      token?: string;
      member: MemberOverview;
      email_confirmation_required?: boolean;
      message?: string;
    }>("/api/member/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  memberLogin: (email: string, password: string) =>
    apiFetch<{ token: string; member: MemberOverview }>("/api/member/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  memberSupabaseExchange: (access_token: string) =>
    apiFetch<{ token: string; member: MemberOverview }>("/api/member/supabase-exchange", {
      method: "POST",
      body: JSON.stringify({ access_token }),
    }),
  memberOverview: () => apiFetch<{ member: MemberOverview }>("/api/member/overview", {}, getMemberToken()),
  memberMcpConfig: () => apiFetch<McpConfigResponse>("/api/member/mcp-config"),

  // Credentials (API Keys)
  listCredentials: () =>
    apiFetch<{ credentials: CredentialItem[] }>("/control/credentials", {}, getMemberToken()),
  createCredential: (name: string) =>
    apiFetch<{ credential: CredentialItem; secret: string }>(
      "/control/credentials",
      { method: "POST", body: JSON.stringify({ name }) },
      getMemberToken()
    ),
  revokeCredential: (credentialId: string) =>
    apiFetch<{ credential: CredentialItem }>(
      `/control/credentials/${credentialId}`,
      { method: "DELETE" },
      getMemberToken()
    ),
};
