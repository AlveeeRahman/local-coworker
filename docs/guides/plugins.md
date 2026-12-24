# Extra plugins

A plugin is code that runs inside the agent on every turn, unlike a skill, which is read only when called. So none of these is on unless you pick it, at the installer's *Extra plugins* question or later.

```bash
local-coworker add plugins                          # choose from a list
local-coworker add plugins hermes-security          # or name them
local-coworker remove plugins hermes-security       # turn one off, undo its settings, delete its files
local-coworker remove plugins                       # all of them
local-coworker gateway restart --detach        # after either
```

Each is fetched from its own repository at a pinned commit through Hermes's own plugin installer.

To turn one off and keep its files, use `local-coworker plugins disable NAME`, and `plugins enable NAME` to turn it on again. An update leaves it as you set it, and `local-coworker doctor` mentions it without calling it a fault.

A plugin that an earlier version offered, such as `hermes-lcm`, keeps working. `local-coworker remove plugins hermes-lcm` takes it out with its settings. `agent-importers` came with the add-ons of 1.0: remove it with `local-coworker plugins remove agent-importers`.

## The plugins

| Plugin | What it does | Know before you turn it on |
|---|---|---|
| `bubblewrap` | Runs every command the agent issues inside a sandbox: the system read-only, the working folder writable, your keys and the agent's own folder hidden | Needs `bwrap` 0.9 and permission to create user namespaces, which Ubuntu 24.04 restricts by default. No system-call filter; network is all or nothing |
| `hermes-security` | Reviews a repository for security bugs with several reviewers, keeps the evidence and exports a report | Up to ten reviewers at once is slow on one local model |

Versions, sources and licences: [Skill packs and plugins](../reference/packs.md#extra-plugins).

## bubblewrap: the sandbox

The sandbox is the only one of these that changes what the agent can reach. Before turning it on, the installer tries to start a sandbox, and refuses to turn the plugin on if that fails, because a sandbox that cannot start would leave the agent unable to run anything.

On Ubuntu 24.04, unprivileged user namespaces are restricted by AppArmor by default, so the trial may fail there. When it refuses, the installer says whether this restriction (`kernel.apparmor_restrict_unprivileged_userns`) is the reason. The programs it needs are listed under `sandbox` in [What the machine needs](../dependencies.md#the-bubblewrap-sandbox-plugin-sandbox).

!!! warning "A sandbox, not a security boundary you can rely on alone"
    bubblewrap here has no system-call filter, and network access is all or nothing. For real containment, run the agent in a virtual machine. See the [security model](../concepts/security.md).

## hermes-security: the reviewer

Its dependency check would send package names to `api.osv.dev`. The installer turns that check off (`HERMES_SECURITY_DEPENDENCY_CHECK=off`), so they are not sent.

## Only one of each kind

There is one memory provider (Project Brain) and one context engine (Hermes's own). Each plugin is also given one role in the agent's skill list, so it does not compete with a skill that does similar work: see [One role for each skill](skills.md#one-role-for-each-skill).
