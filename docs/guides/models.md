# Models

How to see which models suit your machine, add and remove them, and choose the one the agent uses by default.

## See what fits this machine

```bash
kit models catalog
```

This lists the tested models in the [model catalogue](../reference/model-catalog.md) with a verdict for this machine. A `*` marks the ones recommended here. The verdicts:

| Verdict | Means |
|---|---|
| Fits on the GPU | The whole model and its cache fit in GPU memory. Fast |
| Runs with part on the CPU | For a mixture-of-experts model on Tandem, the experts stay in RAM and the GPU caches the busiest ones, which is still fast. For a dense model, the share that does not fit runs on the CPU, which is slower |
| Larger than memory | Only a mixture-of-experts model on Tandem, read from disk. Usable only while its prompt cache is warm, and very slow otherwise |
| Does not fit | Not offered |

Before a model is downloaded only its size is known, so the verdict is coarse. Settings measured on real hardware are kept in `profiles/` in the repository and used on a machine that matches; anywhere else the installer writes an estimate, labels it as one, and `kit doctor` lists it until it has been checked.

## Add a model

=== "From the catalogue"

    ```bash
    kit add model                              # choose from a list
    kit add model Qwen4-35B-A3B-UD-IQ4_XS      # or name it
    ```

    Every file is pinned to a repository revision, a byte size and a SHA-256, and is checked after it downloads. A file that fails the check is deleted.

=== "By link"

    ```bash
    kit models inspect hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M   # look before you download
    kit add model hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M
    ```

    See [Adding a model by link](#adding-a-model-by-link).

=== "From files you already have"

    ```bash
    kit add model Qwen4-35B-A3B-UD-IQ4_XS --models-from ~/models
    ```

    A file is linked instead of downloaded only if it matches the pinned checksum, or, where no checksum is known, has exactly the expected name and size. The same option works for the whole install: `./install.sh --models-from ~/models`.

After adding a model, the kit rewrites the launch profiles, reassigns the roles (below) and runs `kit doctor`. Start a new chat, or use `/model`, to use it.

### Adding a model by link

A link can be any of these:

| Form | Example |
|---|---|
| A repository | `user/repo` or `https://huggingface.co/user/repo` |
| A repository and a quantisation | `user/repo:Q4_K_M` or `hf.co/user/repo:Q4_K_M` |
| One folder | `https://huggingface.co/user/repo/tree/main/UD-IQ4_XS` |
| One file | `https://huggingface.co/user/repo/blob/main/model.gguf` |

The kit reads the GGUF file's header over the network, without downloading the file, to tell what kind of model it is, how long a context it was trained for and whether it has an image projector. Then it judges the fit. When a repository has several quantisations, it picks the largest one with the best verdict.

The revision is fixed when you add the model: the files are verified against the checksums Hugging Face lists for the commit the branch pointed at then.

!!! warning "A model from a link is not tested"
    The kit checks that the file is the one Hugging Face lists, that it fits, and that it has a chat template. It does not know whether the model calls tools well, or what it was trained to do.

### Finding models to add

```bash
kit models llmfit            # llmfit's picks for this hardware
kit models llmfit coding     # for a use case: general, coding, reasoning, chat, multimodal
kit models suggest           # trending on Hugging Face, filtered to what fits
kit models suggest qwen      # ... matching words
```

Each suggestion ends with the `kit add model` line that installs it. [llmfit](https://github.com/AlexsJones/llmfit) scores models for stock llama.cpp and does not know the Tandem engine, so it may undersell a mixture-of-experts model that Tandem runs well. It is fetched when first needed, at a pinned version, and only when you ask.

A gated model needs a Hugging Face token: `kit add key huggingface`.

## Remove a model

```bash
kit list                         # the installed models and their IDs
kit remove model <model-id>
```

The model's files are deleted, except a file another installed model also uses. A model file you linked with `--models-from` is a link: the link goes, your file stays. Afterwards the kit chooses the default model and the roles again from what is left, so a default you set with `kit default` may need setting again.

## The default model and reasoning level

```bash
kit default                                     # show
kit default Qwen4-35B-A3B-UD-IQ4_XS --effort low
```

`--effort` is one of `none`, `minimal`, `low`, `medium`, `high`, `xhigh`. Lower is faster; higher thinks longer before acting. In a chat, `/model` switches model and `/effort low` changes the level for that chat (`--global` to keep it).

The installer sets `low` for the tested models that were measured faster that way. For Qwen4 35B-A3B, browser and desktop steps were three to six times faster at `low` than at the model's own default.

## Roles: which model does what

With more than one model installed, the kit gives them roles:

| Role | Chosen as |
|---|---|
| Default | The fastest model for this machine that is not marked as a worker |
| Reads images | The fastest model with an image projector |
| Worker | The smallest model marked as a worker in the catalogue; otherwise the smallest other model, if it fits on the GPU |

When there is a worker, Hermes can hand tasks to it in parallel: the kit sets up a route called `swarm` for the worker and `base` for the default, plus a route for each other model, with up to five children at once. On one GPU only one model is loaded at a time, so routes to different models take turns. `kit list` shows the roles.

## Checking the catalogue

```bash
kit models verify
```

Compares every catalogue file with Hugging Face by repository, path and byte size, and exits with 1 if any differ. CI and maintainers use it; you do not need to.

## Related

- [Context window](context-window.md): how much each model keeps in view.
- [Engines and speed](../concepts/engines.md): why a model bigger than the GPU can still be fast.
- [Cloud models and keys](cloud-models.md).
