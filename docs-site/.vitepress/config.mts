import { createRequire } from 'node:module'
import { defineConfig } from 'vitepress'

const require = createRequire(import.meta.url)
const base = process.env.DOCS_BASE ?? '/pymc-marketing-mcp/'

export default defineConfig({
  title: 'PyMC Marketing MCP',
  description: 'Decision-safe Bayesian marketing science for MCP-compatible agents',
  srcDir: '../docs/guide',
  base,
  cleanUrls: false,
  rewrites: {
    'README.md': 'index.md',
  },
  vite: {
    resolve: {
      alias: {
        'vue/server-renderer': require.resolve('vue/server-renderer'),
        vue: require.resolve('vue/dist/vue.runtime.esm-bundler.js'),
      },
    },
  },
  head: [
    ['meta', { name: 'theme-color', content: '#6366f1' }],
  ],
  themeConfig: {
    siteTitle: 'PyMC Marketing MCP',
    search: {
      provider: 'local',
    },
    nav: [
      { text: 'Guide', link: '/01-getting-started/01-what-is-pymc-marketing-mcp' },
      { text: 'Workflows', link: '/03-workflows-zero-to-hero/01-dataset-readiness' },
      { text: 'Reference', link: '/04-reference/01-tools-reference' },
      { text: 'Operations', link: '/05-operations-and-security/01-security-and-auth' },
    ],
    sidebar: [
      {
        text: '01. Getting Started',
        items: [
          { text: 'What is PyMC Marketing MCP?', link: '/01-getting-started/01-what-is-pymc-marketing-mcp' },
          { text: 'Installation & Quickstart', link: '/01-getting-started/02-installation-and-quickstart' },
          { text: 'Connecting MCP Clients', link: '/01-getting-started/03-connecting-mcp-clients' },
        ],
      },
      {
        text: '02. Core Concepts',
        items: [
          { text: 'Architecture Overview', link: '/02-core-concepts/01-architecture-overview' },
          { text: 'Decision Safety & Gates', link: '/02-core-concepts/02-decision-safety-and-gates' },
          { text: 'Async Jobs & Resilience', link: '/02-core-concepts/03-async-jobs-and-resilience' },
        ],
      },
      {
        text: '03. Workflows: Zero to Hero',
        items: [
          { text: 'Dataset Readiness', link: '/03-workflows-zero-to-hero/01-dataset-readiness' },
          { text: 'MMM End to End', link: '/03-workflows-zero-to-hero/02-mmm-end-to-end' },
          { text: 'Calibration & Forecasting', link: '/03-workflows-zero-to-hero/03-calibration-and-forecasting' },
          { text: 'CLV & Customer Analytics', link: '/03-workflows-zero-to-hero/04-clv-customer-analytics' },
          { text: 'Visualization & Artifacts', link: '/03-workflows-zero-to-hero/05-visualization-and-artifacts' },
        ],
      },
      {
        text: '04. Reference',
        items: [
          { text: 'Tools Reference', link: '/04-reference/01-tools-reference' },
          { text: 'Resources Reference', link: '/04-reference/02-resources-reference' },
          { text: 'CLI & Environment Variables', link: '/04-reference/03-cli-and-env-vars' },
          { text: 'Agent Skill Pack', link: '/04-reference/04-agent-skill-pack' },
        ],
      },
      {
        text: '05. Operations & Security',
        items: [
          { text: 'Security & Authentication', link: '/05-operations-and-security/01-security-and-auth' },
          { text: 'Cloud Run Deployment', link: '/05-operations-and-security/02-cloud-run-deployment' },
          { text: 'Troubleshooting & FAQ', link: '/05-operations-and-security/03-troubleshooting-and-faq' },
        ],
      },
      {
        text: '06. Contributing',
        items: [
          { text: 'Development Setup & Testing', link: '/06-contributing/01-dev-setup-and-testing' },
          { text: 'Rust Accelerator', link: '/06-contributing/02-rust-accelerator' },
        ],
      },
    ],
    socialLinks: [
      { icon: 'github', link: 'https://github.com/funnelscript/pymc-marketing-mcp' },
    ],
    editLink: {
      pattern: 'https://github.com/funnelscript/pymc-marketing-mcp/edit/main/docs/guide/:path',
      text: 'Edit this page on GitHub',
    },
    footer: {
      message: 'Released under the Apache-2.0 License. Theme tokens: 21st.dev Clean Slate.',
      copyright: 'PyMC Marketing MCP Contributors',
    },
    outline: {
      level: [2, 3],
    },
  },
})
