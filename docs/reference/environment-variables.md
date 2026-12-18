# Environment variables

## The one-line installer

Read by `get.sh`. Set them in front of `bash`:

```bash
curl -fsSL .../get.sh | LOCAL_COWORKER_VERSION=1.0.1 bash
```

| Variable | Effect |
|---|---|
| `LOCAL_COWORKER_VERSION` | Install this version (for example `1.0.1`) instead of the one the script was released with |
| `LOCAL_COWORKER_HOME` | Keep the kit here instead of `~/.local/share/local-coworker` |
| `LOCAL_COWORKER_NO_RUN` | `1`: download, check and unpack, but do not start the installer |
| `LOCAL_COWORKER_REQUIRE_PROVENANCE` | `1`: stop unless `gh` verified the build provenance. `kit update` honours it too |
| `LOCAL_COWORKER_RELEASES` | Download from a mirror with the same layout as GitHub's releases. `kit update` honours it too. Must be https (plain http only to this machine) |

To install a fixed version, you can also use that release's own script: `https://github.com/AlveeeRahman/local-coworker/releases/download/v1.0.1/get.sh`.

## The kit

| Variable | Effect |
|---|---|
| `KIT_KEY_ANTHROPIC`, `KIT_KEY_OPENAI`, `KIT_KEY_OPENROUTER`, `KIT_KEY_GOOGLE`, `KIT_KEY_HUGGINGFACE` | The key for `kit add key PROVIDER`, instead of asking for it |
| `HF_TOKEN` | A Hugging Face token for gated models and listings. Read from the environment or the install's `.env`. Sent only to `huggingface.co` |
| `KIT_DEBUG` | `1`: on an error, print the full Python trace instead of the short message |

## The installed agent

Set by the `coworker` launcher unless already set, so you rarely need them.

| Variable | Effect |
|---|---|
| `HERMES_HOME` | The install folder Hermes uses. `coworker` sets it from its own location |
| `OBSIDIAN_VAULT_PATH` | The notes vault. Default: `ObsidianVault` in the install folder |

## Desktop control

Read by `bin/deskdive-local` in the install folder.

| Variable | Effect |
|---|---|
| `DESKDIVE_MODEL` | For DeskDive's own experimental session (`deskdive-local run`): the model it uses. Default: the install's default model. Hermes does not use this; when Hermes drives the desktop, Hermes's model does the thinking |
| `DESKDIVE_MODEL_TIMEOUT_SECS` | For the same session: how long DeskDive waits for the model. Default 900 |

## Plugins

| Variable | Effect |
|---|---|
| `HERMES_SECURITY_DEPENDENCY_CHECK` | Written as `off` to `.env` when the `hermes-security` plugin is installed, so its dependency check does not send package names to api.osv.dev |

## Building these docs

| Variable | Effect |
|---|---|
| `SITE_URL` | The address the documentation site will be served from. See [About these docs](../about/these-docs.md) |
