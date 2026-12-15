# Platforms and containers

Start with Linux or macOS for a native install. The nadoverse CLI and minimal MCP
server are tested separately from the analysis packages. An installation that
starts the MCP server does not mean every analysis extra works on that machine.

- **Linux:** Use the native install when your tool supports your processor and
  system libraries. On HPC, ask which tools and container runtimes your site
  supports before installing.
- **macOS:** The quick start was tested on Apple Silicon. Check the upstream
  tool's requirements before choosing more extras. TabNado's extra is not
  available on Intel macOS; the project's locked uv development environment
  also excludes Intel macOS.
- **Windows:** Native Windows is not a supported setup for this toolkit. A client
  can run on a separate workstation and connect to a server on Linux. See the
  [HPC guide](hpc.md) for the SSH setup.

On Linux, MCCNado 0.1.5 does not publish a wheel for Python 3.12 or 3.13.
If you install the `mccnado` or `all` extra, pip may try to compile MCCNado.
Its locked Rust dependency fails on Rust 1.97 or newer; the Linux CI job
uses Rust 1.96 for that build. Beginners can install only the other extras
they need, or use the MCCNado container through their site's supported runtime.

## Public Linux container images

These `latest` image tags were checked against GitHub Container Registry.
The table describes the published manifests, not results from running the images.
Choose a versioned tag or image digest for repeatable analyses.

| Tool | Image | Linux architectures |
| --- | --- | --- |
| PlotNado | `ghcr.io/alsmith151/plotnado:latest` | x86-64, ARM64 |
| BamNado | `ghcr.io/alsmith151/bamnado:latest` | x86-64, ARM64 |
| QuantNado | `ghcr.io/milne-group/quantnado:latest` | x86-64 |
| MCCNado | `ghcr.io/alsmith151/mccnado:latest` | x86-64, ARM64 |
| TabNado | `ghcr.io/cchahrour/tabnado:latest` | x86-64 |

[SeqNado](https://github.com/Milne-Group/SeqNado) documents running its workflows
with Apptainer/Singularity; use the upstream workflow instructions rather than
looking for a single SeqNado image in this table. For TrackNado and ReguloNado,
follow their upstream installation instructions; this guide does not list a
verified public image for either.

These are **tool images**, not nadoverse MCP images. Installing Docker or pulling
one of the images does not make it available through nadoverse automatically.
Use the image as documented by its tool, or install the analysis extra in the
same environment as nadoverse to call it through MCP.
