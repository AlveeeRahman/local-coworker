# Models

How to see which models suit your machine, add and remove them, and choose the one the agent uses by default.

## See what fits this machine

```bash
local-coworker models catalog
```

This lists the tested models in the [model catalogue](../reference/model-catalog.md) with a verdict for this machine. A `*` marks the ones recommended here. The verdicts:

| Verdict | Means |
|---|---|
| Fits on the GPU | The whole model and its cache fit in GPU memory. Fast |
| Runs with part on the CPU | For a mixture-of-experts model on Tandem, the experts stay in RAM and the GPU caches the busiest ones, which is still fast. For a dense model, the share that does not fit runs on the CPU, which is slower |
| Larger than memory | Only a mixture-of-experts model on Tandem, read from disk. Usable only while its prompt cache is warm, and very slow otherwise |
| Does not fit | Not offered |

Before a model is downloaded only its size is known, so the verdict is coarse. Settings measured on real hardware are kept in `config/hardware/` in the repository and used on a machine that matches; anywhere else the installer writes an estimate, labels it as one, and `local-coworker doctor` lists it until it has been checked.

## Add a model

=== "From the catalogue"

    ```bash
    local-coworker add model                              # choose from a list
    local-coworker add model Qwen4-35B-A3B-UD-IQ4_XS      # or name it
    ```

    Every file is pinned to a repository revision, a byte size and a SHA-256, and is checked after it downloads. A file that fails the check is deleted.

=== "By link"

    ```bash
    local-coworker models inspect hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M   # look before you download
    local-coworker add model hf.co/unsloth/Qwen3.8-27B-GGUF:Q4_K_M
    ```

    See [Adding a model by link](#adding-a-model-by-link).

=== "From files you already have"

    ```bash
    local-coworker add model Qwen4-35B-A3B-UD-IQ4_XS --models-from ~/models
    ```

    A file is linked instead of downloaded only if it matches the pinned checksum, or, where no checksum is known, has exactly the expected name and size. The same option works for the whole install: `./install.sh --models-from ~/models`.

After adding a model, Local Coworker rewrites the launch profiles, reassigns the roles (below) and runs `local-coworker doctor`. Start a new chat, or use `/model`, to use it.

### Adding a model by link

A link can be any of these:

| Form | Example |
|---|---|
| A repository | `user/repo` or `https://huggingface.co/user/repo` |
| A repository and a quantisation | `user/repo:Q4_K_M` or `hf.co/user/repo:Q4_K_M` |
| One folder | `https://huggingface.co/user/repo/tree/main/UD-IQ4_XS` |
| One file | `https://huggingface.co/user/repo/blob/main/model.gguf` |

Local Coworker reads the GGUF file's header over the network, without downloading the file, to tell what kind of model it is, how long a context it was trained for and whether it has an image projector. Then it judges the fit. When a repository has several quantisations, it picks the largest one with the best verdict.

The revision is fixed when you add the model: the files are verified against the checksums Hugging Face lists for the commit the branch pointed at then.

!!! warning "A model from a link is not tested"
    Local Coworker checks that the file is the one Hugging Face lists, that it fits, and that it has a chat template. It does not know what the model was trained to do. Whether it calls tools and fits at its window is what `local-coworker doctor --models <model-id>` finds out.

### Models that cannot call tools

A chat template says whether a model was made to call tools, and the model test checks it. For a model that cannot, the agent offers no tools at all and the `/` list leaves out the commands that need them. Such a model can still talk, and answer about a document you gave it with `/read`.

This never happens without a word. The model test, `local-coworker doctor` and the chat each name the model, say why, and give the command that turns the tools back on. It works on both engines, and your choice stays when you install the model again:

```bash
local-coworker profiles --model ID --tools on      # or off; auto goes back to what the test said
```

The test takes tools away only after five wrong answers in a row to the same question, because models that call tools well miss one now and then.

### Finding models to add

```bash
local-coworker models llmfit            # llmfit's picks for this hardware
local-coworker models llmfit coding     # for a use case: general, coding, reasoning, chat, multimodal
local-coworker models suggest           # trending on Hugging Face, filtered to what fits
local-coworker models suggest qwen      # ... matching words
```

Each suggestion ends with the `local-coworker add model` line that installs it. [llmfit](https://github.com/AlexsJones/llmfit) scores models for stock llama.cpp and does not know the Tandem engine, so it may undersell a mixture-of-experts model that Tandem runs well. It is fetched when first needed, at a pinned version, and only when you ask.

A gated model needs a Hugging Face token: `local-coworker add key huggingface`.

## Remove a model

```bash
local-coworker list                         # the installed models and their IDs
local-coworker remove model <model-id>
```

The model's files are deleted, except a file another installed model also uses. A model file you linked with `--models-from` is a link: the link goes, your file stays. Afterwards Local Coworker chooses the default model and the roles again from what is left, so a default you set with `local-coworker default` may need setting again.

## The default model and reasoning level

```bash
local-coworker default                                     # show
local-coworker default Qwen4-35B-A3B-UD-IQ4_XS --effort low
```

`--effort` is one of `none`, `minimal`, `low`, `medium`, `high`, `xhigh`. Lower is faster; higher thinks longer before acting. In a chat, `/model` switches model and `/effort low` changes the level for that chat (`--global` to keep it).

The installer sets `low` for the tested models that were measured faster that way. For Qwen4 35B-A3B, browser and desktop steps were three to six times faster at `low` than at the model's own default.

## Roles: which model does what

With more than one model installed, Local Coworker gives them roles:

| Role | Chosen as |
|---|---|
| Main (default) | The one you name; otherwise the fastest model for this machine that is not marked as a worker |
| Reads images | The fastest model with an image projector |
| Worker | The one you name; otherwise the smallest model marked as a worker in the catalogue, or the smallest other model if it fits on the GPU |

The installer asks for both. **Choose a small model as the worker.** Several workers run at once and each needs a context window of its own. Beside a 6 GB model there is room for two windows of 262K on a 20 GiB GPU; a second copy of a 30B model does not fit there at all. The installer offers a small one when you picked none.

```bash
local-coworker worker                 # show which model does the work of a swarm
local-coworker worker <model-id>      # change it
local-coworker worker main            # let the main model do it, one conversation after another
```

When there is a worker, Hermes can hand tasks to it in parallel: Local Coworker sets up a route called `swarm` for the worker and `base` for the default, plus a route for each other model. **You say how many workers there are**: "use seven workers" starts seven, each with a task of its own. Without a number the main model takes one for each independent part. Workers run on the small model; a larger one works for the swarm only when you ask for it by name, because on one GPU only one model is loaded at a time. When there are more workers than fit at once, the others take turns. `local-coworker list` shows the roles.

## A swarm: how much context each worker gets

Workers that run at once share the graphics card. The more there are, the less context fits for each. So the installer works out a table for your machine, and a swarm looks its row up when it starts:

```bash
local-coworker swarm                                   # show the table
local-coworker swarm --workers 4 --context 100000      # your own number for one row
local-coworker swarm --workers 4 --context auto        # back to the worked-out one
local-coworker swarm --reset                           # all rows back
local-coworker swarm --measure                         # measure the worker model again
```

**How it is made.** During the install the worker model, and up to two smaller installed models that can stand in for it, are loaded three times each for a second or two: with a small context, with a large one, and with the most workers the first two promise. That shows what the model itself takes and what each token of context adds, on your card and your engine. The rest is one division: the memory that is left, divided by the workers. Trying every combination gives the same table, so nothing cleverer is needed. A refresh measures again only when the card, the engine or the model file has changed.

For example, a 9B worker on a 20 GB card:

| Workers | Context for each |
|---|---|
| 1 or 2 | 262,144 (the model's usual settings) |
| 3 or 4 | 131,072 |
| 5 | 113,664 |
| 6 | 94,208 |
| 7 | 99,328 (notes packed tighter) |
| 8 | 112,640 (from here on packed tightest) |
| 9 | 99,328 |
| 10 | 89,088 |
| 11 | 80,896 |
| 12 | 74,752 |
| 13 | 68,608 |
| more | 68,608, 13 at once; the rest take turns |

Eight workers get more than six because of the packing: once a share would fall below 90,000 tokens, the engine stores the conversations in fewer bits. In a test with 40 questions about a text of 62,000 tokens, the three ways of packing gave 38, 37 and 39 right answers.

A worker gets at least 64,000 tokens, because Hermes starts no agent with less. In real work here, half of the workers used less than 28,000 and none more than 100,000.

**When memory is short.** Each row has fallbacks: the same workers with less context, then fewer at once, then a smaller installed model. A swarm takes the first line that fits what is free at that moment. If the engine still does not start, it takes the next one by itself.

**When a worker fills its share.** At about 85% it writes notes on what it found and what is left to do, and goes on from those; its task always stays in full, and findings that newer notes leave out are carried along. The main model gets a short result (up to 8,000 characters, less when there are many workers). A longer one is kept in full in a file, and the result names it.

**When a worker answers too early.** A small model that is to read a long file tends to stop at the first thing that looks like the answer, or answers without opening the file at all. So the program counts, not the model:

1. It works out from the task which files the worker has to read, whole or in part ("read `log.txt` completely", "lines 2001 to 4000 of `log.txt`"), and tells the worker how many lines that is. When several workers share one file, or the task wants one passage of it, nobody is told to read all of it. When your words leave open how much is meant, nothing is demanded: the worker reads what it needs, and a line under the answer says so.
2. It counts every line the worker gets to see, with whichever tool. When a worker asks for more parts at once than its share holds, it gets the first ones, and the program says of the rest that they were not shown.
3. When the worker answers before the end, it is sent back to the exact line where it stopped: up to five times, and no more once two in a row brought nothing new. The last time, the program puts up to 500 of the missing lines in front of it.
4. What is still missing then is named. The result is marked `incomplete`, with the lines that were not read, and the main model gets to know it. What the worker did is kept all the same, and what it had found before it was sent back is not lost.

When the task asks for the text of a short file itself, the program also checks that the text is in the answer. It cannot check whether an answer is *right*, only whether the worker saw what it was to read. It counts files that the task names by their path, not "everything in this folder", and it asks for nothing when the task says not to read the whole file. PDFs, Office files and databases count by the lines that the reading tool makes of them; pictures and other files without text do not count. `delegation.check_reading: false` turns it off.

**In a git project** each worker of a swarm gets its own copy of the project as it is at that moment, uncommitted changes included, so workers do not write over each other. The project is the one the task names by its full path, otherwise the folder of the chat. When a worker is done, its changes are put into your folder, uncommitted, for you to look at: all of them or, when something goes wrong, none.

- When two workers changed the same lines, or one did not finish, nothing of that worker is put in. Its work stays on a branch, and the result names the files and the command that shows them. The same when a worker ends on another branch or an older state of the project.
- Where a worker's change replaces text of yours that was not committed yet, the old text is kept in git, and the result names the command that shows it (`git show refs/hermes/before/...`). The newest 30 are kept.
- Files that git ignores, such as `.env`, are not in the copies. New ones that a worker made come back too, unless you have a file of that name already. That one is never overwritten, not even when git was told to ignore changes to it. The worker's file then stays in its copy, and the result says where. So does a git repository that a worker made inside its copy. A large build is only named: build it again if you need it.
- If Hermes is stopped while it puts changes in, the half-done step is undone the next time. You are told when a file could not go back because it was changed since.
- There are no copies in your home folder, in a project with submodules or other repositories inside it, with more than 200 MB of uncommitted files, or when the disk is nearly full. The workers are told to change nothing there and to put their changes into their answer; the main model then makes them, one after the other.
- `delegation.worktree_isolation: false` turns this off.

**When something fails.** Nothing is tried without end, and nothing is called done that is not:

- A worker that breaks off is sent on once more and told to go about it in another way. So is a check that could not count, a copy that could not be made and a file that could not be put in place: each has a second way, and no third.
- When that fails too, the part goes to the main model, by name, with the word to do it itself. A worker that hangs is not started a second time beside itself; its part goes to the main model at once.
- Under the answer you then see **"Not done by the workers"** with each part. A part whose lines the main model has since read itself is no longer listed. For the others the program cannot see whether the main model did them, so check what the answer says about them.
- **"Assumed"** under an answer is one line on how unclear words were taken. Say it more clearly, and it goes away.
- Your files are never replaced by any of this. What could not be put in stays on a branch, and the line names it.

There is no table without a graphics card, when the chat's own model does the work, when the worker runs partly on the processor (a large mixture-of-experts model), or when it takes less than 64,000 tokens. Workers then use the model's usual window and take turns, and `local-coworker swarm` says which reason applies. On a card that is not from NVIDIA, or with an engine that Local Coworker did not build, the numbers are estimated from the model file, on the careful side, and the fallbacks do the rest.

## Checking the catalogue

```bash
local-coworker models verify
```

Compares every catalogue file with Hugging Face by repository, path and byte size, and exits with 1 if any differ. CI and maintainers use it; you do not need to.

## Related

- [Context window](context-window.md): how much each model keeps in view.
- [Engines and speed](../concepts/engines.md): why a model bigger than the GPU can still be fast.
- [Cloud models and keys](cloud-models.md).
