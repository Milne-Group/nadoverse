import asyncio
import json
import shlex
import sys
import tomllib
from importlib.metadata import PackageNotFoundError, version

import pytest
from typer.testing import CliRunner

from nadoverse import cli


def test_doctor_json():
    result = CliRunner().invoke(cli.app, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    assert report["python_executable"] == sys.executable
    assert any(tool["name"] == "PlotNado" for tool in report["tools"])


def test_ssh_config_quotes_remote_launcher(monkeypatch):
    monkeypatch.setattr(cli, "find_cli", lambda name: "/usr/bin/ssh")
    launcher = "/home/alice/project with spaces/launch-mcp"
    result = CliRunner().invoke(cli.app, [
        "mcp-config", "codex", "--ssh-host", "research-hpc", "--launcher", launcher,
    ])
    assert result.exit_code == 0, result.output
    entry = tomllib.loads(result.stdout)["mcp_servers"]["nadoverse"]
    assert entry["command"] == "/usr/bin/ssh"
    assert entry["args"] == ["-T", "-o", "BatchMode=yes", "research-hpc", shlex.quote(launcher)]


def test_generated_stdio_config_connects():
    try:
        version("fastmcp")
    except PackageNotFoundError:
        pytest.skip("MCP extra not installed")
    import mcp
    from mcp.client.stdio import stdio_client
    result = CliRunner().invoke(cli.app, ["mcp-config", "vscode"])
    assert result.exit_code == 0, result.output
    entry = json.loads(result.stdout)["servers"]["nadoverse"]
    assert entry["type"] == "stdio"

    async def connect():
        params = mcp.StdioServerParameters(
            command=entry["command"], args=entry["args"],
            env={"MCP_TRANSPORT": "http"},
        )
        async with stdio_client(params) as (reader, writer):
            async with mcp.ClientSession(reader, writer) as session:
                handshake = (await session.initialize()).model_dump(by_alias=True)
                assert handshake["serverInfo"]["name"] == "nadoverse"
                listing = await session.list_tools()
                assert "list_nado_tools" in {tool.name for tool in listing.tools}
                result = (await session.call_tool("list_nado_tools", {})).model_dump(by_alias=True)
                assert not result.get("isError", False)
                rows = json.loads(result["content"][0]["text"])
                assert any(row["name"] == "PlotNado" for row in rows)

    asyncio.run(asyncio.wait_for(connect(), timeout=30))
