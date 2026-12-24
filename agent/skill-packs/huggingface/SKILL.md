---
name: huggingface
description: Hugging Face ecosystem across nine areas - Hub best practices, memory and VRAM estimation, running models locally with quantization, Gradio apps and Spaces, Transformers.js for in-browser inference, LLM fine-tuning (SFT, LoRA, QLoRA, Unsloth, GGUF export), TRL alignment (DPO, GRPO, reward modelling), sentence-transformer and cross-encoder embedding training, and vision training (image classification, object detection, SAM, timm). Use whenever the user works with Hugging Face libraries or the Hub - fine-tuning or aligning a model, picking a model that fits their GPU, quantizing for local inference, building a Gradio demo or Space, running a model in the browser with WebGPU, training embeddings or a reranker, training a vision model, estimating cost or VRAM, or converting and pushing checkpoints - including when they name only a library (transformers, trl, peft, gradio, sentence-transformers, timm, transformers.js) or a task without saying Hugging Face.
license: Apache-2.0
allowed-tools: Read Write Edit Bash
compatibility: Python 3.10+ for the training and utility scripts; individual guides pin their own library versions. GPU training scripts assume CUDA, with macOS/MPS notes in the LLM trainer guide. Hub uploads and gated models need an HF token (hf auth login or HF_TOKEN). Transformers.js is JavaScript and runs in the browser or Node, not Python.
metadata:
  version: "1.0"
  composed-from: "hf-mem, huggingface-best, huggingface-gradio, huggingface-llm-trainer, huggingface-local-models, train-sentence-transformers, trl-training, transformers-js, huggingface-vision-trainer (huggingface/skills)"
---

# Hugging Face

Nine areas of the Hugging Face ecosystem in one skill. These are mostly independent — you
are usually in exactly one of them — so route to the single guide that matches and read
only that. The guides are large, and loading several at once crowds out the actual work.

## Running on Hermes

- **Train and run on this machine.** That is what a local setup is for, and it keeps the data here. Free the graphics card first if the job needs it: the chat model uses it too, so say so before a long run.
- **Money and uploads need a yes.** Hugging Face Jobs, paid endpoints and Spaces cost money, and `push_to_hub` uploads the model. Name the cost and what would be uploaded, and wait for the answer. Make a new repository private unless the user says otherwise.
- **Tools.** Some guides name tools of other programs. `hf_jobs`, `hf_whoami`, `hf_doc_search` and `hf_doc_fetch` do not exist here: use the `hf` command in the `terminal`, and `web_extract` for documentation. For `AskUserQuestion` use `clarify`. Read, Write, Edit and Bash are `read_file`, `write_file`, `patch` and `terminal`.
- **Missing programs.** Check that `uv`, `hf` or a library is there before you rely on it. If it is missing, say which one and what it is for. Do not install system packages yourself.

## Route to the right guide

| The task | Guide |
| -------- | ----- |
| Fine-tune an LLM — SFT, LoRA, QLoRA, Unsloth, GGUF export, training cost | `guides/llm-trainer.md` |
| Align a model — DPO, GRPO, PPO, reward modelling, preference data | `guides/trl.md` |
| Train embeddings, a reranker, or a sparse encoder | `guides/sentence-transformers.md` |
| Train a vision model — image classification, object detection, SAM, timm | `guides/vision-trainer.md` |
| Run a model locally — quantization, GGUF, picking a model that fits the GPU | `guides/local-models.md` |
| Will this model fit? VRAM and memory estimation | `guides/memory.md` |
| Build a Gradio app, demo, or Space | `guides/gradio.md` |
| Run inference in the browser or Node with WebGPU | `guides/transformers-js.md` |
| Idiomatic Hub and library usage, conventions, common mistakes | `guides/best-practices.md` |

Read the matching guide before writing code. Each one points into `references/<area>/` for
depth and `scripts/<area>/` for runnable templates — follow those only when the guide
alone does not answer the question.

## When the route isn't obvious

**"Fine-tune" vs "align."** Teaching a model a task, format, or domain from labelled
examples is supervised fine-tuning → `llm-trainer`. Teaching it which of two responses a
human prefers, or optimizing against a reward, is alignment → `trl`. The tell is the data:
prompt-completion pairs mean SFT, preference pairs or a reward signal mean TRL. Most real
projects do SFT first and align afterwards.

**"Train an embedding model" vs "fine-tune an LLM."** Both are training, different
objectives. If the output is a vector for retrieval, similarity, clustering, or reranking,
it is `sentence-transformers` even when the base is a decoder LLM. If the output is
generated text, it is `llm-trainer`.

**"Will this run on my GPU?"** `memory.md` estimates the footprint and is the fast answer.
`local-models.md` is what you want next — it covers the quantization and format choices
that change the answer. Ask the estimate first, then act on it.

**"Deploy this" / "make a demo."** A shareable UI or Space is `gradio`. Inference with no
server, running on the user's own device, is `transformers-js`. The deciding question is
where the model executes, not what the interface looks like.

**Anything Hub-shaped that isn't training.** Repo layout, model cards, `from_pretrained`
conventions, dataset loading, and the mistakes people repeatedly make live in
`best-practices.md`. When a request is about *using* the ecosystem rather than training
something, start there.

## Conventions across all nine areas

**Check that it fits before you start.** Training runs and model downloads fail late and
expensively. Estimate VRAM (`guides/memory.md`) and inspect the dataset
(`scripts/llm-trainer/dataset_inspector.py`) before launching anything long — the cheapest
bug is the one found before the GPU is allocated.

**Authenticate once, never in source.** `hf auth login`, or `HF_TOKEN` from a secret
manager. Never paste a token into a notebook, a script, or a Space's committed files. Use
a read-scoped token unless you are pushing.

**Pin versions when results must reproduce.** This ecosystem moves quickly and APIs shift
between minor releases. Each guide names the versions it was written against; record what
you actually used alongside the run.

**Start smaller than the target.** A subset of the data, a smaller base model, and a few
steps will surface config errors, tokenizer mismatches, and OOM in minutes rather than
hours. Scale up only once a short run completes end to end.

**Report the evaluation, not just the loss.** A training curve is not a result. Hold out
data, measure the metric the task actually cares about, and compare against the untrained
baseline — plenty of fine-tunes are worse than the base model on the thing that matters.

**Prefer the bundled script to writing from scratch.** The `scripts/` directories contain
tested training templates with the argument handling and gotchas already worked out.
Reading one is usually faster than reassembling the same recipe from documentation.

## What's bundled

```
huggingface/
├── guides/                  # one per area — start here
│   ├── best-practices.md    memory.md          local-models.md
│   ├── gradio.md            transformers-js.md
│   └── llm-trainer.md       trl.md             sentence-transformers.md   vision-trainer.md
├── references/
│   ├── llm-trainer/         # training methods & patterns, hardware, GGUF, Unsloth,
│   │                        # Trackio, Hub saving, macOS, reliability, troubleshooting
│   ├── sentence-transformers/ # losses and evaluators for bi-/cross-/sparse encoders,
│   │                        # dataset formats, base-model choice, training args, HF Jobs
│   ├── transformers-js/     # pipelines, model registry & architectures, text generation,
│   │                        # configuration, caching, examples
│   ├── vision-trainer/      # classification and detection notebooks, SAM2, timm,
│   │                        # Hub saving, reliability
│   ├── local-models/        # hardware, Hub discovery, quantization
│   └── gradio/              # worked examples
└── scripts/
    ├── llm-trainer/         # SFT / DPO / GRPO / Unsloth templates, dataset inspector,
    │                        # cost estimator, benchmarks, GGUF conversion
    ├── sentence-transformers/ # bi-encoder, cross-encoder, sparse, distillation,
    │                        # Matryoshka, LoRA, multilingual, hard-negative mining
    └── vision-trainer/      # classification, detection, SAM segmentation,
                             # dataset inspector, cost estimator
```

`hf-mem`, `huggingface-best`, and `trl-training` ship as guides only — they are reference
knowledge with no scripts of their own.

Note that `llm-trainer` and `vision-trainer` each carry their own `dataset_inspector.py`,
`estimate_cost.py`, `hub_saving.md`, and `reliability_principles.md`, and `llm-trainer` and
`sentence-transformers` each carry a `hardware_guide.md` and `troubleshooting.md`. These
are genuinely different files tuned to their domain, which is why they are namespaced
rather than merged — use the one belonging to the area you are working in.

## Attribution

Composed from nine skills in the `huggingface/skills` repository: `hf-mem`,
`huggingface-best`, `huggingface-gradio`, `huggingface-llm-trainer`,
`huggingface-local-models`, `train-sentence-transformers`, `trl-training`,
`transformers-js`, and `huggingface-vision-trainer`. Apart from where and how a
run is started, guide bodies are preserved from the originals, with cross-reference paths updated for this layout.
