"""Setup steps: the local trace log, and starting at login."""

from __future__ import annotations

import os

from ...llm import providers
from ...utils.system import say, step
from ..context import Context

RELAY = """# Written by Local Coworker. Local trace log only: nothing leaves this machine.
version = 1

[[components]]
kind = "observability"
enabled = true

[components.config]
version = 4
enable_full_payloads = false

[components.config.atof]
enabled = true

[[components.config.atof.sinks]]
type = "file"
output_directory = "{directory}"
filename = "events.jsonl"
mode = "append"

[components.config.opentelemetry]
enabled = false
"""


def set_up_traces(ctx: Context) -> None:
    step("Trace log (NVIDIA NeMo Relay, local file only)")
    # Hermes has Relay built in. This points it at a file sink inside the install and makes sure
    # no OpenTelemetry exporter is started. Even without full payloads a trace can hold prompts
    # and tool arguments, so the folder is private.
    directory = ctx.root / "logs" / "nemo-relay"
    config = ctx.root / "relay-plugins.toml"
    ctx.runner.mkdir(directory)
    if not ctx.runner.dry_run:
        os.chmod(directory, 0o700)
    ctx.runner.write(config, RELAY.format(directory=directory), mode=0o600)
    names = providers.set_env(ctx.root / ".env", {"HERMES_NEMO_RELAY_PLUGINS_TOML": str(config),
                                               "OTEL_SDK_DISABLED": "true"}, dry_run=ctx.runner.dry_run)
    say(f"  {'would set' if ctx.runner.dry_run else 'set'} in .env: " + ", ".join(names))
    say(f"  events go to {directory / 'events.jsonl'}. Treat that file as sensitive.")
    ctx.mark("traces")


def set_up_service(ctx: Context) -> None:
    step("Start at login")
    if ctx.options.get("service"):
        ctx.hermes("gateway", "install", "--start-on-login", "--if-missing", check=False)
        ctx.mark("service")
    else:
        ctx.hermes("gateway", "install", "--decline", check=False)
        say("  not installed. The first request starts the model server by itself.")
