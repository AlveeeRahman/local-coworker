# Concepts

How local-coworker works, and why it is built the way it is. Read these to understand a choice the installer made, or before you trust it with something that matters.

<div class="grid cards" markdown>

-   **[How it fits together](architecture.md)**

    The parts, how a request moves through them, and what this project adds to Hermes Agent.

-   **[Engines and speed](engines.md)**

    Tandem and llama.cpp, why a model bigger than the GPU can be fast, and where the time goes.

-   **[What the model is told](prompt.md)**

    The instructions a model reads before your first message, why they are short, and what the program enforces instead.

-   **[How browser and desktop work together](../desktop-and-browser.md)**

    Playwright for pages, DeskDive for the desktop, and the four DeskDive patches.

-   **[DeskDive integration](deskdive.md)**

    What was broken when DeskDive is driven by a chat agent, the four patches that fix it, and the plugin and skill that make it part of Hermes.

-   **[Security model](security.md)**

    What is protected, what is not, and what is left to you.

-   **[Network and privacy](../network-and-privacy.md)**

    Every host the installer contacts, and what leaves your machine.

-   **[Reproducibility](../reproducibility.md)**

    How the project is held to running anywhere from what it declares.

</div>
