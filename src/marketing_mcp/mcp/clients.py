"""Registry of supported AI MCP clients, OAuth redirect validation, and setup snippets."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

ALLOWED_REDIRECT_EXACT_HOSTS: frozenset[str] = frozenset(
    {
        # ChatGPT & Codex
        "chatgpt.com",
        "chat.openai.com",
        "platform.openai.com",
        "codex.openai.com",
        "auth.openai.com",
        "openai.com",
        # Claude (Chat, Code, Cowork)
        "claude.ai",
        "claude.com",
        "console.anthropic.com",
        # Antigravity & Gemini (Chat, Spark, AI Studio, IDX)
        "antigravity.google",
        "gemini.google.com",
        "aistudio.google.com",
        "makersuite.google.com",
        "spark.google.com",
        "idx.google.com",
        "accounts.google.com",
        # OpenCode, Kimi, Minimax, DeepSeek, Anything & IDEs
        "opencode.ai",
        "app.opencode.ai",
        "kimi.com",
        "kimi.moonshot.cn",
        "platform.moonshot.cn",
        "minimaxi.com",
        "minimax.io",
        "chat.minimaxi.com",
        "platform.minimaxi.com",
        "deepseek.com",
        "chat.deepseek.com",
        "platform.deepseek.com",
        "anythingllm.com",
        "useanything.com",
        "cursor.sh",
        "cursor.com",
        "windsurf.com",
        "codeium.com",
        "zed.dev",
        "vscode.dev",
        "insiders.vscode.dev",
        # Localhost callbacks for CLI / desktop tools
        "localhost",
        "127.0.0.1",
        "::1",
    }
)

ALLOWED_REDIRECT_SUFFIXES: tuple[str, ...] = (
    ".antigravity.google",
    ".openai.com",
    ".anthropic.com",
    ".claude.ai",
    ".claude.com",
    ".moonshot.cn",
    ".minimaxi.com",
    ".minimax.io",
    ".deepseek.com",
    ".opencode.ai",
    ".cursor.com",
    ".windsurf.com",
)

ALLOWED_DESKTOP_SCHEMES: frozenset[str] = frozenset(
    {
        "antigravity",
        "anythingllm",
        "claude",
        "codex",
        "cursor",
        "gemini",
        "kimi",
        "opencode",
        "vscode",
        "vscode-insiders",
        "windsurf",
        "zed",
    }
)

PRE_REGISTERED_CLIENT_PREFIXES: tuple[str, ...] = (
    "pymc-marketing-mcp-client",
    "prepilot-",
    "claude-",
    "chatgpt-",
    "codex-",
    "antigravity-",
    "gemini-",
    "opencode-",
    "kimi-",
    "minimax-",
    "deepseek-",
    "anything-",
    "cursor-",
)


def is_allowed_redirect_uri(uri: str) -> bool:
    """Validate an OAuth redirect URI against known AI clients and localhost."""
    try:
        parsed = urlparse(uri)
    except Exception:
        return False

    scheme = (parsed.scheme or "").lower()
    if scheme in ALLOWED_DESKTOP_SCHEMES:
        return bool(parsed.netloc or parsed.path)

    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if host in {"localhost", "127.0.0.1", "::1"}:
        return scheme in {"http", "https"}
    if scheme != "https":
        return False
    if host in ALLOWED_REDIRECT_EXACT_HOSTS:
        return True
    return any(host.endswith(suffix) for suffix in ALLOWED_REDIRECT_SUFFIXES)


def resolve_client_brand(client_name: str, redirect_uri: str) -> str:
    """Infer a friendly AI client label for the OAuth consent screen."""
    combined = f"{client_name} {redirect_uri}".lower()
    brand_map = (
        ("claude", "Claude"),
        ("anthropic", "Claude"),
        ("codex", "Codex"),
        ("chatgpt", "ChatGPT"),
        ("openai", "ChatGPT"),
        ("antigravity", "Antigravity"),
        ("spark", "Gemini Spark"),
        ("aistudio", "Gemini AI Studio"),
        ("gemini", "Gemini"),
        ("opencode", "OpenCode"),
        ("kimi", "Kimi"),
        ("moonshot", "Kimi"),
        ("minimax", "Minimax"),
        ("deepseek", "DeepSeek"),
        ("anything", "AnythingLLM"),
        ("cursor", "Cursor"),
        ("windsurf", "Windsurf"),
    )
    for needle, label in brand_map:
        if needle in combined:
            return label
    return client_name or "AI Client"


def build_supported_clients(mcp_url: str, api_key_placeholder: str = "YOUR_API_KEY") -> list[dict[str, Any]]:
    """Return setup manifests for every supported AI tool and agent runtime."""
    return [
        {
            "id": "claude",
            "name": "Claude",
            "variants": ["Claude Chat", "Claude Code", "Claude Cowork"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Zero-key OAuth 2.1 in Claude Connectors / Cowork, or one-line CLI add for Claude Code.",
            "cli_command": f'claude mcp add --transport http pymc-marketing {mcp_url} --header "Authorization: Bearer {api_key_placeholder}"',
            "json_config": {
                "mcpServers": {
                    "pymc-marketing": {
                        "type": "http",
                        "url": mcp_url,
                    }
                }
            },
        },
        {
            "id": "chatgpt",
            "name": "ChatGPT",
            "variants": ["ChatGPT Chat", "ChatGPT Work"],
            "auth_mode": "oauth",
            "oauth_supported": True,
            "summary": "Add as a Custom MCP Connector in ChatGPT / ChatGPT Work with OAuth 2.1 + PKCE.",
            "json_config": {
                "name": "PyMC Marketing MCP",
                "url": mcp_url,
                "authentication": "oauth2",
            },
        },
        {
            "id": "codex",
            "name": "Codex",
            "variants": ["Codex CLI", "Codex App"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Supports Streamable HTTP OAuth or Bearer token in ~/.codex/config.toml.",
            "cli_command": f"codex mcp add pymc-marketing --url {mcp_url}",
            "json_config": {
                "mcp_servers": {
                    "pymc-marketing": {
                        "url": mcp_url,
                        "bearer_token_env_var": "PYMC_MCP_API_KEY",
                    }
                }
            },
        },
        {
            "id": "antigravity",
            "name": "Antigravity",
            "variants": ["Antigravity IDE", "Antigravity Agent"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Native Streamable HTTP MCP endpoint with OAuth or Bearer header.",
            "json_config": {
                "mcpServers": {
                    "pymc-marketing": {
                        "serverUrl": mcp_url,
                        "headers": {"Authorization": f"Bearer {api_key_placeholder}"},
                    }
                }
            },
        },
        {
            "id": "gemini",
            "name": "Gemini",
            "variants": ["Gemini Chat", "Gemini Spark", "Gemini CLI"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Works with Gemini CLI, AI Studio / Spark, and Gemini Chat MCP connectors.",
            "cli_command": f"gemini mcp add pymc-marketing {mcp_url} --transport http",
            "json_config": {
                "mcpServers": {
                    "pymc-marketing": {
                        "httpUrl": mcp_url,
                        "headers": {"Authorization": f"Bearer {api_key_placeholder}"},
                    }
                }
            },
        },
        {
            "id": "opencode",
            "name": "OpenCode",
            "variants": ["OpenCode CLI", "OpenCode Desktop"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Remote MCP server entry in opencode.json with OAuth or Bearer auth.",
            "json_config": {
                "mcp": {
                    "pymc-marketing": {
                        "type": "remote",
                        "url": mcp_url,
                        "oauth": True,
                    }
                }
            },
        },
        {
            "id": "kimi",
            "name": "Kimi",
            "variants": ["Kimi Chat", "Kimi Code", "Kimi Work"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Add remote HTTP MCP server in Kimi Code / Kimi Work.",
            "json_config": {
                "mcpServers": {
                    "pymc-marketing": {
                        "type": "http",
                        "url": mcp_url,
                        "headers": {"Authorization": f"Bearer {api_key_placeholder}"},
                    }
                }
            },
        },
        {
            "id": "minimax",
            "name": "Minimax",
            "variants": ["Minimax Chat", "Minimax Agent"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Connect Minimax Agent via Streamable HTTP MCP + OAuth or Bearer key.",
            "json_config": {
                "mcpServers": {
                    "pymc-marketing": {
                        "transport": "streamable-http",
                        "url": mcp_url,
                        "headers": {"Authorization": f"Bearer {api_key_placeholder}"},
                    }
                }
            },
        },
        {
            "id": "deepseek",
            "name": "DeepSeek",
            "variants": ["DeepSeek Chat", "DeepSeek Agent"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Compatible with DeepSeek MCP clients & mcp-remote stdio bridge.",
            "json_config": {
                "mcpServers": {
                    "pymc-marketing": {
                        "url": mcp_url,
                        "headers": {"Authorization": f"Bearer {api_key_placeholder}"},
                    }
                }
            },
        },
        {
            "id": "anything",
            "name": "Anything / Universal",
            "variants": ["AnythingLLM", "Cursor", "Windsurf", "Any MCP Client"],
            "auth_mode": "oauth_and_bearer",
            "oauth_supported": True,
            "summary": "Universal Streamable HTTP + mcp-remote bridge for any MCP-compatible tool.",
            "json_config": {
                "mcpServers": {
                    "pymc-marketing": {
                        "command": "npx",
                        "args": [
                            "-y",
                            "mcp-remote",
                            mcp_url,
                            "--header",
                            f"Authorization: Bearer {api_key_placeholder}",
                        ],
                    }
                }
            },
        },
    ]
