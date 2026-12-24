# The installer, question by question

The installer asks its questions in seven steps, shown down the left of the full-screen interface. Every question has a default. Nothing on your machine changes until you choose *Install* on the last step.

Each question also has a key. The key is the name to use in an [answers file](../reference/answers-file.md) to answer it without being asked.

!!! tip "See the questions without installing"
    `./install.sh --dry-run` goes through every question and prints the plan and every command, then stops. `--assume-vram 24 --assume-ram 64` with `--dry-run` shows what would be chosen on other hardware.

## 1. This machine

The installer shows what it found: the GPU, its memory and driver, the CUDA version the driver supports, memory and cores, free disk space, the display and the system. There is nothing to answer here.

## 2. Location

| Question | Key | Default |
|---|---|---|
| Where should it be installed? | `root` | `~/coworker`, or the folder of the last install |

One folder holds everything: the agent, the engine, models, memory and settings. Not asked when you pass `--root`. A folder whose name holds shell or template characters is refused.

## 3. Models

| Question | Key | Answers | Default |
|---|---|---|---|
| Which models should the agent use? | `brain` | `local`, `both` (local plus cloud), `cloud` | `local` |
| Which model engine? | `engine` | `tandem`, `stock` (Hermes's own llama.cpp) | `tandem` when it can be built |
| Choose the local models to install | `models` | IDs from the [model catalogue](../reference/model-catalog.md) | The ones recommended for this machine |
| Look for other models on Hugging Face? | `more_models` | yes or no | Yes only if nothing recommended fits |
| How do you want to find one? | `more_how` | `llmfit`, `suggest`, `link` | `llmfit` when available |
| Let models read images and screenshots? | `vision` | yes or no | Yes |
| How much should a model keep in view at once? | `context_window` | `auto`, `272000`, `131072`, `65536`, `32768` | `auto` |

**Engine.** Asked only when Tandem can be built: an NVIDIA GPU with `cmake`, `nvcc`, `gcc` and `git` present. Tandem is built from source, which takes about ten minutes, and runs every model the other engine runs. When it cannot be built, the installer says why and uses Hermes's own engine. See [Engines and speed](../concepts/engines.md).

**Models.** Each tested model is shown with its size and a verdict for this machine: whether it fits on the GPU, runs partly on the CPU, or does not fit. The recommended ones are already ticked. Models that need Tandem, or that would not fit on the disk, are not offered. Sizes are downloads; speeds are estimates until a model has been run on this machine.

**Finding others.** `llmfit` lists models [llmfit](https://github.com/AlexsJones/llmfit) scores for your hardware (it is fetched first if it is not installed). `suggest` lists models trending on Hugging Face, filtered to what fits. `link` takes a Hugging Face link you paste. The [Models guide](../guides/models.md#adding-a-model-by-link) lists the link forms.

**Images.** Downloads a projector of about 1 GB for each model that has one. Desktop control needs it.

**Main model and worker.** The main model is the one you talk to. The worker runs the parts of a swarm, several at once, so it should be small. When you picked no small model, the installer offers to download one. You can also let the main model do it.

**Context window.** Automatic reads each model's header, works out what one token of its cache costs, and picks the largest of 272K, 200K, 128K, 65K and 32K tokens that fits beside the model. A fixed size is given to every model, up to what each was trained for, and may not load if it does not fit. See [Context window](../guides/context-window.md).

**Test.** At the end the installer can start each model at its window and check that it fits, calls tools and keeps parallel conversations apart. What does not fit is set to what does. See [Test it on your machine](../guides/context-window.md#test-it-on-your-machine).

If you choose local models and none at all, the installer stops and lists three ways forward: ask `local-coworker models llmfit` or `local-coworker models suggest`, give a link, or choose cloud models.

## 4. Cloud keys

| Question | Key | Default |
|---|---|---|
| Add a cloud API key as well? | `want_keys` | No (asked only when you chose `local`) |
| Which keys do you want to add? | `providers` | None. Choose from `anthropic`, `openai`, `openrouter`, `google`, `huggingface` |
| *Provider* key | `key_anthropic`, `key_openai`, ... | Empty, which skips it |

Keys are typed hidden, checked for their shape only, and written to `.env` in the install folder, readable only by you. Nothing is sent to a provider during the install. A Hugging Face token is only for gated model downloads. With `cloud` chosen, at least one key is required. See [Cloud models and keys](../guides/cloud-models.md).

## 5. Tools

| Tool | Key in `components` | Default |
|---|---|---|
| Project memory: an Obsidian-style vault the agent searches and writes | `memory` | On |
| Workflow add-ons: Ponytail, Superpowers, Humanizer, Caveman | `addons` | On |
| Skill packs | `skills` | On |
| Extra plugins, each off until you pick it | `plugins` | Off |
| Browse the web (Playwright) | `browser` | On |
| See and control this screen (DeskDive) | `desktop` | On, when there is a screen and a model that reads images |
| Read PDFs and scans (GLM-OCR, a 1.4 GB download) | `reader` | On with local models |
| Raven, a second chat in front of Hermes (1.1 GB) | `raven` | Off |
| Spoken replies (Qwen3-TTS by default) | `voice` | Off |
| Voice typing | `listen` | Off |
| Trace log: what the agent did, in a local file, never uploaded | `traces` | Off |
| Start the agent's background service at login | `service` | Off |

Desktop control is left out, with the reason, when there is no graphical session or no chosen model reads images.

With skill packs on, a second list asks which packs (key `skill_packs`; all are ticked). With extra plugins on, another asks which plugins (key `plugin_packs`; none is ticked). Both are described in [Skills](../guides/skills.md) and [Extra plugins](../guides/plugins.md).

Everything here can be added later with `local-coworker add` and removed with `local-coworker remove`.

## 6. Voice

Asked only for the voice tools you turned on.

| Question | Key | Answers | Default |
|---|---|---|---|
| Which voice should speak the replies? | `tts` | `qwen3-tts`, `piper`, `kittentts` | `qwen3-tts` |
| Which model should listen? | `asr` | `nemotron`, `whisper-base`, `whisper-small`, `whisper-medium`, `whisper-large-v3-turbo` | `nemotron` |

On a machine with less than 24 GiB of memory the installer suggests Piper. Nemotron understands English only; choose a Whisper model for other languages. See [Voice](../guides/voice.md).

## 7. Review

The plan lists every model with its size, the engine, the context window, keys (by provider, never the key itself), skill packs, plugins, voice engines and tools.

| Choice | Does |
|---|---|
| Install | Checks that every program the plan needs is present, then installs |
| Change something | Goes through the questions again, starting from these answers |
| Cancel | Stops. Nothing has been changed |

Next: [First steps](first-steps.md).
