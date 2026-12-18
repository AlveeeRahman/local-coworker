---
title: local-coworker documentation
description: Install, use and maintain local-coworker, the easy, plug-and-play local Hermes Agent for Linux.
hide:
  - navigation
  - toc
---

<div class="coworker-hero" markdown>
<div markdown>

# local-coworker documentation

An easy, plug-and-play local Hermes Agent. One command installs [Hermes Agent](https://github.com/NousResearch/hermes-agent) on your own Linux PC, with local models on your NVIDIA GPU, project memory, a web browser, desktop control and voice.

[Install it](get-started/install.md){ .md-button }
[What it is](get-started/overview.md){ .md-button .md-button--secondary }

</div>

![Ember, the local-coworker mascot](assets/logo/ember-icon.svg)

</div>

```bash
curl -fsSL https://github.com/AlveeeRahman/local-coworker/releases/latest/download/get.sh | bash
```

These pages describe release **1.0.2** for **Linux on x86_64**. macOS and Windows are not supported yet.

## Start here

<div class="grid cards" markdown>

-   :material-rocket-launch-outline: **Get started**

    ---

    What gets installed, what your machine needs, and the install from the first command to the first chat.

    [Get started](get-started/index.md)

-   :material-book-open-variant: **Guides**

    ---

    Choosing models, cloud keys, the context window, browser and desktop control, voice, memory, skills and plugins.

    [Read the guides](guides/index.md)

-   :material-sitemap-outline: **Concepts**

    ---

    How the parts fit together, how the engines run large models, the security model, and what touches the network.

    [Understand it](concepts/index.md)

-   :material-console: **Reference**

    ---

    Every `kit` command and option, chat commands, the answers file, environment variables, files and folders.

    [Look it up](reference/index.md)

-   :material-lifebuoy: **Help**

    ---

    Troubleshooting by the message you see, common questions, and how to report a problem safely.

    [Get help](help/index.md)

-   :material-history: **Release notes**

    ---

    What changed in each release.

    [Release notes](release-notes.md)

</div>

## Common tasks

| I want to | Go to |
|---|---|
| Install it on my machine | [Install](get-started/install.md) |
| See every question the installer asks before I run it | [The installer, question by question](get-started/installer-walkthrough.md) |
| Add or switch a model | [Models](guides/models.md) |
| Let the agent use the web or my desktop | [Browser and desktop control](guides/browser-and-desktop.md) |
| Talk to it, or have it talk back | [Voice](guides/voice.md) |
| Make it remember decisions per project | [Project memory](guides/project-memory.md) |
| Fix something that is not working | [Troubleshooting](troubleshooting.md) |
| Update to a new release, or remove it | [Updating and removing](lifecycle.md) |
| Know what leaves my machine | [Network and privacy](network-and-privacy.md) |

!!! info "An independent project"
    local-coworker is not made or endorsed by Nous Research. It installs their open-source agent and adds to it. Everything it installs comes from its own authors' repositories, at pinned versions, under their own licences: see [Acknowledgements](about/acknowledgements.md).
