import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Check,
  Copy,
  KeyRound,
  PauseCircle,
  PlayCircle,
  Plus,
  RefreshCw,
  Server,
  Trash2,
  Users,
} from "lucide-react";
import {
  portalClient,
  type ActivationUserRow,
  type AdminOverview,
  type SystemHealthResponse,
  type ToolAnalyticsRow,
} from "../api/portalClient";

function KpiTile({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="aetheric-bezel-outer">
      <div className="aetheric-bezel-inner !p-5">
        <div className="text-[11px] font-bold uppercase tracking-wider mb-1.5" style={{ color: "var(--outline)" }}>
          {label}
        </div>
        <div className="text-2xl font-bold font-mono tabular-nums" style={{ color: "var(--on-surface)" }}>
          {value}
        </div>
        {sub && (
          <div className="text-xs mt-1" style={{ color: "var(--on-surface-variant)" }}>
            {sub}
          </div>
        )}
      </div>
    </div>
  );
}

export const AdminOverviewPage: React.FC = () => {
  const [data, setData] = useState<AdminOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setData(await portalClient.adminOverview());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load overview");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (error) {
    return (
      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner text-sm" style={{ color: "var(--error)" }}>
          {error}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="aetheric-eyebrow mb-2">Admin Overview</span>
          <h1 className="text-2xl font-bold tracking-tight">System & Members Control</h1>
        </div>
        <button type="button" onClick={load} className="aetheric-btn-secondary">
          <RefreshCw size={15} />
          <span>Refresh</span>
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiTile label="Registered Members" value={data?.total_members ?? "—"} />
        <KpiTile
          label="Activation Codes"
          value={data?.total_codes ?? "—"}
          sub={`${data?.active_codes ?? 0} active`}
        />
        <KpiTile
          label="Total Calls Used"
          value={data?.total_calls_used ?? "—"}
          sub={`of ${data?.total_calls_allocated ?? 0} allocated`}
        />
        <KpiTile label="Global Call Cost" value={`${data?.global_call_cost ?? 1} credit`} sub="per MCP call" />
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <h2 className="text-base font-bold mb-4">Recent Tool Activity</h2>
          {!data?.recent_activity.length ? (
            <p className="text-sm" style={{ color: "var(--outline)" }}>
              No tool invocations recorded yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="aetheric-table">
                <thead>
                  <tr>
                    <th>Tool</th>
                    <th>Tenant</th>
                    <th>Status</th>
                    <th>Duration</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_activity.map((item) => (
                    <tr key={item.id}>
                      <td className="font-mono font-medium">{item.tool_name}</td>
                      <td className="font-mono text-xs">{item.tenant_id}</td>
                      <td>
                        <span
                          className={`aetheric-badge ${
                            item.status === "success" ? "aetheric-badge-success" : "aetheric-badge-error"
                          }`}
                        >
                          {item.status}
                        </span>
                      </td>
                      <td className="font-mono text-xs">{item.duration_ms.toFixed(1)} ms</td>
                      <td className="text-xs" style={{ color: "var(--outline)" }}>
                        {new Date(item.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export const AdminUsersPage: React.FC = () => {
  const [rows, setRows] = useState<ActivationUserRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [label, setLabel] = useState("");
  const [maxCalls, setMaxCalls] = useState(100);
  const [creating, setCreating] = useState(false);
  const [newCode, setNewCode] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await portalClient.adminUsers();
      setRows(res.users);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load users");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      const res = await portalClient.adminCreateCode(label, maxCalls);
      setNewCode(res.code);
      setLabel("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create activation code");
    } finally {
      setCreating(false);
    }
  };

  const handleToggleSuspend = async (row: ActivationUserRow) => {
    await portalClient.adminPatchCodeSuspend(row.id, !row.suspended);
    await load();
  };

  const handleAddCredits = async (row: ActivationUserRow) => {
    await portalClient.adminUpdateCode(row.id, row.max_calls + 50, row.used_calls);
    await load();
  };

  const handleDelete = async (row: ActivationUserRow) => {
    if (!confirm(`Delete activation code ${row.code} and linked member account?`)) return;
    await portalClient.adminDeleteCode(row.id);
    await load();
  };

  const copyCode = (id: string, code: string) => {
    navigator.clipboard.writeText(code);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  return (
    <div className="space-y-6">
      <div>
        <span className="aetheric-eyebrow mb-2">Members & Access</span>
        <h1 className="text-2xl font-bold tracking-tight">Users & Activation Codes</h1>
      </div>

      {/* Create Activation Code Card */}
      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <h2 className="text-base font-bold mb-3 flex items-center gap-2">
            <KeyRound size={17} style={{ color: "var(--primary)" }} />
            <span>Issue Activation Code</span>
          </h2>
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
            <div>
              <label className="block text-xs font-semibold mb-1" style={{ color: "var(--outline)" }}>
                Label / Team Name
              </label>
              <input
                type="text"
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="e.g. Growth Analytics Team"
                className="aetheric-input"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1" style={{ color: "var(--outline)" }}>
                Max Calls (Credits)
              </label>
              <input
                type="number"
                min={1}
                value={maxCalls}
                onChange={(e) => setMaxCalls(Number(e.target.value))}
                className="aetheric-input font-mono"
              />
            </div>
            <button type="submit" disabled={creating} className="aetheric-btn-primary h-[42px]">
              <Plus size={16} />
              <span>{creating ? "Creating..." : "Create Code"}</span>
            </button>
          </form>

          {newCode && (
            <div
              className="mt-4 p-3.5 rounded-xl flex items-center justify-between gap-3"
              style={{ background: "var(--success-bg)", color: "#065f46" }}
            >
              <div className="text-sm">
                Issued activation code: <strong className="font-mono">{newCode}</strong>
              </div>
              <button
                type="button"
                onClick={() => copyCode("new", newCode)}
                className="aetheric-btn-secondary !py-1.5 !px-3"
              >
                {copiedId === "new" ? <Check size={14} /> : <Copy size={14} />}
                <span>{copiedId === "new" ? "Copied" : "Copy"}</span>
              </button>
            </div>
          )}

          {error && (
            <div className="mt-3 text-sm" style={{ color: "var(--error)" }}>
              {error}
            </div>
          )}
        </div>
      </div>

      {/* Table */}
      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-bold flex items-center gap-2">
              <Users size={17} style={{ color: "var(--primary)" }} />
              <span>All Issued Codes & Members ({rows.length})</span>
            </h2>
            <button type="button" onClick={load} className="aetheric-btn-secondary !py-1.5 !px-3">
              <RefreshCw size={14} />
              <span>Refresh</span>
            </button>
          </div>

          {loading ? (
            <p className="text-sm" style={{ color: "var(--outline)" }}>
              Loading...
            </p>
          ) : !rows.length ? (
            <p className="text-sm" style={{ color: "var(--outline)" }}>
              No activation codes issued yet. Create one above to onboard a member.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="aetheric-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Member / Label</th>
                    <th>Credits</th>
                    <th>Status</th>
                    <th className="text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-xs">{r.code}</span>
                          <button
                            type="button"
                            aria-label="Copy activation code"
                            onClick={() => copyCode(r.id, r.code)}
                            className="p-1 rounded hover:bg-slate-100"
                          >
                            {copiedId === r.id ? <Check size={13} /> : <Copy size={13} />}
                          </button>
                        </div>
                      </td>
                      <td>
                        <div className="font-medium">{r.email || r.label || "Unassigned"}</div>
                        {r.email && r.label && (
                          <div className="text-xs" style={{ color: "var(--outline)" }}>
                            {r.label}
                          </div>
                        )}
                      </td>
                      <td className="font-mono text-xs">
                        {r.remaining} / {r.max_calls} left ({r.used_calls} used)
                      </td>
                      <td>
                        {r.suspended ? (
                          <span className="aetheric-badge aetheric-badge-error">Suspended</span>
                        ) : r.is_used ? (
                          <span className="aetheric-badge aetheric-badge-success">Active</span>
                        ) : (
                          <span className="aetheric-badge aetheric-badge-warning">Unused</span>
                        )}
                      </td>
                      <td>
                        <div className="flex items-center justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => handleAddCredits(r)}
                            className="aetheric-btn-secondary !py-1 !px-2.5 !text-xs"
                          >
                            +50
                          </button>
                          <button
                            type="button"
                            title={r.suspended ? "Resume" : "Suspend"}
                            onClick={() => handleToggleSuspend(r)}
                            className="p-1.5 rounded-lg hover:bg-slate-100"
                          >
                            {r.suspended ? <PlayCircle size={16} /> : <PauseCircle size={16} />}
                          </button>
                          <button
                            type="button"
                            title="Delete"
                            onClick={() => handleDelete(r)}
                            className="p-1.5 rounded-lg hover:bg-red-50"
                            style={{ color: "var(--error)" }}
                          >
                            <Trash2 size={16} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export const AdminMcpConfigPage: React.FC = () => {
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [rate, setRate] = useState(1);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    portalClient.adminSystemHealth().then((res) => {
      setHealth(res);
      setRate(res.overview.global_call_cost);
    });
  }, []);

  const saveRate = async (e: React.FormEvent) => {
    e.preventDefault();
    await portalClient.adminPatchGlobalRate(rate);
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="space-y-6">
      <div>
        <span className="aetheric-eyebrow mb-2">Protocol & Metering</span>
        <h1 className="text-2xl font-bold tracking-tight">MCP & OAuth 2.1 Configuration</h1>
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner space-y-4">
          <h2 className="text-base font-bold flex items-center gap-2">
            <Server size={17} style={{ color: "var(--primary)" }} />
            <span>Live Endpoints</span>
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
            {health &&
              Object.entries(health.endpoints).map(([k, v]) => (
                <div key={k} className="p-3.5 rounded-xl" style={{ background: "var(--surface-container-low)" }}>
                  <div className="text-[11px] font-bold uppercase tracking-wider mb-1" style={{ color: "var(--outline)" }}>
                    {k.replace("_", " ")}
                  </div>
                  <div className="font-mono text-xs break-all">{v}</div>
                </div>
              ))}
          </div>
        </div>
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <h2 className="text-base font-bold mb-3">Global Call Cost</h2>
          <form onSubmit={saveRate} className="flex flex-wrap items-end gap-3">
            <div className="w-48">
              <label className="block text-xs font-semibold mb-1" style={{ color: "var(--outline)" }}>
                Credits per MCP Call
              </label>
              <input
                type="number"
                min={0}
                value={rate}
                onChange={(e) => setRate(Number(e.target.value))}
                className="aetheric-input font-mono"
              />
            </div>
            <button type="submit" className="aetheric-btn-primary">
              {saved ? "Saved!" : "Update Global Cost"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};

export const AdminSystemHealthPage: React.FC = () => {
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);

  const load = useCallback(() => {
    portalClient.adminSystemHealth().then(setHealth);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <span className="aetheric-eyebrow mb-2">Infrastructure</span>
          <h1 className="text-2xl font-bold tracking-tight">System Health</h1>
        </div>
        <button type="button" onClick={load} className="aetheric-btn-secondary">
          <RefreshCw size={15} />
          <span>Check Now</span>
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <KpiTile label="Overall Status" value={health?.status?.toUpperCase() ?? "—"} sub={`v${health?.version ?? "0.4.0"}`} />
        <KpiTile
          label="SQLite & Snapshot"
          value={health?.checks.database?.status?.toUpperCase() ?? "—"}
          sub="Metadata persistence"
        />
        <KpiTile
          label="Rust Native Engine"
          value={health?.checks.interaction_engine?.rust_accelerated ? "ACTIVE" : "FALLBACK"}
          sub={health?.checks.interaction_engine?.backend ?? ""}
        />
      </div>
    </div>
  );
};

export const AdminAnalyticsPage: React.FC = () => {
  const [tools, setTools] = useState<ToolAnalyticsRow[]>([]);

  useEffect(() => {
    portalClient.adminAnalytics().then((res) => setTools(res.tools));
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <span className="aetheric-eyebrow mb-2">Telemetry</span>
        <h1 className="text-2xl font-bold tracking-tight">Skills & Tools Analytics</h1>
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <h2 className="text-base font-bold mb-4 flex items-center gap-2">
            <Activity size={17} style={{ color: "var(--primary)" }} />
            <span>Invocation Breakdown</span>
          </h2>
          {!tools.length ? (
            <p className="text-sm" style={{ color: "var(--outline)" }}>
              No tool metrics collected yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="aetheric-table">
                <thead>
                  <tr>
                    <th>Tool Name</th>
                    <th>Total Calls</th>
                    <th>Success</th>
                    <th>Errors</th>
                    <th>Avg Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {tools.map((t) => (
                    <tr key={t.tool_name}>
                      <td className="font-mono font-medium">{t.tool_name}</td>
                      <td className="font-mono">{t.total_calls}</td>
                      <td className="font-mono" style={{ color: "var(--success)" }}>
                        {t.success_calls}
                      </td>
                      <td className="font-mono" style={{ color: "var(--error)" }}>
                        {t.error_calls}
                      </td>
                      <td className="font-mono">{t.avg_duration_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
