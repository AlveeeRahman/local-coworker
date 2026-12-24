# System requirements

<span class="applies-to">Applies to release 1.5.0</span>

## Operating system

| | Supported |
|---|---|
| Linux on x86_64 | **Yes.** Tested on Ubuntu 24.04. CI installs on bare Ubuntu 22.04, Ubuntu 24.04, Debian 12 and Fedora 43 |
| Linux on ARM | No. The installer stops with `supports x86_64 for now` |
| macOS, Windows | No. The installer stops with `supports Linux for now`. WSL2 with an NVIDIA GPU may work as Linux; it has not been tried |

Run the installer as your ordinary user, not as root. It never runs `sudo`.

## Hardware

What you need depends on whether the models run on your machine.

=== "Local models (the default)"

    | | Minimum to be useful | What it was built on |
    |---|---|---|
    | GPU | An NVIDIA GPU. The installer judges every tested model against its memory and marks the ones that fit | RTX 4000 Ada, 20 GiB |
    | System memory | Enough to hold the part of a model that does not fit on the GPU. A mixture-of-experts model keeps most of itself in RAM | 60 GiB |
    | Disk | The models you choose, plus room for the agent, the engine and the tools. The tested models are 6.5 to 31 GiB each, and one is 113 GiB | (not recorded) |
    | CPU | Any recent x86_64. Spoken replies and voice typing run on it | Ryzen 9 9950X |

    The installer checks free disk space and greys out a model that will not fit. `local-coworker models catalog` shows the verdict for each tested model on your machine, and the [model catalogue](../reference/model-catalog.md) lists their sizes.

=== "Cloud models only"

    No GPU is needed. Choose *Cloud models only* at the first question and add an API key for Anthropic, OpenAI, OpenRouter or Google Gemini. Nothing large is downloaded. See [Cloud models and keys](../guides/cloud-models.md).

=== "AMD or Intel GPU, or no GPU"

    The Tandem engine needs an NVIDIA GPU, so the installer uses Hermes's own llama.cpp engine instead and shows models that need Tandem as unavailable. Whether a local model runs well this way has **not been tested**; please [report](../help/reporting.md) what happens.

!!! warning "Speed is measured on one machine"
    The speed figures in these docs come from the 20 GiB test GPU. On any other GPU the installer estimates, and labels its numbers as estimates until a model has been run there.

## Software

Four things are needed for any install. The installer checks for everything else before it changes anything, and names the package to install for whatever is missing.

| Needed for | Packages (Ubuntu or Debian) |
|---|---|
| Any install | `python3` (3.9 or newer), `git` (2.25 or newer), `curl`, `ca-certificates`, `libatomic1` |
| The Tandem engine | the NVIDIA driver, `nvidia-cuda-toolkit` (for `nvcc`), `cmake`, `build-essential` |
| Screen control (DeskDive) | `build-essential` (for `gcc`). Rust and `wmctrl` are used when they are there; if not, the installer fetches them without root |
| Voice typing | `libportaudio2`, `alsa-utils` |
| The `--ui dialog` boxes | `whiptail` |

On Ubuntu, the minimum is:

```bash
sudo apt install python3 git curl ca-certificates libatomic1
```

The full list, with Fedora package names and why each is needed, is [What the machine needs](../dependencies.md). To check your machine against it, before or after installing:

```bash
local-coworker dependencies                      # if Local Coworker is installed
bin/local-coworker dependencies                 # from a copy of the repository
```

To print the package names to install for a part, for example before a desktop-control install on Ubuntu or Fedora:

```bash
bin/local-coworker dependencies --apt core engine desktop     # Ubuntu or Debian package names
bin/local-coworker dependencies --dnf core engine desktop     # Fedora package names
```

The parts are `core`, `bootstrap`, `engine`, `desktop`, `listen`, `interface`, `sandbox` and `documents`.

!!! note "What Hermes brings with it"
    Python, Node.js, ffmpeg and a browser come with Hermes Agent's own installer, which local-coworker runs at a pinned version. You do not install them yourself.

## Desktop session

Desktop control needs a graphical session and a model that reads images. It was tested on **X11**. On native Wayland DeskDive can watch the screen but not click or type: choose the Xorg session on the login screen. The browser tool needs no desktop: it drives its own hidden browser.

## Network

The install downloads from GitHub, Hugging Face, PyPI and npm over HTTPS. After that, local models need no network. [Network and privacy](../network-and-privacy.md) lists every host and what is fetched from it.

Next: [Install](install.md).
