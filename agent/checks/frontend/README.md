# A task for the engineering loop

`counter.mjs` is broken on purpose: the Increment button subtracts. It is a small, safe way to watch the agent fix something and prove it.

```bash
scratch=$(mktemp -d)
cp "$HERMES_HOME"/checks/frontend/* "$scratch/"      # HERMES_HOME is the install folder, default ~/coworker
cd "$scratch" && git init -q && git add .
hermes-loop TASK.md npm test
```

`hermes-loop` runs `npm test` first (it fails), lets the agent work, and runs it again. It stops when the test passes or after three passes. The test file is the acceptance check; the agent is told not to change it.
