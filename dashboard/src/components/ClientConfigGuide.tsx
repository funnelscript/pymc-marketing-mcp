import React, { useState } from 'react';
import { Copy, Check } from 'lucide-react';

interface ClientConfigGuideProps {
  apiKey: string;
  serverUrl?: string;
}

const DEFAULT_SERVER_URL = 'https://pymc-marketing-mcp-uk3vf3u3eq-uc.a.run.app/mcp';

export const ClientConfigGuide: React.FC<ClientConfigGuideProps> = ({
  apiKey,
  serverUrl = DEFAULT_SERVER_URL,
}) => {
  const [activeTab, setActiveTab] = useState<
    'claude' | 'chatgpt' | 'codex' | 'antigravity' | 'gemini' | 'opencode' | 'kimi' | 'minimax' | 'deepseek' | 'anything'
  >('claude');
  const [copied, setCopied] = useState(false);

  const displayKey = apiKey || 'YOUR_API_KEY_HERE';

  const configs = {
    claude: {
      title: 'Claude (Chat / Code / Cowork)',
      file: 'Claude Connectors (OAuth 2.1) or Claude Code CLI',
      pathText: 'Claude Code CLI:',
      code: `# Claude Code CLI:\nclaude mcp add --transport http pymc-marketing ${serverUrl} --header "Authorization: Bearer ${displayKey}"\n\n# Claude Chat / Cowork (OAuth 2.1):\n# Add Custom Connector URL: ${serverUrl}`,
    },
    chatgpt: {
      title: 'ChatGPT (Chat / Work)',
      file: 'Settings → Connectors → Custom MCP',
      pathText: 'OAuth 2.1 Streamable HTTP URL:',
      code: JSON.stringify(
        {
          name: 'PyMC Marketing MCP',
          url: serverUrl,
          authentication: 'OAuth 2.1 (Auto-Discovery)',
        },
        null,
        2
      ),
    },
    codex: {
      title: 'Codex',
      file: '~/.codex/config.toml or CLI',
      pathText: 'Codex CLI:',
      code: `codex mcp add pymc-marketing --url ${serverUrl}`,
    },
    antigravity: {
      title: 'Antigravity',
      file: 'mcp_config.json',
      pathText: 'Antigravity MCP Configuration:',
      code: JSON.stringify(
        {
          mcpServers: {
            'pymc-marketing': {
              serverUrl,
              headers: { Authorization: `Bearer ${displayKey}` },
            },
          },
        },
        null,
        2
      ),
    },
    gemini: {
      title: 'Gemini (Chat / Spark / CLI)',
      file: '~/.gemini/settings.json',
      pathText: 'Gemini CLI:',
      code: `gemini mcp add pymc-marketing ${serverUrl} --transport http`,
    },
    opencode: {
      title: 'OpenCode',
      file: 'opencode.json',
      pathText: 'OpenCode Remote MCP:',
      code: JSON.stringify(
        {
          mcp: {
            'pymc-marketing': {
              type: 'remote',
              url: serverUrl,
              oauth: true,
            },
          },
        },
        null,
        2
      ),
    },
    kimi: {
      title: 'Kimi (Code / Work)',
      file: 'mcp.json',
      pathText: 'Kimi MCP Configuration:',
      code: JSON.stringify(
        {
          mcpServers: {
            'pymc-marketing': {
              type: 'http',
              url: serverUrl,
              headers: { Authorization: `Bearer ${displayKey}` },
            },
          },
        },
        null,
        2
      ),
    },
    minimax: {
      title: 'Minimax',
      file: 'mcp.json',
      pathText: 'Minimax Streamable HTTP:',
      code: JSON.stringify(
        {
          mcpServers: {
            'pymc-marketing': {
              transport: 'streamable-http',
              url: serverUrl,
              headers: { Authorization: `Bearer ${displayKey}` },
            },
          },
        },
        null,
        2
      ),
    },
    deepseek: {
      title: 'DeepSeek',
      file: 'mcp.json',
      pathText: 'DeepSeek MCP Configuration:',
      code: JSON.stringify(
        {
          mcpServers: {
            'pymc-marketing': {
              url: serverUrl,
              headers: { Authorization: `Bearer ${displayKey}` },
            },
          },
        },
        null,
        2
      ),
    },
    anything: {
      title: 'Anything / Universal',
      file: 'mcp.json (mcp-remote bridge)',
      pathText: 'Universal bridge for AnythingLLM, Cursor, Windsurf, or any MCP client:',
      code: JSON.stringify(
        {
          mcpServers: {
            'pymc-marketing': {
              command: 'npx',
              args: ['-y', 'mcp-remote', serverUrl, '--header', `Authorization: Bearer ${displayKey}`],
            },
          },
        },
        null,
        2
      ),
    },
  };

  const current = configs[activeTab];

  const handleCopy = () => {
    navigator.clipboard.writeText(current.code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="bg-zinc-900/40 border border-zinc-800/80 rounded-xl p-5">
      <div className="flex flex-col gap-3 mb-4">
        <div>
          <h2 className="text-sm font-semibold text-zinc-100 tracking-tight">AI Client Connection Snippets</h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            OAuth 2.1 zero-key connectors &amp; Bearer manifests for all major AI tools.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1 bg-zinc-950 p-1 rounded-lg border border-zinc-800">
          {(Object.keys(configs) as Array<keyof typeof configs>).map((key) => {
            const tab = configs[key];
            const isActive = activeTab === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setActiveTab(key)}
                className={`px-2.5 py-1 text-[11px] font-medium rounded-md transition-colors ${
                  isActive
                    ? 'bg-zinc-800 text-zinc-100 shadow-sm'
                    : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-900'
                }`}
              >
                {tab.title}
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex items-center justify-between text-[11px] text-zinc-400 mb-2 font-mono">
        <span>{current.pathText}</span>
        <span className="text-zinc-500">{current.file}</span>
      </div>

      <div className="relative">
        <pre className="bg-zinc-950 border border-zinc-800/90 rounded-lg p-3.5 text-xs text-zinc-300 font-mono overflow-x-auto leading-relaxed">
          <code>{current.code}</code>
        </pre>

        <button
          type="button"
          onClick={handleCopy}
          className="absolute top-2.5 right-2.5 p-1.5 rounded-md bg-zinc-900 hover:bg-zinc-800 border border-zinc-700 text-zinc-300 transition-colors"
          title="Copy configuration"
        >
          {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
        </button>
      </div>
    </div>
  );
};
