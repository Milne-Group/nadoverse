# Connect an MCP client

From the nadoverse checkout, install the server and the analysis packages you need
in the **same** environment. This example installs PlotNado; omit it to try
discovery without installing an analysis package.

```sh
uv venv --python 3.12
uv pip install ".[mcp,plotnado]"
.venv/bin/nado doctor --json
```

On Windows use `.venv\Scripts\nado.exe` in place of `.venv/bin/nado`.

Run the command for your client and merge the output into its existing
configuration. The generator uses the environment's absolute interpreter path,
so the client doesn't need an activated shell. It never edits client files.

| Client | Generate config | Where to merge |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp) | `nado mcp-config codex` | User `~/.codex/config.toml`, or trusted project `.codex/config.toml` |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `nado mcp-config claude` | Project-root `.mcp.json` (`mcpServers`); for a private local registration use `claude mcp add --scope local --transport stdio nadoverse -- /absolute/path/to/.venv/bin/nadoverse-mcp --transport stdio` |
| [VS Code editor-managed MCP](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | `nado mcp-config vscode` | User MCP configuration or workspace `.vscode/mcp.json` (`servers`) |

Run `nado` from the environment you installed, for example
`.venv/bin/nado mcp-config codex`. Don't commit snippets containing personal
absolute paths. Reload the client, enable the server if prompted, and ask
it to call `list_nado_tools` and report which packages are installed. An
empty analysis environment is valid: tool schemas are listed even if their
optional package isn't installed. Discovery reports distribution metadata and
CLI paths; it does not load optional libraries or validate native dependencies.

For analysis, use absolute input and output paths **on the server's machine**.
Choose output locations that don't overwrite existing results. Use the tool's
dry-run option where available. Keep long-running work in your scheduler instead
of waiting for it in a client tool call.

### Streamable HTTP for local debugging

```sh
.venv/bin/nadoverse-mcp --transport streamable-http --port 8080
```

Point an HTTP-capable client at `http://127.0.0.1:8080/mcp`. The legacy
`MCP_TRANSPORT=http` and `PORT` settings still work; HTTP now binds to loopback
rather than all interfaces. The server does not authenticate HTTP clients. Do not
use this mode on a shared node or expose it via a public reverse proxy. Use
[stdio over SSH](hpc.md) on HPC instead.

See the [MCP transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
for the distinction between stdio and Streamable HTTP.
