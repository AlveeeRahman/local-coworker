# How Hermes is updated

Hermes Agent releases often, and Local Coworker changes parts of it. So Hermes never updates itself in an install: a new version arrives with a Local Coworker release that was tested with it. This page describes both halves of that path, what a user sees and what a maintainer does.

## In an install

### Hermes stays where it is

| Way it could update | What happens |
|---|---|
| `/update` in the chat | [Turned off](../reference/chat-commands.md#commands-that-are-turned-off) |
| `hermes update` in a terminal | Refuses, and names `local-coworker update` |
| The web dashboard, or a messaging app | The same answer |
| The agent, asked to update Hermes | A plugin blocks `hermes update`, Hermes's installer, `pip install hermes-agent`, and commands that move, replace or delete the checkout. `local-coworker update`, `refresh` and `rollback` are blocked in a chat too: you start them in a terminal |
| The background check for a new version | Off (`updates.check: false`) |
| The daily background update of plugins | Off (`plugins.auto_update_check_hours: 0`, `plugins.auto_apply: false`), and Hermes's own default plugins are not fetched |

Hermes reads how it was installed from a file named `.install_method` in its folder. Local Coworker writes `local-coworker` there, and one of its patches teaches Hermes what that means. `local-coworker doctor` checks the lock.

### What `local-coworker update` does

1. **Replaces Local Coworker** with the newest release, after checking its checksum.
2. **Backs up** Hermes's changed files, the settings, skills, plugins and the chat database to `backups/update-DATE-TIME/` in the install folder. The last three are kept.
3. **Moves Hermes** to the version this release pins, applies the patches, and builds its Python environment beside the old one.
4. **Brings the rest in line**: launchers, skills, add-ons, the browser and desktop parts. A skill pack or plugin moves to the version this release pins.
5. **Checks** that Hermes starts, that every plugin loads, and that every setting, skill, plugin, chat and model that was there before is still found.
6. **Goes back** to the backup by itself if any step or check fails, and says what failed. Nothing is left half done. That is also what happens when you press Ctrl-C or close the terminal window: it goes back first, then stops. Only a power cut or `kill -9` can leave it half way, and `local-coworker rollback` repairs that.

DeskDive is built again afterwards when its version or one of its patches changed. The program in use is replaced only by a finished build. Changes somebody made in its source folder are set aside there with `git stash`.

Your settings, models, skills, chats and notes are kept. Models and notes are never written by an update. A skill of Local Coworker that you changed stays, with the new version beside it as `SKILL.md.new`.

What you chose stays chosen:

| You did | An update |
|---|---|
| Turned a plugin, a tool server or the memory off | Leaves it off |
| Made a cloud model, or another local model, the main one | Leaves it |
| Set how hard a model thinks, or turned its tools on or off | Leaves it |
| Changed a file in a skill pack or plugin, or installed your own version of it | Keeps your copy, and says how to get the release's version |
| Have a pack or plugin from Local Coworker 1.0.x | Keeps it when a newer version comes, unless its files are exactly the ones 1.0.x installed: that version made no notes, so nothing can tell your changes from its own |

A fault that was there before the update, such as a plugin of yours that does not load, does not stop it.

### Going back yourself

```bash
local-coworker rollback --list    # the backups
local-coworker rollback           # undo the last update
local-coworker gateway restart --detach
```

A rollback makes a backup first, so it can be undone too. Chats you had since the update are kept while both versions store them in the same way. If the newer version changed how chats are stored, the older one cannot read them: the database from the backup is used, and the newer one stays beside it as `state.db.newer-hermes`, with its `-wal` and `-shm` files, which hold the newest messages.

This is a command in the terminal. `/rollback` in the chat is Hermes's own and undoes file changes the agent made.

## For maintainers: taking in a new Hermes version

`scripts/check-hermes.py` does the work. It uses the history of a Hermes checkout you already have and never changes that checkout.

```bash
scripts/check-hermes.py --checkout ~/coworker/hermes-agent
```

lists the releases after the pinned one, with the commits that look like security fixes first. Read the release notes too: not every fix says so in its title.

```bash
scripts/check-hermes.py --checkout ~/coworker/hermes-agent --try v1.0.8 --python PYTHON
```

makes a temporary copy at that version, applies the patches, and runs the tests that belong to them, once with the patches and once without, so that a failure Hermes already had is not counted. `PYTHON` is a Python with Hermes's packages and pytest.

A patch that no longer applies is reported with the files in conflict. Merge those by hand, write the patch again, and repeat. When it passes:

1. Add `--write` to put the new commit, version and installer checksum into `config/versions.json`.
2. Update a **copy** of a real install with `local-coworker refresh --root COPY`, never the install you work with. Look at what `local-coworker doctor --root COPY` says, go back with `rollback`, and compare.
3. Break something on purpose, for example a name that a patch exports, and update the copy again. The update has to refuse and leave the copy as it was.
4. Run the model test and a chat that uses tools, a skill and workers.
5. Name the security fixes in the changelog, and release.

A security fix that matters to a local install is reason enough for a release of its own. When the whole new version is not ready, the fix alone can go into the patches until it is.

The same steps were used to check this path: an install of Hermes 1.0.4 with 105 chats was moved to 1.0.8 and back, and once more with a patch broken on purpose. After the failed update, the checksums of all 2,213 files compared were the same as before it.
