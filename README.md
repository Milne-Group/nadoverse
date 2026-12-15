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

Start here if you've never installed a command-line tool. You don't need Git, an
AI account, or any sequencing data for this example.

### 1. Download nadoverse and open a terminal

1. [Download the ZIP](https://github.com/Milne-Group/nadoverse/archive/refs/heads/main.zip).
   Extract it and open the extracted `nadoverse-main` folder. Check that it
   contains `pyproject.toml`.
2. Open a terminal in that folder:
   - **Windows:** In File Explorer, click the address bar, type `powershell`,
     and press Enter.
   - **macOS:** Open **Terminal** from Spotlight. Type `cd` followed by a space,
     drag the extracted folder from Finder into Terminal, and press Return.
   - **Linux:** In your file manager, look for **Open in Terminal** in the
     folder's context menu. Or use `cd` with the extracted folder's path.
3. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) using
   the instructions for your operating system. uv installs Python for you in
   the next step, if needed. If your terminal doesn't recognise `uv` after
   installing, open a new terminal in the same folder and try `uv --version`.

### 2. Install PlotNado and check that it works

In that terminal, copy one line at a time and press Enter after each one:

```sh
uv venv --python 3.12
uv pip install ".[plotnado]"
```

The first command creates a private Python environment in the project folder.
The second installs nadoverse plus PlotNado, a tool for drawing genomic tracks.
Keep the quotes around `".[plotnado]"`.

**macOS / Linux:**

```sh
.venv/bin/nado doctor
.venv/bin/nado plot -- --help
```

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\nado.exe doctor
.\.venv\Scripts\nado.exe plot -- --help
```

In the first command's table, **PlotNado** should show a check mark. It's normal
for the other tools to show a cross: you haven't installed them. The second
command should show PlotNado's help text. It doesn't run an analysis.

**If something goes wrong:** If uv says it can't find the project, check that
your terminal is in the extracted folder containing `pyproject.toml`. If the
install fails, fix that error before running the checks. On a managed computer
or cluster, ask your IT or HPC support team where software may be installed
rather than using administrator privileges.

Already have a Python 3.12 or 3.13 environment? You can install there instead
with `uv pip install ".[plotnado]"` or `python -m pip install ".[plotnado]"`,
then run `nado doctor` from that active environment. Scripts can use
`nado doctor --json`.

## Connect an agent

If you use Codex, Claude Code, or VS Code, the [step-by-step MCP setup
guide](docs/mcp.md) shows how to connect your app and check that it can see the
tools. MCP is the connection between the app and nadoverse. If you only use
nadoverse from the terminal, you can skip it.

If your files are on a computing cluster, start with the [HPC guide](docs/hpc.md)
and your site's help desk. You can keep the agent on your workstation while
the tools run on the cluster.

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
