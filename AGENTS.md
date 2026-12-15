# nadoverse agent guide

## Run an analysis

1. **Discover the environment.** Call `list_nado_tools` over MCP or
   `nado doctor --json` in the execution environment. Use the live MCP schemas
   or the native CLI help for arguments; the [tool reference](docs/tools.md) is
   an index, not an argument specification. If an extra is missing, report the
   install hint for the server's environment; don't install it on the client.
2. **Locate inputs and plan outputs.** Use absolute paths on the execution host;
   a workstation path is not necessarily visible on the cluster. Check the
   requested input files and reference build before running an analysis. Put
   outputs in a fresh location unless the user has asked to replace old results.
3. **Preview before doing expensive work.** Use a dry run if the tool supports
   one. For long or resource-heavy jobs, use the site's scheduler instead of a
   synchronous MCP call on a login node. Don't treat a dry run, job submission,
   or existing output files as proof a job succeeded.
4. **Verify and report.** Check the exit status or scheduler result and expected
   outputs. Return the output paths, job ID if applicable, and any failures or
   unresolved assumptions. Avoid returning input records when a summary or file
   path will do.

See [MCP client setup](docs/mcp.md) and [HPC setup](docs/hpc.md). When using SSH,
the tools operate with the cluster account's permissions and tool results go
back to the client; respect the project's data-handling rules.

## Change the repository

- Use Python 3.12 or 3.13. Run
  `uv sync --locked --extra dev --extra mcp` and `uv run --no-sync pytest`.
  Tests include a real MCP stdio handshake and fake analysis commands; they
  don't require all analysis extras.
- Keep optional tool metadata in [registry.py](src/nadoverse/registry.py).
  Import optional analysis libraries inside tool calls so discovery and server
  startup work with only the MCP extra.
- Treat CLI commands and MCP tool names, arguments, and result shapes as public
  interfaces. Keep stdout reserved for MCP messages and prevent tool subprocesses
  from reading protocol stdin. Update the user guide or tool reference when
  changing setup instructions or tool behavior.
