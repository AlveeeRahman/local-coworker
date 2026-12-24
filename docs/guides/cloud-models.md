# Cloud models and keys

Cloud models are optional. Use them instead of local models on a machine without a suitable GPU, or beside local models for a job that needs a larger model.

!!! warning "What a cloud model sees"
    With a cloud model, your messages, and the files and tool results the agent puts in front of the model, go to that provider under its terms. Local models keep all of that on your machine. See [Network and privacy](../network-and-privacy.md).

## Supported providers

| Provider | ID | Key from |
|---|---|---|
| Anthropic (Claude) | `anthropic` | <https://console.anthropic.com/settings/keys> |
| OpenAI | `openai` | <https://platform.openai.com/api-keys> |
| OpenRouter (many models, one key) | `openrouter` | <https://openrouter.ai/keys> |
| Google Gemini | `google` | <https://aistudio.google.com/apikey> |
| Hugging Face token, for gated model downloads | `huggingface` | <https://huggingface.co/settings/tokens> |

## Add a key

During the install, choose *Local models, plus cloud models* or *Cloud models only* at the first question, or answer yes to *Add a cloud API key as well?*. Afterwards:

```bash
local-coworker add key                  # choose providers from a list
local-coworker add key anthropic        # or name them
```

The key is typed hidden. It is checked for its shape only (for example, an Anthropic key starts with `sk-ant-`); nothing is sent to the provider while you add it.

Without a terminal, Local Coworker reads the key from an environment variable named after the provider: `LOCAL_COWORKER_KEY_ANTHROPIC`, `LOCAL_COWORKER_KEY_OPENAI`, `LOCAL_COWORKER_KEY_OPENROUTER`, `LOCAL_COWORKER_KEY_GOOGLE`, `LOCAL_COWORKER_KEY_HUGGINGFACE`.

```bash
LOCAL_COWORKER_KEY_OPENROUTER="$(cat ~/secrets/openrouter)" local-coworker add key openrouter --yes
```

## Where keys are kept

In `.env` in the install folder, with mode 600 so only you can read it, under the names Hermes expects:

| Provider | Variable |
|---|---|
| Anthropic | `ANTHROPIC_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |
| Google Gemini | `GEMINI_API_KEY` |
| Hugging Face | `HF_TOKEN` |

Keys are written nowhere else: not to `config.yaml`, the log, the state file or a command line. `local-coworker report` replaces anything shaped like a key before printing. `local-coworker uninstall` keeps `.env` unless you use `--purge`.

To change or remove a key, edit `.env` and restart the background process: `local-coworker gateway restart --detach`.

## Use a cloud model

Hermes's own model picker chooses a provider and a model:

```bash
local-coworker model
```

In a chat, `/model` switches model. How Hermes lists and names cloud models is described in [Hermes Agent's documentation](https://github.com/NousResearch/hermes-agent).

A cloud model needs its provider set too: with `llamacpp`, the provider of local models, it cannot answer. The picker and the installer set both. To do it by hand:

```bash
local-coworker config set model.provider anthropic                 # or openrouter, gemini
local-coworker config set model.default anthropic/claude-sonnet-4.6
```

`local-coworker default` sets local models only. A cloud model you chose stays the main model when you add a local one or update; the local one can still be the [worker](models.md).

With *Cloud models only*, no local model is installed. In an [answers file](../reference/answers-file.md), `cloud_default` names the model to start with, such as `"anthropic/claude-sonnet-4.6"`; without it, pick one with `local-coworker model` after the install.

## The Hugging Face token

`HF_TOKEN` is used only to download gated models from Hugging Face. It is sent only to `huggingface.co`, and dropped if a download is redirected to another host.
