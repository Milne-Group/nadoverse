# Working on nadoverse

- Use Python 3.12 or 3.13. Start with `uv sync --locked --extra dev --extra mcp`
  and `uv run --no-sync pytest`. The test suite has a real stdio handshake and
  uses fakes for analysis commands; it doesn't require all the analysis extras.
- Keep optional tool metadata in `src/nadoverse/registry.py`. Keep optional
  analysis imports inside tool invocations so MCP starts with only the MCP extra.
- Treat tool names, parameters and result shapes as client APIs. Keep stdout
  reserved for MCP traffic in stdio mode and keep CLI subprocesses detached from
  protocol stdin. Do not assume the client's filesystem is the server's filesystem.
- Start an analysis session with `list_nado_tools` (MCP) or `nado doctor --json`
  (CLI). Use absolute paths on the execution host and a fresh output location.
  See `docs/mcp.md` for client setup and `docs/hpc.md` for SSH and batch execution.
