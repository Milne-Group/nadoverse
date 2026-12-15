# Run nadoverse on HPC without an agent on the cluster

New to your cluster? Ask your research computing help desk for the login
hostname, how to sign in from your own computer, where your project files
should live, and which commands you may run on a login node. Follow the
[README quick start](../README.md#quick-start) on your workstation if you want
to get familiar with nadoverse before configuring the cluster.

Keep the MCP client and agent on your workstation. An approved SSH connection
starts the server under your cluster account, beside your data. No agent binary,
model API access, or listener port is needed on the cluster. MCP results still
go back to your client; follow your project's data-handling rules.

## Install on the cluster

On an approved installation node, start from the checkout and use Python 3.12.
For module-managed Python, load your site's Python module first and use:

```sh
python3.12 -m venv "$HOME/.venvs/nadoverse"
"$HOME/.venvs/nadoverse/bin/python" -m pip install ".[mcp,plotnado]"
"$HOME/.venvs/nadoverse/bin/nado" doctor
```

With uv, the equivalent is:

```sh
uv venv "$HOME/.venvs/nadoverse" --python 3.12
uv pip install --python "$HOME/.venvs/nadoverse/bin/python" ".[mcp,plotnado]"
```

Change the analysis extra to match your workflow. If compute nodes have no
internet, install into a shared filesystem they can read. For a fully offline
cluster, build a [wheelhouse](https://pip.pypa.io/en/stable/cli/pip_wheel/) on a
connected Linux machine with compatible CPU architecture, glibc and Python ABI:

```sh
python3.12 -m pip wheel --wheel-dir wheelhouse ".[mcp,plotnado]"
```

Transfer the wheelhouse via an approved route and then, on the cluster:

```sh
"$HOME/.venvs/nadoverse/bin/python" -m pip install \
  --no-index --find-links /absolute/path/to/wheelhouse "nadoverse[mcp,plotnado]"
```

Use a fresh wheelhouse per revision and set of extras. This stages Python
packages only: stage data, references, system binaries and container images
separately using your site's procedures.

## Connect your local client over SSH

On the cluster, save the following as `$HOME/bin/nadoverse-mcp-ssh` and make it
executable (`chmod +x "$HOME/bin/nadoverse-mcp-ssh"`). Replace the project path.
If Python or a system dependency needs an environment module, load it in this
script using your site's non-interactive module initialization; send setup
output to stderr.

```sh
#!/bin/sh
set -eu
# Load any site-specific modules here, with stdout redirected to stderr.
cd /absolute/path/to/project
exec "$HOME/.venvs/nadoverse/bin/nadoverse-mcp" --transport stdio
```

On your workstation, verify the SSH alias and remote environment first. Replace
`research-hpc` and the launcher path with your own values:

```sh
ssh -T -o BatchMode=yes research-hpc '~/.venvs/nadoverse/bin/nado doctor --json'
.venv/bin/nado mcp-config codex --ssh-host research-hpc --launcher /home/alice/bin/nadoverse-mcp-ssh
```

Use `claude` or `vscode` instead of `codex` to generate their respective
snippets; merge the output as described in the [client setup guide](mcp.md).
Run this from the local `nado-tools` folder on Linux or macOS. If your client is
on Windows, you can generate the snippet on Linux or macOS, then change its
command to the path to OpenSSH's `ssh.exe` on your workstation.
Local nadoverse can be installed without the MCP extra just to generate an SSH
snippet. The actual MCP extra and analysis packages are needed on the cluster.

The SSH invocation uses no pseudo-terminal and fails instead of waiting for an
interactive password/MFA prompt. Set up access through your site's approved
authentication method. If the site supports multiplexing, you can authenticate
interactively first and let the MCP connection reuse the existing SSH session.
Remote shell startup must not print to stdout in a non-interactive session:
stdout carries only MCP messages. Use full cluster paths when calling tools.

## Schedule the compute work

Keep lightweight discovery on the login node only if site policy allows it.
Do not use the login-node MCP server as a batch executor. It runs tool calls on
the node where it was launched and does not automatically allocate resources
or track Slurm job IDs. If the site allows interactive sessions, you can run MCP
inside an existing allocation using its approved compute-node access path.
Otherwise, skip MCP on the cluster and run the CLI through the scheduler.

For long-running work, have your local agent help review a job script, then
submit it through your site's normal workflow. This [Slurm](https://slurm.schedmd.com/sbatch.html)
example verifies the environment on a compute node; replace the last line with
the reviewed analysis command and adjust resources, modules, partition and
account as needed:

```sh
#!/bin/sh
#SBATCH --job-name=nadoverse-check
#SBATCH --cpus-per-task=1
#SBATCH --mem=1G
#SBATCH --time=00:05:00
#SBATCH --output=nadoverse-%j.log
set -eu
# Load any required site modules here.
exec "$HOME/.venvs/nadoverse/bin/nado" doctor --json
```

Save as `nado-check.sbatch`, then run `sbatch --parsable nado-check.sbatch`
from the cluster project directory. Keep the returned job ID. Use
`squeue --jobs JOB_ID` while running and
`sacct -j JOB_ID --format=JobID,State,ExitCode` after completion (where accounting
is enabled). Inspect the log and expected outputs before treating the analysis
as complete. Batch jobs run independently of the MCP client's lifetime.
