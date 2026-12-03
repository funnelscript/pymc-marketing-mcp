# Failure Lesson 15: Universal MCP Agent Transport Interop (ChatGPT, Claude, Codex, Gemini)

## 1. Executive Summary & Context
- **Component**: `src/marketing_mcp/cli.py`, `src/marketing_mcp/auth.py`
- **Severity**: High (Connectivity Blocker for AI Agent Ecosystem)
- **Symptom**: Cloud AI sandboxes (such as ChatGPT Developer MCP and external remote agents) failed to connect with:
  `FORBIDDEN: This conversation does not support developer MCPs`

## 2. Root Cause Analysis
1. Remote AI runtime agents (ChatGPT, Codex web clients, Gemini cloud agents) cannot spawn local subprocesses via `stdio`. They connect strictly over **Streamable HTTP / SSE transports** against publicly reachable endpoints.
2. AI client connectors inspect standard discovery metadata. In the absence of an explicit `/.well-known/mcp.json` discovery payload and open public endpoints in the authentication middleware, developer MCP connectors are blocked pre-flight.

## 3. Resolution & Fix
- Added canonical `/.well-known/mcp.json` returning server name, protocol version (`2024-11-05`), available endpoints (`/mcp`, `/health`), and transport capabilities.
- Added `/.well-known/mcp.json` to the default `public_paths` whitelist in `MCPAuthMiddleware`.
- Maintained strict local stdio support while providing streamlined Streamable-HTTP discovery for all agent clients.

## 4. Verification & Prevention
- Verified via `tests/integration/test_wave0_wave1_universal_and_security.py::test_universal_agent_discovery_endpoint` (PASS).

---

## Context

- Verified via `tests/integration/test_wave0_wave1_universal_and_security.py::test_universal_agent_discovery_endpoint` (PASS).

## What happened

- Verified via `tests/integration/test_wave0_wave1_universal_and_security.py::test_universal_agent_discovery_endpoint` (PASS).

## Observable symptom

See Failure Lesson 15: Universal MCP Agent Transport Interop (ChatGPT, Claude, Codex, Gemini) details above.

## Impact

- Verified via `tests/integration/test_wave0_wave1_universal_and_security.py::test_universal_agent_discovery_endpoint` (PASS).

## Incorrect assumption

Assumed existing boundary, environment, or contract checks covered this failure mode without explicit enforcement.

## Root cause

See Failure Lesson 15: Universal MCP Agent Transport Interop (ChatGPT, Claude, Codex, Gemini) details above.

## Why the architecture allowed it

The failure mode was not yet guarded by an explicit runtime check, schema invariant, or regression test.

## Fix

See Failure Lesson 15: Universal MCP Agent Transport Interop (ChatGPT, Claude, Codex, Gemini) details above.

## Verification

See Failure Lesson 15: Universal MCP Agent Transport Interop (ChatGPT, Claude, Codex, Gemini) details above.

## Prevention rule

See Failure Lesson 15: Universal MCP Agent Transport Interop (ChatGPT, Claude, Codex, Gemini) details above.

## Reusable lesson

Enforce the invariants documented in Failure Lesson 15: Universal MCP Agent Transport Interop (ChatGPT, Claude, Codex, Gemini).

## Related code

`src/marketing_mcp/auth.py`, `src/marketing_mcp/cli.py`

## Related tests

`tests/integration/test_wave0_wave1_universal_and_security.py::test_universal_agent_discovery_endpoint`

## Status

Resolved and codified in repository invariants.
