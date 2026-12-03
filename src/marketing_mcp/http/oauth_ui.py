"""HTML templates for the OAuth 2.1 Sign-In / Sign-Up & AI Client Consent screen."""

from __future__ import annotations

import html


def render_authorize_html(
    *,
    client_name: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    scope: str,
    code_challenge: str,
    code_challenge_method: str,
    free_credits: int = 1000,
    active_tab: str = "signin",
    prefill_email: str = "",
    error_message: str | None = None,
    suggest_signup: bool = False,
    session_email: str | None = None,
    supabase_enabled: bool = False,
) -> str:
    """Render the OAuth 2.1 Sign-In / Free Sign-Up & AI Client Consent screen."""
    is_signup = active_tab == "signup"
    err_html = _render_error_banner(error_message, suggest_signup)
    session_html = _render_session_card(
        session_email=session_email,
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        scope=scope,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
    )
    social_html = _render_social_buttons(
        supabase_enabled=supabase_enabled,
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        scope=scope,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
    )
    hidden_fields = _render_hidden_fields(
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        scope=scope,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
    )
    scope_pills = "".join(
        f'<span class="scope-pill">{html.escape(s)}</span>'
        for s in (scope or "marketing:read marketing:model marketing:decide").split()
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Connect {html.escape(client_name)} · PyMC Marketing MCP</title>
  <style>
    :root {{
      --bg: #f8f9ff; --card: #ffffff; --ink: #0b1c30; --muted: #3d4947;
      --primary: #00685f; --primary-hover: #00544d; --primary-soft: #e6f4f2;
      --line: #d3e4fe; --err: #ba1a1a; --err-bg: #ffdad6;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: 'Inter', system-ui, -apple-system, sans-serif;
      background: radial-gradient(circle at top, #eef4ff 0%, var(--bg) 60%);
      color: var(--ink); min-height: 100dvh; display: grid; place-items: center; padding: 20px;
    }}
    .shell {{
      width: 100%; max-width: 460px; background: rgba(239, 244, 255, 0.85);
      border: 1px solid var(--line); border-radius: 24px; padding: 8px;
      box-shadow: 0 18px 48px rgba(11, 28, 48, 0.08);
    }}
    .card {{
      background: var(--card); border-radius: 18px; padding: 26px; border: 1px solid #e5eeff;
    }}
    .top-row {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 12px; }}
    .eyebrow {{
      font-size: 11px; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase;
      color: var(--primary); background: var(--primary-soft); padding: 4px 10px; border-radius: 999px;
    }}
    .credit-pill {{
      font-size: 11px; font-weight: 700; color: #065f46; background: #d1fae5;
      padding: 4px 10px; border-radius: 999px;
    }}
    h1 {{ font-size: 21px; font-weight: 700; letter-spacing: -0.02em; margin-bottom: 6px; }}
    p.sub {{ font-size: 13.5px; color: var(--muted); line-height: 1.5; margin-bottom: 16px; }}
    .tabs {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 6px; padding: 4px;
      background: #f1f5f9; border-radius: 12px; margin-bottom: 16px;
    }}
    .tab-btn {{
      border: none; background: transparent; padding: 9px 10px; border-radius: 9px;
      font-size: 13px; font-weight: 600; color: var(--muted); cursor: pointer; transition: all 0.15s;
    }}
    .tab-btn.active {{
      background: #ffffff; color: var(--ink); box-shadow: 0 2px 8px rgba(11, 28, 48, 0.08);
    }}
    .err {{
      background: var(--err-bg); color: var(--err); font-size: 13px; font-weight: 500;
      padding: 11px 13px; border-radius: 12px; margin-bottom: 14px; line-height: 1.45;
    }}
    .err-cta {{
      display: inline-block; margin-top: 8px; background: var(--primary); color: #fff;
      border: none; border-radius: 8px; padding: 6px 11px; font-size: 12px; font-weight: 600; cursor: pointer;
    }}
    .session-card {{
      background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 14px;
      padding: 14px; margin-bottom: 16px;
    }}
    .session-meta {{ font-size: 12.5px; color: var(--muted); margin-bottom: 10px; }}
    label {{ display: block; font-size: 12.5px; font-weight: 600; margin-bottom: 5px; color: #1e293b; }}
    input[type="text"], input[type="email"], input[type="password"] {{
      width: 100%; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 10px;
      font-size: 14px; margin-bottom: 12px; outline: none; background: #fff;
    }}
    input:focus {{ border-color: var(--primary); box-shadow: 0 0 0 3px rgba(0, 104, 95, 0.14); }}
    .btn-primary {{
      width: 100%; background: var(--primary); color: #fff; border: none; border-radius: 11px;
      padding: 12px 16px; font-size: 14px; font-weight: 600; cursor: pointer;
    }}
    .btn-primary:hover {{ background: var(--primary-hover); }}
    .social-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 14px; }}
    .btn-social {{
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      padding: 9px 10px; border-radius: 10px; border: 1px solid #cbd5e1; background: #fff;
      color: var(--ink); font-size: 13px; font-weight: 600; text-decoration: none;
    }}
    .btn-social:hover {{ background: #f8fafc; }}
    .divider {{
      display: flex; align-items: center; gap: 10px; color: #64748b; font-size: 11px;
      text-transform: uppercase; letter-spacing: 0.08em; margin: 12px 0;
    }}
    .divider::before, .divider::after {{ content: ""; flex: 1; height: 1px; background: #e2e8f0; }}
    .scopes {{ display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; margin-top: 14px; }}
    .scope-pill {{
      font-family: ui-monospace, SFMono-Regular, monospace; font-size: 11px;
      background: #eff4ff; color: #334155; padding: 3px 8px; border-radius: 999px;
    }}
    details.owner-box {{ margin-top: 14px; border-top: 1px solid #e2e8f0; padding-top: 12px; }}
    details.owner-box summary {{ font-size: 12px; font-weight: 600; color: var(--muted); cursor: pointer; }}
    .hidden {{ display: none; }}
  </style>
</head>
<body>
  <div class="shell">
    <div class="card">
      <div class="top-row">
        <span class="eyebrow">PyMC Marketing MCP · OAuth 2.1</span>
        <span class="credit-pill">{free_credits:,} Free Credits</span>
      </div>
      <h1>Connect {html.escape(client_name)}</h1>
      <p class="sub">Sign in or create a free account with your email to authorize {html.escape(client_name)}.</p>
      {err_html}
      {session_html}
      {social_html}
      <div class="tabs" role="tablist">
        <button type="button" id="tab-signin" class="tab-btn {'active' if not is_signup else ''}" onclick="switchTab('signin')">Sign In</button>
        <button type="button" id="tab-signup" class="tab-btn {'active' if is_signup else ''}" onclick="switchTab('signup')">Create Free Account</button>
      </div>

      <form id="oauth-form" method="post" action="/oauth/authorize">
        {hidden_fields}
        <input type="hidden" id="action-input" name="action" value="{'signup' if is_signup else 'signin'}" />

        <div id="signup-fields" class="{'hidden' if not is_signup else ''}">
          <label for="display_name">Full Name</label>
          <input id="display_name" name="display_name" type="text" autocomplete="name" placeholder="Growth Analyst" />
        </div>

        <label for="email">Work Email</label>
        <input id="email" name="email" type="email" required autocomplete="email" value="{html.escape(prefill_email)}" placeholder="you@company.com" />

        <label for="password">Password</label>
        <input id="password" name="password" type="password" required minlength="6" autocomplete="current-password" placeholder="At least 6 characters" />

        <div id="signup-code-wrap" class="{'hidden' if not is_signup else ''}">
          <label for="activation_code">Activation Code (optional — leave blank for {free_credits:,} free credits)</label>
          <input id="activation_code" name="activation_code" type="text" placeholder="PYMC-XXXX-XXXX-XXXX" />
        </div>

        <button type="submit" id="submit-btn" class="btn-primary">
          {'Create Free Account & Authorize' if is_signup else f'Sign In & Authorize {html.escape(client_name)}'}
        </button>
      </form>

      <details class="owner-box">
        <summary>Admin / Owner API Key sign-in</summary>
        <form method="post" action="/oauth/authorize" style="margin-top: 10px;">
          {hidden_fields}
          <input type="hidden" name="action" value="owner" />
          <label for="owner_key">Owner API Key</label>
          <input id="owner_key" name="password" type="password" required placeholder="mcp_..." />
          <button type="submit" class="btn-primary">Authorize with Owner Key</button>
        </form>
      </details>

      <div class="scopes">{scope_pills}</div>
    </div>
  </div>
  <script>
    function switchTab(mode) {{
      const isSignup = mode === 'signup';
      document.getElementById('action-input').value = mode;
      document.getElementById('tab-signin').classList.toggle('active', !isSignup);
      document.getElementById('tab-signup').classList.toggle('active', isSignup);
      document.getElementById('signup-fields').classList.toggle('hidden', !isSignup);
      document.getElementById('signup-code-wrap').classList.toggle('hidden', !isSignup);
      document.getElementById('password').setAttribute('autocomplete', isSignup ? 'new-password' : 'current-password');
      document.getElementById('submit-btn').textContent = isSignup
        ? 'Create Free Account & Authorize'
        : 'Sign In & Authorize {html.escape(client_name)}';
    }}
  </script>
</body>
</html>"""


def _render_error_banner(error_message: str | None, suggest_signup: bool) -> str:
    if not error_message:
        return ""
    cta = (
        '<br/><button type="button" class="err-cta" onclick="switchTab(\'signup\')">'
        "Create free account with this email &rarr;</button>"
        if suggest_signup
        else ""
    )
    return f'<div class="err" role="alert">{html.escape(error_message)}{cta}</div>'


def _render_hidden_fields(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    scope: str,
    code_challenge: str,
    code_challenge_method: str,
) -> str:
    return (
        f'<input type="hidden" name="client_id" value="{html.escape(client_id)}" />'
        f'<input type="hidden" name="redirect_uri" value="{html.escape(redirect_uri)}" />'
        f'<input type="hidden" name="state" value="{html.escape(state)}" />'
        f'<input type="hidden" name="scope" value="{html.escape(scope)}" />'
        f'<input type="hidden" name="code_challenge" value="{html.escape(code_challenge)}" />'
        f'<input type="hidden" name="code_challenge_method" value="{html.escape(code_challenge_method)}" />'
    )


def _render_session_card(
    *,
    session_email: str | None,
    client_id: str,
    redirect_uri: str,
    state: str,
    scope: str,
    code_challenge: str,
    code_challenge_method: str,
) -> str:
    if not session_email:
        return ""
    hidden = _render_hidden_fields(
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        scope=scope,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
    )
    return f"""<div class="session-card">
      <div class="session-meta">Signed in as <strong>{html.escape(session_email)}</strong></div>
      <form method="post" action="/oauth/authorize">
        {hidden}
        <input type="hidden" name="action" value="session" />
        <button type="submit" class="btn-primary">Continue as {html.escape(session_email)}</button>
      </form>
    </div>"""


def _render_social_buttons(
    *,
    supabase_enabled: bool,
    client_id: str,
    redirect_uri: str,
    state: str,
    scope: str,
    code_challenge: str,
    code_challenge_method: str,
) -> str:
    if not supabase_enabled:
        return ""
    from urllib.parse import urlencode

    base_q = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "scope": scope,
            "code_challenge": code_challenge,
            "code_challenge_method": code_challenge_method,
        }
    )
    return f"""<div class="social-row">
      <a class="btn-social" href="/oauth/supabase/start?provider=google&amp;{base_q}">Google</a>
      <a class="btn-social" href="/oauth/supabase/start?provider=github&amp;{base_q}">GitHub</a>
    </div>
    <div class="divider">or continue with email</div>"""
