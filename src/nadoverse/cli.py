from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from enum import Enum
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path, PurePosixPath
from typing import Optional

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from nadoverse import __version__
from nadoverse.registry import NadoTool, find_cli, install_command, tool_status

app = typer.Typer(
    name="nado",
    help="Unified CLI for the *Nado bioinformatics toolkit.",
    no_args_is_help=True,
    add_completion=False,
)

console = Console()


def _require_tool(tool: NadoTool) -> None:
    """Check installation without importing the package in the parent process."""
    if tool.installed_version() is None:
        console.print(
            f"[bold red]{tool.name}[/bold red] is not installed.\n"
            f"Run: [bold]{escape(tool.install_hint())}[/bold]",
            highlight=False,
        )
        raise typer.Exit(1)


def _dispatch(tool: NadoTool, args: list[str], subcommand: Optional[str] = None) -> None:
    """Check availability then exec the tool's CLI entrypoint."""
    _require_tool(tool)
    command = subcommand or tool.cli_command
    executable = find_cli(command)
    if executable is None:
        typer.echo(f"{command} executable not found. Run: {tool.install_hint()}", err=True)
        raise typer.Exit(1)
    try:
        result = subprocess.run([executable, *args])
    except FileNotFoundError:
        typer.echo(f"Could not launch {tool.name}: {executable} not found or unusable.", err=True)
        raise typer.Exit(1) from None
    raise typer.Exit(result.returncode)


# ---------------------------------------------------------------------------
# Per-tool subcommands
# ---------------------------------------------------------------------------

@app.command(
    "seq",
    help="Run SeqNado genomics pipelines.",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def seq(ctx: typer.Context) -> None:
    from nadoverse.registry import get_tool
    _dispatch(get_tool("seqnado"), ctx.args)


@app.command(
    "plot",
    help="Run PlotNado genomic track visualisation.",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def plot(ctx: typer.Context) -> None:
    from nadoverse.registry import get_tool
    _dispatch(get_tool("plotnado"), ctx.args)


@app.command(
    "track",
    help="Run TrackNado UCSC trackhub generator.",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def track(ctx: typer.Context) -> None:
    from nadoverse.registry import get_tool
    _dispatch(get_tool("tracknado"), ctx.args)


@app.command(
    "quant",
    help="Run QuantNado genomic signal quantification.",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def quant(ctx: typer.Context) -> None:
    from nadoverse.registry import get_tool
    _dispatch(get_tool("quantnado"), ctx.args)


@app.command(
    "tab",
    help="Run TabNado TF-binding prediction (requires Python <3.13).",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def tab(ctx: typer.Context) -> None:
    from nadoverse.registry import get_tool
    tool = get_tool("tabnado")
    if not tool.python_compatible():
        console.print(
            f"[bold yellow]Warning:[/bold yellow] TabNado requires Python <3.13 "
            f"(running {sys.version_info.major}.{sys.version_info.minor}).\n"
            "See https://github.com/Milne-Group/TabNado for updates.",
        )
        raise typer.Exit(1)
    _dispatch(tool, ctx.args)


@app.command(
    "regulo",
    help="Run ReguloNado sequence-to-function model training (requires Python <3.13).",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def regulo(ctx: typer.Context) -> None:
    from nadoverse.registry import get_tool
    tool = get_tool("regulonado")
    if not tool.python_compatible():
        console.print(
            f"[bold yellow]Warning:[/bold yellow] ReguloNado requires Python <3.13 "
            f"(running {sys.version_info.major}.{sys.version_info.minor}).\n"
            "See https://github.com/alsmith151/ReguloNado for updates.",
        )
        raise typer.Exit(1)
    _dispatch(tool, ctx.args)


# ---------------------------------------------------------------------------
# nado doctor
# ---------------------------------------------------------------------------

@app.command("doctor")
def doctor(json_output: bool = typer.Option(False, "--json", help="Emit JSON for scripts.")) -> None:
    """Show installed *Nado tools, versions, and compatibility status."""
    try:
        mcp_version = version("fastmcp")
    except PackageNotFoundError:
        mcp_version = None
    mcp_path = find_cli("nadoverse-mcp")
    tools = tool_status()
    if json_output:
        typer.echo(json.dumps({
            "schema_version": 1,
            "nadoverse_version": __version__,
            "python_version": sys.version.split()[0],
            "python_executable": sys.executable,
            "mcp": {"version": mcp_version, "cli_path": mcp_path},
            "tools": tools,
        }, indent=2))
        return

    console.print(
        f"nadoverse {__version__} · Python {sys.version.split()[0]} · "
        + (f"FastMCP {mcp_version}" if mcp_version else "MCP not installed")
    )
    table = Table(title="nadoverse — installed tools", show_lines=False)
    table.add_column("Tool", style="bold")
    table.add_column("Extra")
    table.add_column("Installed")
    table.add_column("Version")
    table.add_column("Status")

    for tool in tools:
        marker = "[green]✓[/green]" if tool["installed"] else "[red]✗[/red]"
        if tool["compatibility_issue"]:
            status = tool["compatibility_issue"]
        elif not tool["installed"]:
            status = escape(tool["install_hint"])
        elif tool["cli_command"] is None:
            status = "Library-only (no CLI)"
        elif tool["cli_path"] is None:
            status = f'{tool["cli_command"]} executable not found'
        else:
            status = "OK"
        table.add_row(tool["name"], tool["install_extra"], marker, tool["version"] or "—", status)

    console.print(table)


class MCPClient(str, Enum):
    claude = "claude"
    vscode = "vscode"
    codex = "codex"


@app.command("mcp-config")
def mcp_config(
    client: MCPClient,
    ssh_host: str | None = typer.Option(None, help="OpenSSH host alias or user@host."),
    launcher: str | None = typer.Option(None, help="Absolute path to the remote launcher script."),
) -> None:
    """Print a stdio MCP configuration snippet without editing client files."""
    if (ssh_host is None) != (launcher is None):
        raise typer.BadParameter("Pass --ssh-host and --launcher together.")
    if ssh_host is not None and launcher is not None:
        if not re.fullmatch(r"[\w][\w.@-]*", ssh_host):
            raise typer.BadParameter("Use an SSH alias or user@host.", param_hint="--ssh-host")
        if not PurePosixPath(launcher).is_absolute():
            raise typer.BadParameter("Use an absolute remote path.", param_hint="--launcher")
        command = find_cli("ssh")
        if not command:
            typer.echo("OpenSSH executable not found.", err=True)
            raise typer.Exit(1)
        args = ["-T", "-o", "BatchMode=yes", ssh_host, shlex.quote(launcher)]
    else:
        try:
            version("fastmcp")
        except PackageNotFoundError:
            typer.echo(f"MCP support is missing. Run: {install_command('mcp')}", err=True)
            raise typer.Exit(1)
        # Keep the venv interpreter path (do not resolve its symlink).
        command = str(Path(sys.executable).absolute())
        args = ["-m", "nadoverse.mcp_server", "--transport", "stdio"]

    if client is MCPClient.codex:
        typer.echo("[mcp_servers.nadoverse]")
        typer.echo(f"command = {json.dumps(command, ensure_ascii=False)}")
        typer.echo(f"args = {json.dumps(args, ensure_ascii=False)}")
        return

    entry = {"command": command, "args": args}
    root = "mcpServers"
    if client is MCPClient.vscode:
        entry["type"] = "stdio"
        root = "servers"
    typer.echo(json.dumps({root: {"nadoverse": entry}}, indent=2))


if __name__ == "__main__":
    app()
