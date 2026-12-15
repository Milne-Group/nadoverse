"""Tests for the nado CLI. Requires nadoverse installed in the test env."""

import subprocess
import sys

import pytest


def _nado(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "nadoverse.cli", *args],
        capture_output=True,
        text=True,
    )


def test_doctor_runs():
    result = subprocess.run(
        ["nado", "doctor"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_doctor_shows_tool_names():
    result = subprocess.run(
        ["nado", "doctor"],
        capture_output=True,
        text=True,
    )
    output = result.stdout + result.stderr
    for name in ("SeqNado", "PlotNado", "TrackNado", "QuantNado", "TabNado", "ReguloNado"):
        assert name in output, f"{name} missing from nado doctor output"


def test_nado_help_exits_zero():
    result = subprocess.run(["nado", "--help"], capture_output=True, text=True)
    assert result.returncode == 0


def test_subcommand_help_exits_zero():
    for cmd in ("seq", "plot", "track", "quant", "tab", "regulo"):
        result = subprocess.run(
            ["nado", cmd, "--help"],
            capture_output=True,
            text=True,
        )
        # Either the tool runs --help (0) or gives install hint (1) — both acceptable
        assert result.returncode in (0, 1), (
            f"nado {cmd} --help returned unexpected exit {result.returncode}"
        )


@pytest.mark.skipif(sys.platform == "win32", reason="Uses a POSIX shell launcher")
def test_plot_launches_from_environment_scripts_off_path(monkeypatch, tmp_path, capfd):
    from typer.testing import CliRunner

    from nadoverse import cli

    launcher = tmp_path / "plotnado"
    launcher.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 7\n')
    launcher.chmod(0o755)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    monkeypatch.setattr(cli.NadoTool, "installed_version", lambda self: "0.3.4")

    def unexpected_import(tool):
        pytest.fail(f"Dispatch tried to import {tool.name} in the parent process")

    monkeypatch.setattr(cli.NadoTool, "is_available", unexpected_import)

    result = CliRunner().invoke(cli.app, ["plot", "--", "--help"])

    assert result.exit_code == 7
    assert capfd.readouterr().out.strip() == "--help"


def test_missing_tool_shows_install_hint(monkeypatch):
    """When a tool isn't installed, the CLI prints the install hint."""
    import importlib
    import sys
    from unittest.mock import patch

    # Temporarily hide seqnado from the import system
    with patch.dict(sys.modules, {"seqnado": None}):
        from nadoverse.registry import get_tool
        tool = get_tool("seqnado")
        assert tool is not None
        assert not tool.is_available()
        assert tool.install_hint() == (
            'uv pip install "nadoverse[seqnado] @ '
            'https://github.com/Milne-Group/nadoverse/archive/refs/heads/main.tar.gz"'
        )
