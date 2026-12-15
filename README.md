# nadoverse

Install the *Nado bioinformatics tools you need, use them from a single command
line, or connect them to an AI agent through the Model Context Protocol (MCP).
You don't need to install the whole toolkit.

| I want to… | Start here |
| --- | --- |
| Run a tool from my terminal | [Install and check your setup](#quick-start) |
| Connect Codex, Claude Code, or VS Code | [Connect an agent](#connect-an-agent) |
| Keep my data and compute on HPC | [HPC setup: SSH, offline installs and Slurm](docs/hpc.md) |
| Find a tool by input or task | [Choose your tools](#choose-your-tools) |

## Quick start

Use Python **3.12** (recommended) or **3.13**, and install
[uv](https://docs.astral.sh/uv/getting-started/installation/). This example
installs PlotNado into its own environment and checks the setup without needing
any data:

```sh
git clone https://github.com/Milne-Group/nadoverse.git
cd nadoverse
uv venv --python 3.12
uv pip install ".[plotnado]"
.venv/bin/nado doctor
.venv/bin/nado plot -- --help
```

On Windows, use `.venv\Scripts\nado.exe` instead of `.venv/bin/nado`.
If you already have an active Python 3.12 virtual environment or Conda
environment, skip `uv venv` and use its `nado` command after installing.
No uv? In an active virtual environment, `python -m pip install ".[plotnado]"`
installs the same extra.

Use `nado doctor --json` in scripts. The report distinguishes installed Python
distributions from CLI executables; it doesn't test whether an analysis can run
with your particular inputs or system dependencies.

## Connect an agent

From the same checkout and environment, install MCP support alongside the extras
you want to expose:

```sh
uv pip install ".[mcp,plotnado]"
.venv/bin/nado mcp-config codex
```

Replace `codex` with `claude` or `vscode` as needed. The command prints a
configuration snippet; it doesn't change client settings. See
[where to paste it and how to verify the connection](docs/mcp.md).

**First request to the agent:** “Call `list_nado_tools` and tell me which tools
are installed. Don't run an analysis yet.” This confirms the connection and
which extras are available. See the [MCP tool reference](docs/tools.md) for
tool names and the [agent guide](AGENTS.md) for how to use them.

When your data is on a cluster, you can keep the agent on your workstation and
launch nadoverse over SSH without exposing an HTTP port. Use the scheduler for
long jobs rather than leaving an MCP call open. See the [HPC guide](docs/hpc.md).

## Choose your tools

Replace `plotnado` in the install command with one or more extras, for example
`uv pip install ".[plotnado,quantnado]"`.

| Task | Install extra | Entry point |
| --- | --- | --- |
| Run genomics workflows from sequencing reads | [`seqnado`](https://github.com/Milne-Group/SeqNado) | `nado seq` |
| Plot genomic tracks from BigWig, BED, or a template | [`plotnado`](https://github.com/Milne-Group/PlotNado) | `nado plot` |
| Build a UCSC track hub | [`tracknado`](https://github.com/Milne-Group/TrackNado) | `nado track` |
| Filter BAMs or generate coverage tracks | [`bamnado`](https://github.com/Milne-Group/BamNado) | `bamnado` |
| Store, summarise, and plot genomic signal | [`quantnado`](https://github.com/Milne-Group/QuantNado) | `nado quant` |
| Process Micro-Capture-C data | [`mccnado`](https://github.com/alsmith151/MCCNado) | Python / MCP |
| Predict TF binding from epigenomic cofactors | [`tabnado`](https://github.com/Milne-Group/TabNado) | `nado tab` |
| Work with sequence-to-function modelling datasets | [`regulonado`](https://github.com/alsmith151/ReguloNado) | `nado regulo` |

- `.[all]` installs the first six extras; it doesn't include `mcp`, `tabnado`,
  or `regulonado`.
- TabNado requires Python 3.12 and isn't available on Intel macOS.
- ReguloNado requires Python 3.12 and installs from GitHub. Use a separate
  environment from SeqNado (including `all`) because they require different
  Pandera versions.
- For native CLI flags, use `--` to pass them through nado, for example
  `nado plot -- --help`.

## Develop

```sh
uv sync --locked --extra dev --extra mcp
uv run --no-sync pytest
```

The tests include a real MCP stdio handshake and don't require the analysis
extras. See [AGENTS.md](AGENTS.md) for integration and compatibility guidance.
