# Third-party notices

Local Coworker is MIT licensed. With one exception, named after the table, it does not contain the projects below: it fetches them at install time from their own repositories, at the versions in `config/versions.json`. Each keeps its own licence.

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
| [awesome-copilot](https://github.com/github/awesome-copilot) (GitHub, Inc. and contributors): `doublecheck` | Skill pack | MIT |
| [research-hound](https://github.com/AlveeeRahman/research-hound), composed from K-Dense AI's scientific-agent-skills | Skill pack | MIT |
| [skill-vision](https://github.com/AlveeeRahman/skill-vision) | Skill pack | MIT |
| [agent-oracle](https://github.com/AlveeeRahman/agent-oracle) | Skill pack | MIT |
| [anthropics/skills](https://github.com/anthropics/skills): `docx`, `pptx`, `xlsx`, `skill-creator`, `mcp-builder` | Skill packs | Apache-2.0 (each skill carries its LICENSE.txt) |
| [openai/skills](https://github.com/openai/skills): `security-best-practices` | Skill pack | Apache-2.0 (the skill carries its LICENSE.txt) |
| Hermes official plugins `advanced-delegation`, `bubblewrap` (MIT) and `hermes-security` (Apache-2.0, with portions from OpenAI under Apache-2.0) | Plugins, installed through Hermes's catalogue | as stated |
| [obsidian-skills](https://github.com/obsidianmd/obsidian-skills) (Obsidian): the `obsidian` plugin | Plugin, installed through Hermes's plugin installer | MIT |
| [claude-skills](https://github.com/alirezarezvani/claude-skills) (Alireza Rezvani): `agent-workflow-designer`, `skill-tester`, `mcp-server-builder` | Skill pack | MIT |
| [blender-skills](https://github.com/EL4CTEO/blender-skills) (EL4CTEO) | Skill pack | MIT |
| [webgl-animation-skills](https://github.com/iart-ai/webgl-animation-skills) (iart.ai): `threejs-animation` | Skill pack | MIT |
| Hermes Agent's optional skills `llm-wiki`, `research-paper-writing`, `grill-me` (after Matt Pocock's grilling skill), `ast-grep` | Skill pack | MIT |
| [llmfit](https://github.com/AlexsJones/llmfit) | Model suggestions | MIT |
| [GLM-OCR](https://huggingface.co/zai-org/GLM-OCR) (Z.ai), GGUF files by ggml-org | Document reader | MIT |
| [qwen-tts](https://pypi.org/project/qwen-tts/) and Qwen3-TTS weights (Alibaba) | Spoken replies | see the model card |
| nemotron-speech-streaming-en-0.6b (NVIDIA), ONNX packaging by Microsoft | Voice typing | NVIDIA Open Model License (weights), MIT (packaging) |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime), [NumPy](https://numpy.org) | Voice typing runtime | MIT, BSD-3-Clause |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and Whisper weights (OpenAI) | Optional voice typing | MIT |

The files in `patches/` are changes to Hermes Agent, Tandem.cpp and DeskDive and are offered under the licence of the project each one changes.

`agent/plugins/desktop-control`, `agent/plugins/local-coworker`, `agent/plugins/project-brain`, the skills in `agent/skills` and everything in `src/` were written for this project and are MIT licensed. One of those skills, `agent/skills/research/agent-reach`, is a Hermes adaptation of [Agent-Reach](https://github.com/Panniantong/Agent-Reach) (MIT).

[Mermaid](https://github.com/mermaid-js/mermaid) (MIT) draws the documentation site's diagrams, and the site ships its own copy. `docs-site/package.py vendor` fetches it at the version and hashes in `requirements/docs/vendor.json` and puts its licence beside it.

Model weights are not part of this repository. The installer downloads the ones you choose from their publishers on Hugging Face and shows where each comes from. Read a model's licence on its page before using it for anything that matters.

## Contained in this repository

Two skills in `agent/skill-packs/` are other people's work, joined and rearranged. Each folder holds the licence texts and a NOTICE that says what was changed.

| Skill | From | Licence |
|---|---|---|
| `huggingface` | nine skills of [huggingface/skills](https://github.com/huggingface/skills) | Apache-2.0 |
| `machine-learning` | three skills of [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) | MIT; its parts state BSD-3-Clause (`scikit-learn`) and Apache-2.0 (`transformers`, `timesfm-forecasting`) |
