# Questions and answers

## About the project

### What is local-coworker?

An installer that puts Hermes Agent on your own Linux PC with local models on your NVIDIA GPU, project memory, a web browser, desktop control and voice, and one command, `local-coworker`, to use and maintain it. See [What it is](../get-started/overview.md).

### Is it free? Is it open source?

Yes to both. The code is under the MIT licence. Everything it installs keeps its own licence; see [Acknowledgements](../about/acknowledgements.md).

### Is it made by Nous Research?

No. It is an independent project that installs their open-source agent and adds to it.

### Does it collect anything?

No. The installer and the `local-coworker` command send no usage data, crash reports or identifiers, and have no code to do so. Hermes asks on its first run whether to share usage statistics; the installer answers no for you unless you have already answered. See [Network and privacy](../network-and-privacy.md).

## Before installing

### Does it work on macOS or Windows?

Not yet. Linux on x86_64 only. Testers are wanted: see [Contributing](../about/contributing.md).

### Do I need an NVIDIA GPU?

For local models built with the Tandem engine, yes. Without one you can use cloud models only, or Hermes's own engine, which has not been tested without an NVIDIA GPU. See [System requirements](../get-started/requirements.md).

### Does it need root?

No, and it never runs `sudo`. A few system packages must be present first; the installer names any that are missing, with the command to install them, and stops.

### Can I see what it will do first?

Yes: `--dry-run` prints every command and file and changes nothing.

### How much disk space does it need?

The models you choose, plus the agent and tools. The tested models are 6.5 to 31 GiB each, and one is 113 GiB. The installer checks free space before offering a model.

## Using it

### Why is the first answer slow?

The model is being loaded into memory. Later answers are faster. One model is held at a time, so switching models loads again.

### Which model should I use?

The one the installer recommends for your machine. On the test host that is Qwen4 35B-A3B at low reasoning, which was the fastest for browser and desktop steps. `local-coworker models catalog` shows the verdict for each tested model on yours.

### Can I use a model that is not in the catalogue?

Yes: `local-coworker add model` with a Hugging Face link. Local Coworker checks the file and the fit, not how well the model uses tools. See [Models](../guides/models.md#adding-a-model-by-link).

### Can I use Claude, GPT or Gemini as well?

Yes, with your own key. See [Cloud models and keys](../guides/cloud-models.md).

### Is the agent sandboxed?

No. It runs with your user's access. Read the [security model](../concepts/security.md) before you give it keys or folders that matter.

### How do I stop the agent when it is controlling my desktop?

Move the mouse or press a key to pause it. Press **Stop**, or **Escape** twice, to end the task.

## Keeping it up to date

### How do I update?

`local-coworker update`. Nothing checks for updates in the background. See [Updating and removing](../lifecycle.md).

### Why does `hermes update` refuse?

Local Coworker pins the Hermes version it was tested with and changes parts of it. An update from Hermes would undo that. New Hermes versions and their security fixes come with `local-coworker update`, which makes a backup and goes back by itself when something fails. See [How Hermes is updated](../about/hermes-updates.md).

### An update made something worse. Can I go back?

Yes: `local-coworker rollback`, then `local-coworker gateway restart --detach`.

### A command from Hermes's manual does not work in the chat

Some of Hermes's commands are [turned off](../reference/chat-commands.md#commands-that-are-turned-off), because they are for messaging apps or cloud accounts. One setting brings them back.

### How do I remove it?

`local-coworker uninstall` removes the program and keeps your notes, keys and settings. `--purge` deletes the whole folder. See [Updating and removing](../lifecycle.md#removing).
