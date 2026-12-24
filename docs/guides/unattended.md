# Installing without questions

For scripts, provisioning, a second machine, or reinstalling the same setup.

## Take every default

```bash
./install.sh --yes
curl -fsSL .../get.sh | bash -s -- --yes
```

`--yes` asks nothing and takes the default for every question: local models recommended for this machine, the Tandem engine where it can be built, the browser, the document reader, memory, add-ons and all skill packs, and nothing else. Models are not tested unless the answers file says `"test_models": true`; run `local-coworker doctor --models` afterwards. Add `--root DIR` to choose the folder.

## Give the answers in a file

```bash
./install.sh --answers my-setup.json
```

The file names the answer to each question by its key. A question the file does not answer takes its default. Nothing is asked, so it works without a terminal.

```json
{
  "root": "~/coworker",
  "brain": "local",
  "engine": "tandem",
  "models": ["Qwen4-35B-A3B-UD-IQ4_XS", "Qwen3.8-27B-UD-Q4_K_M"],
  "model_links": [],
  "vision": true,
  "context_window": "auto",
  "components": ["memory", "addons", "skills", "browser", "desktop", "reader", "voice", "listen"],
  "skill_packs": ["doublecheck", "research-hound", "skill-vision", "agent-oracle", "hermes-optional", "documents", "builders", "agent-engineering", "blender", "threejs", "security-review", "included"],
  "tts": "qwen3-tts",
  "asr": "nemotron",
  "default_model": "Qwen4-35B-A3B-UD-IQ4_XS",
  "worker_model": "main",
  "test_models": true
}
```

That is the repository's [`examples/answers.json`](https://github.com/AlveeeRahman/local-coworker/blob/main/examples/answers.json). Every key is described in the [answers file reference](../reference/answers-file.md). TOML works too, with Python 3.11 or newer: name the file `.toml`.

An answer the installer does not recognise stops the install before anything changes, naming the key and the choices it accepts.

!!! warning "Keys in an answers file"
    An answers file may hold API keys (`key_anthropic` and so on). Keep it readable only by you: `chmod 600 my-setup.json`. The installer warns if other users can read a file that holds keys. Better still, leave keys out of the file and add them afterwards with `local-coworker add key`, which can read them from `LOCAL_COWORKER_KEY_<PROVIDER>` variables.

## Check the plan first

```bash
./install.sh --answers my-setup.json --dry-run
```

`--dry-run` prints every command and file and changes nothing: it creates no file, runs no downloaded code and fetches no package. It may read a repository listing from Hugging Face when a model is given by link.

To plan for different hardware, such as the machine you are provisioning, add `--assume-vram GIB` and `--assume-ram GIB` to the dry run.

## Reuse model files

```bash
./install.sh --answers my-setup.json --models-from /data/models
```

Model files already under that folder are linked instead of downloaded, when they match the pinned checksum (or, where none is known, the exact name and size). `local-coworker uninstall` removes the links and leaves your files.

## Reuse prepared builds

For machines without the build tools, or to save the build time, the engine and DeskDive can come from elsewhere:

| Option | Gives |
|---|---|
| `--engine-binary PATH` | A `llama-server` to use instead of building Tandem |
| `--tandem-source DIR` | A prepared tandem.cpp source tree to build from, instead of cloning |
| `--cuda-arch CAPS` | Build Tandem for these CUDA compute capabilities (`89`, or `75;86;89`) instead of this machine's GPU. With no GPU here, the engine is built and checked but not used |
| `--deskdive-binary PATH` | A DeskDive binary instead of building it |
| `--deskdive-source DIR` | A prepared DeskDive source tree |
| `--voice-weights DIR` | An existing Qwen3-TTS model folder to link |

## Taking over an install made by hand

```bash
local-coworker adopt --root ~/hermes
```

Records an existing Hermes install, set up by hand, in Local Coworker's state file, so `local-coworker add`, `local-coworker remove` and `local-coworker doctor` can manage it. It prints the components and catalogue models it found. It stops if there is no Hermes install in that folder.

## More than one install

Each install is its own folder. `local-coworker` works on the last install made, which is noted in `~/.config/local-coworker/root`; `--root` or the variable `HERMES_HOME` picks another one. `hermes-loop` and `hermes-brain` belong to the first install that made them; a later install leaves them alone unless you pass `--force-links`, and `--no-links` makes none.
