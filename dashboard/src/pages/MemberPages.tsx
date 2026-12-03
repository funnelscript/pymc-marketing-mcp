import React, { useCallback, useEffect, useState } from "react";
import { Check, Copy, KeyRound, Plus, RefreshCw, Shield, Trash2 } from "lucide-react";
import {
  portalClient,
  type CredentialItem,
  type MemberOverview,
  type SupportedClientManifest,
} from "../api/portalClient";

export const UserOverviewPage: React.FC = () => {
  const [member, setMember] = useState<MemberOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await portalClient.memberOverview();
      setMember(res.member);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load account");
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
          <span className="aetheric-eyebrow mb-2">Member Workspace</span>
          <h1 className="text-2xl font-bold tracking-tight">
            Welcome, {member?.display_name || "Member"}
          </h1>
          <p className="text-sm mt-0.5" style={{ color: "var(--on-surface-variant)" }}>
            Tenant <span className="font-mono">{member?.tenant_id ?? "—"}</span>
          </p>
        </div>
        <button type="button" onClick={load} className="aetheric-btn-secondary">
          <RefreshCw size={15} />
          <span>Refresh</span>
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="aetheric-bezel-outer">
          <div className="aetheric-bezel-inner !p-5">
            <div className="text-[11px] font-bold uppercase tracking-wider mb-1" style={{ color: "var(--outline)" }}>
              Remaining Credits
            </div>
            <div className="text-2xl font-bold font-mono" style={{ color: "var(--primary)" }}>
              {member?.credits.remaining ?? "—"}
            </div>
            <div className="text-xs mt-1" style={{ color: "var(--outline)" }}>
              of {member?.credits.max_calls ?? 0} total
            </div>
          </div>
        </div>

        <div className="aetheric-bezel-outer">
          <div className="aetheric-bezel-inner !p-5">
            <div className="text-[11px] font-bold uppercase tracking-wider mb-1" style={{ color: "var(--outline)" }}>
              Calls Used
            </div>
            <div className="text-2xl font-bold font-mono">{member?.credits.used_calls ?? "—"}</div>
            <div className="text-xs mt-1" style={{ color: "var(--outline)" }}>
              {member?.credits.call_cost ?? 1} credit per call
            </div>
          </div>
        </div>

        <div className="aetheric-bezel-outer">
          <div className="aetheric-bezel-inner !p-5">
            <div className="text-[11px] font-bold uppercase tracking-wider mb-1" style={{ color: "var(--outline)" }}>
              Activation Code
            </div>
            <div className="text-base font-bold font-mono truncate">
              {member?.credits.code ?? "—"}
            </div>
            <div className="mt-1.5">
              <span className={`aetheric-badge ${member?.suspended ? "aetheric-badge-error" : "aetheric-badge-success"}`}>
                {member?.suspended ? "Suspended" : "Active"}
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <h2 className="text-base font-bold mb-3">Recent Activity</h2>
          {!member?.recent_activity.length ? (
            <p className="text-sm" style={{ color: "var(--outline)" }}>
              No MCP tool calls yet. Connect ChatGPT, Claude, or Cursor from the "How to Use" tab.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="aetheric-table">
                <thead>
                  <tr>
                    <th>Tool</th>
                    <th>Status</th>
                    <th>Credits</th>
                    <th>Duration</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {member.recent_activity.map((a) => (
                    <tr key={a.id}>
                      <td className="font-mono font-medium">{a.tool_name}</td>
                      <td>
                        <span className={`aetheric-badge ${a.status === "success" ? "aetheric-badge-success" : "aetheric-badge-error"}`}>
                          {a.status}
                        </span>
                      </td>
                      <td className="font-mono">{a.credits_charged}</td>
                      <td className="font-mono text-xs">{a.duration_ms.toFixed(1)} ms</td>
                      <td className="text-xs" style={{ color: "var(--outline)" }}>
                        {new Date(a.created_at).toLocaleString()}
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

export const UserSecurityPage: React.FC = () => {
  const [keys, setKeys] = useState<CredentialItem[]>([]);
  const [name, setName] = useState("");
  const [newSecret, setNewSecret] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await portalClient.listCredentials();
      setKeys(res.credentials);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load API keys");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await portalClient.createCredential(name || "MCP Client Key");
      setNewSecret(res.secret);
      setName("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to issue API key");
    }
  };

  const handleRevoke = async (id: string) => {
    if (!confirm("Revoke this API key immediately?")) return;
    await portalClient.revokeCredential(id);
    await load();
  };

  return (
    <div className="space-y-6">
      <div>
        <span className="aetheric-eyebrow mb-2">Credentials</span>
        <h1 className="text-2xl font-bold tracking-tight">API Keys & Security</h1>
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <h2 className="text-base font-bold mb-3 flex items-center gap-2">
            <KeyRound size={17} style={{ color: "var(--primary)" }} />
            <span>Issue Personal API Key</span>
          </h2>
          <form onSubmit={handleCreate} className="flex flex-wrap gap-3 items-end">
            <div className="flex-1 min-w-[220px]">
              <label className="block text-xs font-semibold mb-1" style={{ color: "var(--outline)" }}>
                Key Label
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Claude Desktop"
                className="aetheric-input"
              />
            </div>
            <button type="submit" className="aetheric-btn-primary h-[42px]">
              <Plus size={16} />
              <span>Generate Key</span>
            </button>
          </form>

          {newSecret && (
            <div className="mt-4 p-4 rounded-xl space-y-2" style={{ background: "var(--success-bg)", color: "#065f46" }}>
              <div className="text-xs font-bold uppercase tracking-wider">Copy now — shown once only</div>
              <div className="flex items-center justify-between gap-2">
                <code className="font-mono text-xs break-all">{newSecret}</code>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(newSecret);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 1500);
                  }}
                  className="aetheric-btn-secondary !py-1.5 !px-3 shrink-0"
                >
                  {copied ? <Check size={14} /> : <Copy size={14} />}
                  <span>{copied ? "Copied" : "Copy"}</span>
                </button>
              </div>
            </div>
          )}

          {error && (
            <div className="mt-3 text-sm" style={{ color: "var(--error)" }}>
              {error}
            </div>
          )}
        </div>
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <h2 className="text-base font-bold mb-4 flex items-center gap-2">
            <Shield size={17} style={{ color: "var(--primary)" }} />
            <span>Active & Revoked Keys ({keys.length})</span>
          </h2>
          {!keys.length ? (
            <p className="text-sm" style={{ color: "var(--outline)" }}>
              No API keys issued yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="aetheric-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Prefix</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {keys.map((k) => (
                    <tr key={k.credential_id}>
                      <td className="font-medium">{k.name}</td>
                      <td className="font-mono text-xs">{k.key_prefix}***</td>
                      <td>
                        <span className={`aetheric-badge ${k.status === "active" ? "aetheric-badge-success" : "aetheric-badge-error"}`}>
                          {k.status}
                        </span>
                      </td>
                      <td className="text-xs" style={{ color: "var(--outline)" }}>
                        {new Date(k.created_at).toLocaleDateString()}
                      </td>
                      <td className="text-right">
                        {k.status === "active" && (
                          <button
                            type="button"
                            onClick={() => handleRevoke(k.credential_id)}
                            className="p-1.5 rounded-lg hover:bg-red-50"
                            style={{ color: "var(--error)" }}
                          >
                            <Trash2 size={15} />
                          </button>
                        )}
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

export const UserHowToUsePage: React.FC = () => {
  const [mcpUrl, setMcpUrl] = useState(`${window.location.origin}/mcp`);
  const [clients, setClients] = useState<SupportedClientManifest[]>([]);
  const [selectedId, setSelectedId] = useState<string>("claude");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  useEffect(() => {
    portalClient
      .memberMcpConfig()
      .then((cfg) => {
        setMcpUrl(cfg.mcp_url);
        if (cfg.supported_clients?.length) {
          setClients(cfg.supported_clients);
        }
      })
      .catch(() => {});
  }, []);

  const copyText = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(id);
    setTimeout(() => setCopiedKey(null), 1500);
  };

  const activeClient = clients.find((c) => c.id === selectedId) ?? clients[0];

  return (
    <div className="space-y-6">
      <div>
        <span className="aetheric-eyebrow mb-2">Universal AI Client Setup</span>
        <h1 className="text-2xl font-bold tracking-tight">
          Connect Claude, ChatGPT, Codex, Antigravity, Gemini &amp; More
        </h1>
        <p className="text-sm mt-1" style={{ color: "var(--on-surface-variant)" }}>
          Zero-key OAuth 2.1 auto-discovery works out of the box — paste the MCP Server URL and sign in with your account.
        </p>
      </div>

      <div className="aetheric-bezel-outer">
        <div className="aetheric-bezel-inner space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold">1. Universal MCP Server URL (OAuth 2.1 + PKCE)</h2>
            <span className="aetheric-badge aetheric-badge-success">Recommended</span>
          </div>
          <div className="p-3 rounded-xl flex items-center justify-between gap-2" style={{ background: "var(--surface-container-low)" }}>
            <code className="font-mono text-xs break-all">{mcpUrl}</code>
            <button type="button" onClick={() => copyText("url", mcpUrl)} className="aetheric-btn-secondary !py-1.5 !px-3 shrink-0">
              {copiedKey === "url" ? <Check size={14} /> : <Copy size={14} />}
              <span>{copiedKey === "url" ? "Copied" : "Copy"}</span>
            </button>
          </div>
        </div>
      </div>

      {clients.length > 0 && (
        <div className="aetheric-bezel-outer">
          <div className="aetheric-bezel-inner space-y-4">
            <h2 className="text-base font-bold">2. Registered AI Tools &amp; Clients</h2>
            <div className="flex flex-wrap gap-2">
              {clients.map((c) => {
                const isSelected = activeClient?.id === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setSelectedId(c.id)}
                    className={`px-3 py-1.5 rounded-full text-xs font-semibold border cursor-pointer transition-all ${
                      isSelected ? "text-white border-transparent" : "bg-white border-slate-200"
                    }`}
                    style={
                      isSelected
                        ? { background: "var(--primary)" }
                        : { color: "var(--on-surface-variant)" }
                    }
                  >
                    {c.name}
                  </button>
                );
              })}
            </div>

            {activeClient && (
              <div className="space-y-3 pt-2">
                <div className="flex flex-wrap items-center gap-2">
                  {activeClient.variants.map((v) => (
                    <span key={v} className="aetheric-badge">
                      {v}
                    </span>
                  ))}
                </div>
                <p className="text-sm" style={{ color: "var(--on-surface-variant)" }}>
                  {activeClient.summary}
                </p>

                {activeClient.cli_command && (
                  <div className="p-3 rounded-xl flex items-center justify-between gap-2" style={{ background: "var(--surface-container-low)" }}>
                    <code className="font-mono text-xs break-all">{activeClient.cli_command}</code>
                    <button
                      type="button"
                      onClick={() => copyText(`cli-${activeClient.id}`, activeClient.cli_command || "")}
                      className="aetheric-btn-secondary !py-1.5 !px-3 shrink-0"
                    >
                      {copiedKey === `cli-${activeClient.id}` ? <Check size={14} /> : <Copy size={14} />}
                      <span>{copiedKey === `cli-${activeClient.id}` ? "Copied" : "Copy"}</span>
                    </button>
                  </div>
                )}

                <div className="relative">
                  <pre className="p-3.5 rounded-xl font-mono text-xs overflow-x-auto" style={{ background: "var(--surface-container-low)" }}>
                    <code>{JSON.stringify(activeClient.json_config, null, 2)}</code>
                  </pre>
                  <button
                    type="button"
                    onClick={() => copyText(`json-${activeClient.id}`, JSON.stringify(activeClient.json_config, null, 2))}
                    className="aetheric-btn-secondary !py-1 !px-2.5 absolute top-2.5 right-2.5 text-xs"
                  >
                    {copiedKey === `json-${activeClient.id}` ? <Check size={13} /> : <Copy size={13} />}
                    <span>{copiedKey === `json-${activeClient.id}` ? "Copied" : "Copy JSON"}</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
