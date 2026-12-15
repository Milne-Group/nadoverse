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

Use **Linux or macOS**. The example has been tested on Apple Silicon; individual
tools have their own platform and hardware requirements. Native Windows is not a
supported setup for the toolkit. If you're on Windows, use a Linux workstation
or connect to a Linux server through the [HPC guide](docs/hpc.md).

### 1. Open a terminal and install uv

- **macOS:** Press **Command–Space**, type **Terminal**, and press Return.
- **Linux:** Open **Terminal** from your applications menu.

Follow the [uv installation instructions](https://docs.astral.sh/uv/getting-started/installation/)
for your operating system. If `uv --version` isn't recognised after installing,
close the terminal and open it again. You don't need to install Python separately:
uv can download Python 3.12 for you.

### 2. Install PlotNado and check that it works

In that terminal, copy one line at a time and press Enter after each one:

```sh
mkdir nado-tools
cd nado-tools
uv venv --python 3.12
uv pip install "nadoverse[plotnado] @ https://github.com/Milne-Group/nadoverse/archive/refs/heads/main.tar.gz"
```

The first two commands make and open a folder for this installation. The third
sets up a private Python environment in that folder. nadoverse is not yet on
PyPI, so the last command installs it directly from GitHub alongside PlotNado.
There's no archive for you to download or unpack. Keep the quotes around the
package and URL.

```sh
.venv/bin/nado doctor
.venv/bin/nado plot -- --help
```

In the first command's table, **PlotNado** should show a check mark. It's normal
for the other tools to show a cross: you haven't installed them. The second
command should show PlotNado's help text. It doesn't run an analysis.

**If something goes wrong:** If uv can't find a virtual environment, check that
you ran `uv venv --python 3.12` and are still in the `nado-tools` folder. If the
install fails, fix that error before running the checks. On a managed computer
or cluster, ask your IT or HPC support team where software may be installed
rather than using administrator privileges.

Already have a Python 3.12 or 3.13 environment? Run the install command above
in that environment without creating a new one. You can also use
`python -m pip install` in place of `uv pip install` there.

## Connect an agent

If you use Codex, Claude Code, or VS Code, the [step-by-step MCP setup
guide](docs/mcp.md) shows how to connect your app and check that it can see the
tools. MCP is the connection between the app and nadoverse. If you only use
nadoverse from the terminal, you can skip it.

If your files are on a computing cluster, start with the [HPC guide](docs/hpc.md)
and your site's help desk. You can keep the agent on your workstation while
the tools run on the cluster.

## Choose your tools

Replace `plotnado` inside the brackets of the install command with an extra from
the table, or separate multiple extras with commas (for example,
`nadoverse[plotnado,quantnado]`).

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

See [platform and container support](docs/platforms.md) before choosing a tool
for a different machine or cluster.

## Develop

For development, clone the repository instead of using the quick start above.

```sh
uv sync --locked --extra dev --extra mcp
uv run --no-sync pytest
```

The tests include a real MCP stdio handshake and don't require the analysis
extras. See [AGENTS.md](AGENTS.md) for integration and compatibility guidance.
