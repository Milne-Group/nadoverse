# Connect nadoverse to your AI app

First complete the [README quick start](../README.md#quick-start). Keep your
terminal open in the same nadoverse folder. These instructions are for a local
app such as Codex, Claude Code, or VS Code. For a cluster, see [HPC setup](hpc.md).

## 1. Install the connection

Run this in the terminal, not in the AI chat:

```sh
uv pip install ".[mcp,plotnado]"
```

This adds the MCP server (the program your AI app talks to) to the same
environment as PlotNado. You don't need to start the server yourself: the app
starts it using the configuration in the next step.

## 2. Configure your app

Run **only the command for your app**. For Windows PowerShell, use the matching
command in the right column.

| App | macOS / Linux | Windows PowerShell |
| --- | --- | --- |
| Codex | `.venv/bin/nado mcp-config codex` | `.\.venv\Scripts\nado.exe mcp-config codex` |
| Claude Code | `.venv/bin/nado mcp-config claude` | `.\.venv\Scripts\nado.exe mcp-config claude` |
| VS Code | `.venv/bin/nado mcp-config vscode` | `.\.venv\Scripts\nado.exe mcp-config vscode` |

The command prints settings that contain the location of your installation.
Copy those settings, not the command itself. Don't share the generated settings
with colleagues: their installation path will be different.

### Codex

Open `~/.codex/config.toml` in a text editor (on Windows, look for
`.codex\config.toml` inside your user folder, for example
`C:\Users\your-name`). The `~` means your home folder. If you haven't set
up Codex before, see the [Codex MCP guide](https://developers.openai.com/codex/mcp)
for how to open its MCP settings or create the configuration file.

Paste the generated block at the end of the file on a new line. If there is
already a `[mcp_servers.nadoverse]` block, replace that block rather than
adding a second one. Save the file, then restart Codex.

### Claude Code

Open the folder where you want to use Claude Code. Create a plain-text file
named `.mcp.json` in that folder (not `.mcp.json.txt`). If it's a new file,
paste the entire output and save. If it already has a `"mcpServers"` section,
add only the `"nadoverse": { … }` entry inside that section. Keep any other
entries and separate them with a comma. Open Claude Code in that folder and
approve the MCP server if prompted. See the
[Claude Code MCP guide](https://code.claude.com/docs/en/mcp) for other scopes.

### VS Code

Press **Ctrl+Shift+P** (Windows/Linux) or **Cmd+Shift+P** (Mac). Search for
**MCP: Open User Configuration** and open it. If the file is blank or contains
only `{}`, replace its contents with the whole generated output. If it has a
`"servers"` section, add only the `"nadoverse": { … }` entry inside that
section, separated from any other entries with a comma. Save the file. Then
use **MCP: List Servers** in the same menu to find and start nadoverse. See
the [VS Code MCP guide](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
for other configuration locations.

## 3. Check the connection

In the AI app, ask: **“Call `list_nado_tools` and tell me whether PlotNado is
installed. Don't run an analysis yet.”** If the app reports that PlotNado is
installed, the connection works. It's normal to see other tools marked as
not installed.

If the app can't find the server, check that you used the command for that app
and saved its settings in the right place. If you moved or renamed the
nadoverse folder, generate the settings again from the new location.
If the server connects but a tool is missing, install that tool's extra in
the server's environment and restart the connection.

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
