# Third-party notices

Local Coworker is MIT licensed. It does not contain the projects below; it fetches them at install time from their own repositories, at the versions in `pins.json`. Each keeps its own licence.

| Project | Used for | Licence |
|---|---|---|
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research) | The agent | MIT |
| [Tandem.cpp](https://github.com/ewhacc/tandem.cpp), a fork of [llama.cpp](https://github.com/ggml-org/llama.cpp) | Model engine | MIT |
| [DeskDive](https://github.com/lymvista/DeskDive) | Desktop control | MIT or Apache-2.0 |
| [Playwright MCP](https://github.com/microsoft/playwright-mcp) (Microsoft) | Browser control | Apache-2.0 |
| [Ponytail](https://github.com/DietrichGebert/ponytail) | Workflow add-on | MIT |
| [Superpowers](https://github.com/obra/superpowers) | Workflow add-on | MIT |
| [Humanizer](https://github.com/blader/humanizer) | Writing skill | MIT |
| [Caveman](https://github.com/JuliusBrussee/caveman) | Terse-output skill | Apache-2.0 |
| [doublecheck](https://github.com/github/awesome-copilot/tree/main/skills/doublecheck), from GitHub's awesome-copilot | Skill pack | MIT |
| [research-hound](https://github.com/AlveeeRahman/research-hound), composed from K-Dense AI's scientific-agent-skills | Skill pack | MIT |
| [skill-vision](https://github.com/AlveeeRahman/skill-vision) | Skill pack | MIT |
| [agent-oracle](https://github.com/AlveeeRahman/agent-oracle) | Skill pack | MIT |
| [pm-ba-claude-skills](https://github.com/luckybajaj22031996/pm-ba-claude-skills) | Skill pack | MIT |
| [avoid-ai-writing](https://github.com/conorbronsdon/avoid-ai-writing) | Skill pack | MIT |
| [anthropics/skills](https://github.com/anthropics/skills): `docx`, `pptx`, `xlsx` | Skill pack | Apache-2.0 (each skill carries its LICENSE.txt) |
| [openai/skills](https://github.com/openai/skills): `security-threat-model`, `security-best-practices` | Skill pack | Apache-2.0 (each skill carries its LICENSE.txt) |
| Hermes official plugins `agent-importers`, `bubblewrap` (MIT) and `hermes-security` (Apache-2.0, with portions from OpenAI under Apache-2.0) | Plugins, installed through Hermes's catalogue | as stated |
| Hermes Agent's optional skills `llm-wiki`, `research-paper-writing`, `grill-me` (after Matt Pocock's grilling skill), `ast-grep` | Skill pack | MIT |
| [planning-with-files](https://github.com/OthmanAdi/planning-with-files) | Optional plugin | MIT |
| [hermes-lcm](https://github.com/stephenschoettler/hermes-lcm) | Optional plugin | MIT |
| [llmfit](https://github.com/AlexsJones/llmfit) | Model suggestions | MIT |
| [qwen-tts](https://pypi.org/project/qwen-tts/) and Qwen3-TTS weights (Alibaba) | Spoken replies | see the model card |
| nemotron-speech-streaming-en-0.6b (NVIDIA), ONNX packaging by Microsoft | Voice typing | NVIDIA Open Model License (weights), MIT (packaging) |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime), [NumPy](https://numpy.org) | Voice typing runtime | MIT, BSD-3-Clause |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and Whisper weights (OpenAI) | Optional voice typing | MIT |

The files in `patches/` are changes to Hermes Agent, Tandem.cpp and DeskDive and are offered under the licence of the project each one changes.

`overlay/plugins/desktop-control`, `overlay/plugins/project-brain`, the skills in `overlay/skills` and everything in `kit/` were written for this project and are MIT licensed. One of those skills, `overlay/skills/research/agent-reach`, is a Hermes adaptation of [Agent-Reach](https://github.com/Panniantong/Agent-Reach) (MIT).

[Mermaid](https://github.com/mermaid-js/mermaid) (MIT) draws the documentation site's diagrams, and the site ships its own copy. `docs-site/package.py vendor` fetches it at the version and hashes in `locks/docs/vendor.json` and puts its licence beside it.

Model weights are not part of this repository. The installer downloads the ones you choose from their publishers on Hugging Face and shows where each comes from. Read a model's licence on its page before using it for anything that matters.
