# Third-party notices

Local Coworker is MIT licensed. It does not contain the projects below; it fetches them at install time from their own repositories, at the versions in `pins.json`. Each keeps its own licence.

| Project | Used for | Licence |
|---|---|---|
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) (Nous Research) | The agent | MIT |
| [Tandem.cpp](https://github.com/ewhacc/tandem.cpp), a fork of [llama.cpp](https://github.com/ggml-org/llama.cpp) | Model engine | MIT |
| [DeskDive](https://github.com/lymvista/DeskDive) | Desktop control | MIT or Apache-2.0 |
| [Playwright MCP](https://github.com/microsoft/playwright-mcp) (Microsoft) | Browser control | Apache-2.0 |
| [Ponytail](https://github.com/DietrichGebert/ponytail) | Workflow add-on | MIT |
| [Superpowers](https://github.com/obra/superpowers) | Workflow add-on | see its repository |
| [Humanizer](https://github.com/blader/humanizer) | Writing skill | see its repository |
| [Caveman](https://github.com/JuliusBrussee/caveman) | Terse-output skill | see its repository |
| [llmfit](https://github.com/AlexsJones/llmfit) | Model suggestions | MIT |
| [qwen-tts](https://pypi.org/project/qwen-tts/) and Qwen3-TTS weights (Alibaba) | Spoken replies | see the model card |
| nemotron-speech-streaming-en-0.6b (NVIDIA), ONNX packaging by Microsoft | Voice typing | NVIDIA Open Model License (weights), MIT (packaging) |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime), [NumPy](https://numpy.org) | Voice typing runtime | MIT, BSD-3-Clause |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and Whisper weights (OpenAI) | Optional voice typing | MIT |

The files in `patches/` are changes to Hermes Agent, Tandem.cpp and DeskDive and are offered under the licence of the project each one changes.

`overlay/plugins/desktop-control`, `overlay/plugins/project-brain`, the skills in `overlay/skills` and everything in `kit/` were written for this project and are MIT licensed.

Model weights are not part of this repository. The installer downloads the ones you choose from their publishers on Hugging Face and shows where each comes from. Read a model's licence on its page before using it for anything that matters.
