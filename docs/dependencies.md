# What Local Coworker needs from the machine

Generated from `config/dependencies.json` by `local-coworker dependencies --markdown`; edit that file, not this one. A test fails when the installer's code calls a program that is not listed here, and CI installs exactly the required packages below into an empty container before it runs the install.

## Any install (`core`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `bash` | bash | bash | yes | the launchers and install.sh |
| `python3` 3.9+ | python3 | python3 | yes | the installer itself; standard library only, including curses and sqlite3 |
| `git` 2.25+ | git | git | yes | fetching Hermes, add-ons, skill packs and plugins at pinned commits |
| `curl` | curl | curl | yes | Hermes's installer downloads with it |
| `/etc/ssl/certs/ca-certificates.crt` or `/etc/pki/tls/certs/ca-bundle.crt` | ca-certificates | ca-certificates | yes | HTTPS to GitHub, Hugging Face, PyPI and npm |
| `sha256sum` | coreutils | coreutils | yes | Hermes's installer and Local Coworker's shell scripts check downloads with it |
| `ldconfig` or `/usr/sbin/ldconfig` | libc-bin | glibc-common | yes | asking whether a system library is present |
| `libatomic.so.1` | libatomic1 | libatomic | yes | the Node.js runtime Hermes ships links against it |

## The one-line install (get.sh) and local-coworker update (`bootstrap`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `curl` | curl | curl | yes | downloading the release |
| `tar` | tar | tar | yes | unpacking it |
| `sha256sum` | coreutils | coreutils | yes | checking it |
| `gh` | gh | gh | optional | verifying the release's build provenance |

## Building the Tandem engine (needs an NVIDIA GPU) (`engine`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `nvidia-smi` | nvidia-utils (comes with the NVIDIA driver) | xorg-x11-drv-nvidia-cuda | yes | finding the GPU and its memory |
| `nvcc` | nvidia-cuda-toolkit | cuda-toolkit | yes | the CUDA compiler |
| `cmake` 3.14+ | cmake | cmake | yes | configuring the build |
| `gcc` | build-essential | gcc | yes | C compiler |
| `g++` | build-essential | gcc-c++ | yes | C++ compiler |
| `make` | build-essential | make | yes | running the build |

## Desktop control (DeskDive is built from source) (`desktop`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `cargo` 1.89+ | rustup (then: rustup default stable) | rustup | optional | building DeskDive; without it the installer fetches Rust for the build and removes it again |
| `gcc` | build-essential | gcc | yes | the linker Rust uses |
| `wmctrl` | wmctrl | wmctrl | optional | listing and raising windows; the installer tries to fetch it without root if it is missing |
| `apt` | apt |  | optional | fetching wmctrl without root, on Debian and Ubuntu only |
| `dpkg` | dpkg |  | optional | unpacking the fetched wmctrl package into the install folder |

## Voice typing (`listen`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `libportaudio.so.2` | libportaudio2 | portaudio | optional | recording from a microphone |
| `arecord` or `parecord`, `pw-record` | alsa-utils | alsa-utils | optional | a recording tool for live dictation |

## Ways of asking questions (`interface`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `whiptail` | whiptail | newt | optional | the --ui dialog boxes; the full-screen and plain interfaces need nothing |

## Programs the installer uses that Hermes's own installer brings (nothing to install) (`provided`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `uv` or `uvx` |  |  | comes with Hermes | hash-locked Python environments for speech and voice typing; llmfit |
| `npm` |  |  | comes with Hermes | the browser tool, from a lock file |
| `node` |  |  | comes with Hermes | runs the browser tool |
| `ffmpeg` |  |  | comes with Hermes | decoding audio for voice typing |

## Used only if present (`optional-tools`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `llmfit` |  |  | optional | model suggestions; fetched with uv when missing |
| `hf` |  |  | optional | noted by local-coworker hardware; the installer downloads models itself |
| `pgrep` | procps | procps-ng | optional | local-coworker doctor looks for a running engine |

## The bubblewrap sandbox plugin (`sandbox`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `bwrap` 0.9+ | bubblewrap | bubblewrap | yes | the sandbox itself; it must also be allowed to create user namespaces |
| `prlimit` | util-linux | util-linux | yes | memory, CPU and process limits inside the sandbox |
| `sysctl` | procps | procps-ng | optional | explaining why a sandbox would not start |

## The document reader (/read) (`reader`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `pdftoppm` | poppler-utils | poppler-utils | yes | turning PDF pages into pictures for the reader |
| `pdfinfo` | poppler-utils | poppler-utils | yes | counting the pages of a PDF |

## Opening the Obsidian vault (/brain open) (`brain`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `xdg-open` | xdg-utils | xdg-utils | optional | opening the vault in Obsidian, or in the file manager without it |
| `xdg-mime` | xdg-utils | xdg-utils | optional | finding out whether Obsidian is installed |

## The document skills (used by the agent, not by the installer) (`documents`)

| Needs | Ubuntu or Debian | Fedora | Required | Why |
|---|---|---|---|---|
| `soffice` | libreoffice | libreoffice | optional | converting and recalculating Office files |
| `pandoc` | pandoc | pandoc | optional | reading and converting Word documents |
| `pdftoppm` | poppler-utils | poppler-utils | optional | turning PDF pages into images |

