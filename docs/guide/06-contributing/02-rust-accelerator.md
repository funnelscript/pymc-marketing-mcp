# Rust accelerator

[Documentation home](../README.md) · Previous: [Development setup and testing](01-dev-setup-and-testing.md)

## Native boundary

The optional `marketing_mcp_fast` crate uses Rust and PyO3 to accelerate selected non-statistical interaction paths. Examples include CSV preflight, admission/framing validation, curve compression and Unicode sparklines. PyMC-Marketing/PyMC remain responsible for statistical computation. Native availability does not prove that a particular hot path actually used it.

The crate declares `cdylib` and `rlib` outputs, an `extension-module` default feature and PyO3 0.29 at the pinned commit. The Dockerfile builds the release library and copies `libmarketing_mcp_fast.so` into the Python accelerator package. The Python loader also checks local release outputs and falls back when native import is unavailable.

## Build locally

Install a compatible Rust toolchain and use the same Python environment as the MCP package. From the repository root:

```bash
uv sync --frozen --extra dev
cargo build --release --manifest-path crates/marketing_mcp_fast/Cargo.toml
uv run python -c 'from marketing_mcp.accelerators import get_engine_info; print(get_engine_info())'
```

Check that `rust_accelerated` is true and `backend` reports `rust-native` for the native case. The loader recognizes Linux `.so` and macOS `.dylib` release candidates. The above build is the repository Dockerfile's Cargo approach adapted to a local invocation; it was not executed in the documentation environment. Check interpreter ABI and platform if loading fails.

## Verify the fallback

```bash
MARKETING_MCP_DISABLE_RUST=1 uv run python -c 'from marketing_mcp.accelerators import get_engine_info; print(get_engine_info())'
```

The expected backend is `python-standard`, with `rust_accelerated` false. Set this variable before Python starts because the loader checks it at import time.

## Test parity and actual usage

Run the relevant native and Python fallback tests from the pinned checkout. Discover test paths before selecting individual tests:

```bash
uv run pytest --collect-only -q -m 'not statistical'
uv run pytest -m 'not statistical' -v
MARKETING_MCP_DISABLE_RUST=1 uv run pytest -m 'not statistical' -v
```

If a native-specific test explicitly requires native availability, run it in the native-enabled environment rather than treating a forced-fallback failure as a parity defect. Compare acceptance/rejection semantics, numeric/display outputs within documented tolerances, edge cases and error behavior. Exercise native admission through actual HTTP requests, then read `get_native_invocation_stats()` or `/health` counters. Counters are process-local and reset on restart. A native serialization helper existing does not demonstrate that the final MCP wire encoder uses Rust.

Do not claim a performance improvement without a controlled benchmark comparing equivalent work, data, concurrency, error rate and environment. Do not claim universal 100% parity unless the evidence covers that scope. Preserve the Python fallback as a supported execution path.

## Related reading

- [Architecture overview](../02-core-concepts/01-architecture-overview.md)
- [Visualization and artifacts](../03-workflows-zero-to-hero/05-visualization-and-artifacts.md)
- [CLI and environment variables](../04-reference/03-cli-and-env-vars.md)
- [Development setup and testing](01-dev-setup-and-testing.md)

## Repository sources

- [`crates/marketing_mcp_fast/Cargo.toml`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/crates/marketing_mcp_fast/Cargo.toml)
- [`Dockerfile`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/Dockerfile)
- [`src/marketing_mcp/accelerators/__init__.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/accelerators/__init__.py)
- [`src/marketing_mcp/mcp/envelope.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/mcp/envelope.py)
- [`src/marketing_mcp/cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/cli.py)

## Next step

[Return to the documentation hub](../README.md)
