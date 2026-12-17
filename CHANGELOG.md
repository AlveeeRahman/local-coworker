# Changelog

## Unreleased

First public version.

- One-script install of Hermes Agent with local models, project memory, browser control, desktop control, spoken replies and voice typing.
- Full-screen terminal installer (Python `curses`), with whiptail, plain-prompt and answers-file alternatives, and a review step that lets you change answers.
- Engine choice: Tandem.cpp, or Hermes's own llama.cpp.
- Models from a tested catalogue, llmfit, Hugging Face's trending list or a pasted link. Every catalogue file is pinned by commit, size and SHA-256.
- Voice typing with NVIDIA's Nemotron streaming model as the default, Whisper as the alternative, and a text processor with a personal word list.
- `kit doctor`, `add`, `remove`, `list`, `default`, `models`, `profiles`, `repin`, `adopt`.
- Hardening after an independent review: tokens do not follow redirects to other hosts, network data is validated and stripped of terminal control sequences where it enters, downloads are bounded and verified, speech commands are built from quoted paths, install stages survive interruption, and `--dry-run` runs no downloaded code.
