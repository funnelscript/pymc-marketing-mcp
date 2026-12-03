import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  ShieldCheck,
  Sparkles,
  UserPlus,
} from "lucide-react";
import { portalClient, setAdminToken, setMemberToken } from "../api/portalClient";

interface PortalLoginProps {
  mode: "admin" | "member";
}

export const PortalLogin: React.FC<PortalLoginProps> = ({ mode }) => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialSignup = searchParams.get("mode") === "signup";
  const [isRegister, setIsRegister] = useState(initialSignup);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [displayName, setDisplayName] = useState("");
  const [activationCode, setActivationCode] = useState("");
  const [showCodeField, setShowCodeField] = useState(false);
  const [adminSecret, setAdminSecret] = useState("");
  const [freeCredits, setFreeCredits] = useState(1000);
  const [supabaseConfig, setSupabaseConfig] = useState<{ enabled: boolean; url: string | null }>({
    enabled: false,
    url: null,
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (mode !== "member") return;
    portalClient
      .memberMcpConfig()
      .then((cfg) => {
        setFreeCredits(cfg.free_credits || 1000);
        setSupabaseConfig({ enabled: cfg.supabase_enabled, url: cfg.supabase_url });
      })
      .catch(() => {});

    // Handle Supabase OAuth hash callback (#access_token=...)
    const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const sbToken = hash.get("access_token");
    if (sbToken) {
      setLoading(true);
      portalClient
        .memberSupabaseExchange(sbToken)
        .then((res) => {
          setMemberToken(res.token);
          window.history.replaceState(null, "", window.location.pathname);
          navigate("/users", { replace: true });
        })
        .catch((err) => {
          setError(err instanceof Error ? err.message : "Supabase sign-in failed");
        })
        .finally(() => setLoading(false));
    }
  }, [mode, navigate]);

  const handleSocialLogin = (provider: "google" | "github") => {
    if (!supabaseConfig.url) return;
    const redirectTo = `${window.location.origin}/users/login`;
    window.location.href = `${supabaseConfig.url}/auth/v1/authorize?provider=${provider}&redirect_to=${encodeURIComponent(redirectTo)}`;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      if (mode === "admin") {
        const res = await portalClient.adminLogin(adminSecret);
        setAdminToken(res.token);
        navigate("/admin", { replace: true });
      } else if (isRegister) {
        const res = await portalClient.memberRegister({
          email,
          password,
          display_name: displayName,
          activation_code: activationCode.trim() || undefined,
        });
        if (res.email_confirmation_required) {
          setNotice(res.message || "Check your email to confirm your account, then sign in.");
          setIsRegister(false);
          return;
        }
        if (res.token) {
          setMemberToken(res.token);
          navigate("/users", { replace: true });
        }
      } else {
        const res = await portalClient.memberLogin(email, password);
        setMemberToken(res.token);
        navigate("/users", { replace: true });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="aetheric-shell flex flex-col items-center justify-center p-6">
      <div className="w-full max-w-md mb-4 flex items-center justify-between">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-sm font-medium no-underline"
          style={{ color: "var(--on-surface-variant)" }}
        >
          <ArrowLeft size={16} />
          <span>Back to Home</span>
        </Link>
        <Link
          to={mode === "admin" ? "/users/login" : "/admin/login"}
          className="text-xs font-semibold no-underline"
          style={{ color: "var(--primary)" }}
        >
          {mode === "admin" ? "Member Login →" : "Admin Console →"}
        </Link>
      </div>

      <div className="w-full max-w-md aetheric-bezel-outer">
        <div className="aetheric-bezel-inner">
          <div className="mb-5">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="aetheric-eyebrow">
                {mode === "admin" ? "Admin Control Plane" : "PyMC Marketing MCP"}
              </span>
              {mode === "member" && (
                <span className="aetheric-badge aetheric-badge-success inline-flex items-center gap-1">
                  <Sparkles size={11} />
                  {freeCredits.toLocaleString()} Free Credits
                </span>
              )}
            </div>
            <h1 className="text-2xl font-bold tracking-tight" style={{ color: "var(--on-surface)" }}>
              {mode === "admin"
                ? "Admin Sign In"
                : isRegister
                  ? "Create Your Free Account"
                  : "Welcome Back"}
            </h1>
            <p className="text-sm mt-1" style={{ color: "var(--on-surface-variant)" }}>
              {mode === "admin"
                ? "Authenticate with your Master API Key or Admin Secret."
                : isRegister
                  ? `Start with ${freeCredits.toLocaleString()} free credits and connect Claude, ChatGPT, Codex & Gemini.`
                  : "Sign in to manage your credits, API keys, and AI client connectors."}
            </p>
          </div>

          {mode === "member" && (
            <div
              className="grid grid-cols-2 gap-1.5 p-1 rounded-xl mb-5"
              style={{ background: "var(--surface-container-low)" }}
              role="tablist"
            >
              <button
                type="button"
                role="tab"
                aria-selected={!isRegister}
                onClick={() => {
                  setIsRegister(false);
                  setError(null);
                }}
                className={`py-2 px-3 rounded-lg text-sm font-semibold border-0 cursor-pointer transition-all ${
                  !isRegister ? "bg-white shadow-sm" : "bg-transparent"
                }`}
                style={{ color: !isRegister ? "var(--on-surface)" : "var(--on-surface-variant)" }}
              >
                Sign In
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={isRegister}
                onClick={() => {
                  setIsRegister(true);
                  setError(null);
                }}
                className={`py-2 px-3 rounded-lg text-sm font-semibold border-0 cursor-pointer transition-all ${
                  isRegister ? "bg-white shadow-sm" : "bg-transparent"
                }`}
                style={{ color: isRegister ? "var(--on-surface)" : "var(--on-surface-variant)" }}
              >
                Create Free Account
              </button>
            </div>
          )}

          {notice && (
            <div
              role="status"
              aria-live="polite"
              className="mb-4 px-3.5 py-2.5 rounded-xl text-sm font-medium flex items-start gap-2"
              style={{ background: "var(--success-bg)", color: "#065f46" }}
            >
              <CheckCircle2 size={16} className="shrink-0 mt-0.5" />
              <span>{notice}</span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="mb-4 px-3.5 py-2.5 rounded-xl text-sm font-medium"
              style={{ background: "var(--error-bg)", color: "var(--error)" }}
            >
              {error}
            </div>
          )}

          {mode === "member" && supabaseConfig.enabled && (
            <>
              <div className="grid grid-cols-2 gap-2.5 mb-4">
                <button
                  type="button"
                  onClick={() => handleSocialLogin("google")}
                  className="aetheric-btn-secondary justify-center py-2.5 text-xs font-semibold"
                >
                  Continue with Google
                </button>
                <button
                  type="button"
                  onClick={() => handleSocialLogin("github")}
                  className="aetheric-btn-secondary justify-center py-2.5 text-xs font-semibold"
                >
                  Continue with GitHub
                </button>
              </div>
              <div className="flex items-center gap-3 my-4">
                <div className="h-px flex-1 bg-slate-200" />
                <span className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--outline)" }}>
                  or with email
                </span>
                <div className="h-px flex-1 bg-slate-200" />
              </div>
            </>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "admin" ? (
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider mb-1.5" style={{ color: "var(--outline)" }}>
                  Admin Secret / Master API Key
                </label>
                <input
                  type="password"
                  required
                  value={adminSecret}
                  onChange={(e) => setAdminSecret(e.target.value)}
                  placeholder="mcp_..."
                  className="aetheric-input font-mono"
                />
              </div>
            ) : (
              <>
                {isRegister && (
                  <div>
                    <label className="block text-xs font-semibold uppercase tracking-wider mb-1.5" style={{ color: "var(--outline)" }}>
                      Full Name
                    </label>
                    <input
                      type="text"
                      autoComplete="name"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      placeholder="Growth Lead"
                      className="aetheric-input"
                    />
                  </div>
                )}

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider mb-1.5" style={{ color: "var(--outline)" }}>
                    Work Email
                  </label>
                  <input
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@company.com"
                    className="aetheric-input"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider mb-1.5" style={{ color: "var(--outline)" }}>
                    Password
                  </label>
                  <div className="relative">
                    <input
                      type={showPassword ? "text" : "password"}
                      required
                      minLength={6}
                      autoComplete={isRegister ? "new-password" : "current-password"}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="At least 6 characters"
                      className="aetheric-input pr-10"
                    />
                    <button
                      type="button"
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword(!showPassword)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 bg-transparent border-0 cursor-pointer p-1"
                      style={{ color: "var(--outline)" }}
                    >
                      {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                </div>

                {isRegister && (
                  <div>
                    <button
                      type="button"
                      onClick={() => setShowCodeField(!showCodeField)}
                      className="text-xs font-semibold bg-transparent border-0 cursor-pointer p-0"
                      style={{ color: "var(--primary)" }}
                    >
                      {showCodeField ? "Hide activation code field" : "+ Have an invite / activation code?"}
                    </button>
                    {showCodeField && (
                      <input
                        type="text"
                        value={activationCode}
                        onChange={(e) => setActivationCode(e.target.value)}
                        placeholder="PYMC-XXXX-XXXX-XXXX (optional)"
                        className="aetheric-input font-mono uppercase mt-2"
                      />
                    )}
                  </div>
                )}
              </>
            )}

            <button type="submit" disabled={loading} className="w-full aetheric-btn-primary py-3">
              {mode === "admin" ? <ShieldCheck size={17} /> : isRegister ? <UserPlus size={17} /> : <KeyRound size={17} />}
              <span>
                {loading
                  ? "Authenticating..."
                  : mode === "admin"
                    ? "Enter Admin Console"
                    : isRegister
                      ? `Create Free Account (${freeCredits.toLocaleString()} Credits)`
                      : "Sign In"}
              </span>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
