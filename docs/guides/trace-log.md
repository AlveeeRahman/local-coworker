# Trace log

The trace log records what the agent did (its model calls, tool calls and their timing) in a file on your machine, for debugging a session that went wrong. It is off by default.

It uses NVIDIA NeMo Relay, which is built into Hermes Agent. Local Coworker only points Relay at a local file and makes sure nothing else is switched on.

## Turn it on

```bash
local-coworker add traces
local-coworker gateway restart --detach
```

Or choose *Trace log* in the installer.

## What Local Coworker sets

- `relay-plugins.toml` in the install folder, mode 600: Relay's observability component, writing to a file sink, with **full payloads off** and **OpenTelemetry export off**.
- In `.env`: `HERMES_NEMO_RELAY_PLUGINS_TOML` (the file above) and `OTEL_SDK_DISABLED=true`, so no OpenTelemetry exporter starts.
- `logs/nemo-relay/`, mode 700, where events are appended to `events.jsonl`.

Nothing is uploaded. Local Coworker has no code to send the file anywhere.

!!! warning "Treat the file as sensitive"
    Even without full payloads, a trace can hold prompts and tool arguments: file names, commands, page addresses. Read it before you share any part of it, and prefer `local-coworker report` for bug reports.

## Turn it off

Delete the two lines from `.env` and restart the background process. The file stays until you delete `logs/nemo-relay/`; `local-coworker uninstall` removes it with the rest of `logs/`.
