# Speed checks

Run one at a time with nothing else using the GPU. Each prints one line per run.

```bash
cd "$HERMES_HOME/checks/speed"   # the install folder, default ~/coworker

# Browser task through Hermes (Playwright): label, then any hermes options.
./browser-task.sh qwen27
./browser-task.sh qwen4-low -m Qwen4-35B-A3B-UD-IQ4_XS --reasoning low
python3 steps.py 2          # per-call timing of the last two sessions, from state.db

# Desktop task with no Hermes in the loop, on a throwaway X display.
Xvfb :98 -screen 0 1280x800x24 -nolisten tcp &
python3 deskbench.py --model Qwen4-35B-A3B-UD-IQ4_XS --effort low --out results/q4.json
python3 deskbench.py --model Qwen3.8-27B-UD-Q4_K_M --effort low --mode separate --out results/q27-separate.json
kill %1

# The DeskDive binary and its bar window, with no model at all.
Xvfb :97 -screen 0 1280x800x24 -nolisten tcp &
python3 deskdive-live.py ../../tools/deskdive/deskdive :97 --hud auto
kill %1
```

Each run prints one line. Run a configuration several times before comparing: single runs differ by a few seconds.
