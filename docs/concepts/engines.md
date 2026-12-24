# Engines and speed

The engine is the program that runs a model on your hardware. local-coworker offers two, and most of how fast the agent feels comes from the engine, the model and its reasoning level, not from the tools.

## The two engines

| | Tandem.cpp | Hermes's own llama.cpp |
|---|---|---|
| What it is | A fork of llama.cpp by ewhacc, v0.7.3, built on your machine from a pinned commit with two patches | The engine Hermes Agent ships |
| Needs | An NVIDIA GPU, the CUDA toolkit, `cmake`, a C++ compiler. About ten minutes to build | Nothing to build |
| Best for | Mixture-of-experts models larger than the GPU | Models that fit on the GPU |
| Runs | Every model the other engine runs, and the catalogue models marked *Tandem only* | Catalogue models marked *either* |
| Launch settings | Per-model launch profiles written by Local Coworker | The window and the number of conversations from Local Coworker, the rest from Hermes |

The installer recommends Tandem wherever it can be built. Choose the other with `--no-tandem` or at the engine question.

On both, every conversation has a window of its own. Left to itself, Hermes's engine opens four places over one shared window, so a swarm runs out of context while each worker is still short. Local Coworker sets the number of conversations that fit; when it has no measured window for a model, that is one, and workers then take turns.

## Why a model bigger than the GPU can be fast

A mixture-of-experts (MoE) model has many expert blocks but uses only a few for each token. Qwen4 35B-A3B, for example, has 35 billion parameters but about 3 billion active per token. Tandem keeps all the experts in system memory and caches the busiest ones on the GPU, so most tokens are computed from GPU memory even though the whole model does not fit there.

A dense model uses all its weights for every token. When one does not fit on the GPU, the part that does not fit runs on the CPU, which is several times slower.

On the 20 GiB test GPU:

| Model | Kind | Size | Writes | Window |
|---|---|---|---|---|
| Qwen4 35B-A3B | MoE, 3B active | 31 GiB | 75 tokens/s | 272K |
| Qwen3.8 27B | Dense | 16 GiB | 14 tokens/s | 262K |
| GLM-5.3-Flash | MoE, 18B active | 113 GiB, larger than RAM | 4 to 5 tokens/s | 272K |

These speeds are for a short conversation. A long one is slower: with 269,801 tokens in the window, Qwen4 writes 21 tokens/s. Qwen4 is larger than the GPU and still the fastest. GLM-5.3-Flash is larger than system memory too and is read from disk: usable, but a cold 128K prompt took 49 minutes. Every catalogue measurement is in the [model catalogue](../reference/model-catalog.md).

## Speed verdicts

Before a model is downloaded, only its size is known, so the installer's verdict is coarse:

| Verdict | Means | Speed |
|---|---|---|
| Fits on the GPU | Model and cache fit in GPU memory | Fast |
| Runs with part on the CPU | MoE on Tandem: experts in RAM, busiest on the GPU | Fast |
| | Dense: the share that does not fit runs on the CPU | Medium if three quarters or more fit, otherwise slow |
| Larger than memory | MoE on Tandem, read from disk | Very slow unless its prompt cache is warm |
| Does not fit | | Not offered |

## Measured and estimated settings

The engine's launch settings (how much goes on the GPU, the expert cache, the context window) were measured on the test host and are kept in the repository's `config/hardware/` folder with a hardware fingerprint: GPU name, VRAM, RAM rounded to 8 GiB, CUDA version and engine build. On a machine that matches, they are used as they are. Anywhere else Local Coworker derives conservative settings from each model's file header, marks them as estimates, and `local-coworker doctor` lists them until they have been checked.

If you measure settings that work on your hardware, [contributing them](../about/contributing.md) helps the next person with the same GPU.

## Where the time goes

On the test host the tools took 0.1 to 0.2 seconds per call; almost all the rest was the model thinking. That is why:

- the installer prefers Qwen4 35B-A3B where it can run, as the fastest model there for browser and desktop steps;
- it sets that model to think briefly (`low`), which made browser and desktop steps three to six times faster;
- the desktop skill asks the model to keep its thinking for a desktop step to a sentence or two;
- DeskDive was patched so one call can act and return the screenshot, instead of two.

A browser task (open a page, follow a link, report the heading) took 100 seconds on Qwen3.8 27B before tuning, and 17 to 25 seconds on Qwen4 at low reasoning once the model was loaded. The first request after a model loads is slower: 33 to 84 seconds for the same task.

These are single runs on one machine. Treat them as indications.

## CUDA versions

The engine is built in CI under CUDA 12.4, 12.8, 13.0 and 13.5 in NVIDIA's own containers. The same two patches are applied under all of them: a guard in the expert cache, and support for ternary models on the GPU. That proves it compiles, links and starts; whether it runs well on a GPU other than the test host's is not yet known. See [Reproducibility](../reproducibility.md#cuda).
