# Answers file

An answers file installs without asking anything: `./install.sh --answers FILE`. It is one JSON object (or, with Python 3.11 or newer, a `.toml` file) whose keys answer the installer's questions. A key that is left out takes the question's default, exactly as pressing Enter would. How to use one: [Installing without questions](../guides/unattended.md).

An answer the installer cannot use stops it before anything changes, with a message that names the key.

## Keys

### Location

| Key | Type | Default | Meaning |
|---|---|---|---|
| `root` | text | `~/coworker` | The install folder. `--root` on the command line wins |

### Models

| Key | Type | Default | Meaning |
|---|---|---|---|
| `brain` | `"local"`, `"both"`, `"cloud"` | `"local"` | Local models, local and cloud, or cloud only |
| `engine` | `"tandem"`, `"stock"` | `"tandem"` where it can be built | The model engine. Ignored when Tandem cannot be built here |
| `models` | list of model IDs | The ones recommended for this machine | Models from the [catalogue](model-catalog.md). An ID that is not offered on this machine is an error |
| `model_links` | list of links | `[]` | Models to add by Hugging Face link, in any [link form](../guides/models.md#adding-a-model-by-link) |
| `vision` | `true`, `false` | `true` | Download image projectors, so models can read images and screenshots |
| `context_window` | `"auto"`, or `272000`, `131072`, `65536`, `32768` (a number or the same in quotes) | `"auto"` | The [context window](../guides/context-window.md) for every model |
| `default_model` | model ID | Chosen by the installer | The default model. Must be one of `models`, unless `model_links` is given |
| `worker_model` | model ID, or `"main"` | The smallest one that suits | The model that runs the workers of a swarm. `"main"` lets the main model do it |
| `test_models` | `true`, `false` | `false` | [Test each model](../guides/context-window.md#test-it-on-your-machine) at the end, and set a window that does not fit to one that does |
| `browser_hidden` | `true`, `false` | by itself | Run the browser hidden or in a window |
| `cloud_default` | text | none | With `brain: "cloud"`, the cloud model to start with, such as `"anthropic/claude-sonnet-4.6"` |

These answer the questions about finding other models. Without a person to choose from search results they are rarely useful; `model_links` is simpler.

| Key | Type | Meaning |
|---|---|---|
| `more_models` | `true`, `false` | Look for other models on Hugging Face |
| `more_how` | `"llmfit"`, `"suggest"`, `"link"` | How to look |
| `llmfit_models`, `hf_models` | list | Which of llmfit's or Hugging Face's suggestions to take |
| `link` | text | One link, when `more_how` is `"link"` |

### Cloud keys

| Key | Type | Default | Meaning |
|---|---|---|---|
| `want_keys` | `true`, `false` | `false` | With `brain: "local"`, add keys as well |
| `providers` | list of `"anthropic"`, `"openai"`, `"openrouter"`, `"google"`, `"huggingface"` | `[]` | Which keys to add |
| `key_anthropic`, `key_openai`, `key_openrouter`, `key_google`, `key_huggingface` | text | none | The keys themselves |

!!! warning "Protect a file that holds keys"
    Make it readable only by you (`chmod 600 FILE`). The installer warns when others can read a file with keys in it. Or leave keys out and add them after the install with `local-coworker add key`.

### Tools

| Key | Type | Default | Meaning |
|---|---|---|---|
| `components` | list | `["memory", "addons", "skills", "browser", "desktop", "reader"]` | The tools to install, from: `memory`, `addons`, `skills`, `plugins`, `browser`, `desktop`, `reader`, `voice`, `listen`, `traces`, `service` |
| `skill_packs` | list of pack names | every pack | With `skills` in `components`: which [skill packs](packs.md#skill-packs) |
| `plugin_packs` | list of plugin names | `[]` | With `plugins` in `components`: which [extra plugins](packs.md#extra-plugins) |

`desktop` is dropped, with a message, when there is no graphical session or no chosen model reads images.

### Voice

| Key | Type | Default | Meaning |
|---|---|---|---|
| `tts` | `"qwen3-tts"`, `"piper"`, `"kittentts"` | `"qwen3-tts"` | The voice engine, with `voice` in `components` |
| `asr` | `"nemotron"`, `"whisper-base"`, `"whisper-small"`, `"whisper-medium"`, `"whisper-large-v3-turbo"` | `"nemotron"` | The recogniser, with `listen` in `components` |
| `voice_clip` | path | none | A recording for Qwen3-TTS to copy the voice of. Needs `voice_words` |
| `voice_words` | text | none | The exact words spoken in `voice_clip` |

### Review

| Key | Type | Default | Meaning |
|---|---|---|---|
| `go` | `"install"`, `"cancel"` | `"install"` | The answer at the review step |

## Example

The repository's [`examples/answers.json`](https://github.com/AlveeeRahman/local-coworker/blob/main/examples/answers.json):

```json
--8<-- "examples/answers.json"
```

The same in TOML:

```toml
root = "~/coworker"
brain = "local"
models = ["Qwen4-35B-A3B-UD-IQ4_XS"]
context_window = "auto"
components = ["memory", "addons", "skills", "browser"]
skill_packs = ["documents", "research-hound"]
```
