"""One place that turns a failure into a message somebody can act on, and an exit code."""

from __future__ import annotations

import os
import sys
from pathlib import Path


class CoworkerError(Exception):
    """A failure the user can act on. The message says what to do."""


class Cancelled(CoworkerError):
    """The user left a question without answering it."""


def run_safely(action, log: Path) -> int:
    """Run a command. Whatever goes wrong ends in one clear message, never in a bare traceback."""
    try:
        return action() or 0
    except Cancelled:
        print("Cancelled.", flush=True)
        return 130
    except CoworkerError as error:
        print(f"\nerror: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. Run the same command again to continue: finished steps are skipped.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # The reader went away (`local-coworker list | head`). Exit quietly.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError:
            pass
        return 141
    except Exception as error:
        if os.environ.get("LOCAL_COWORKER_DEBUG"):
            raise
        print(f"\nerror: unexpected failure ({type(error).__name__}: {error}).\n"
              f"This is a bug in the installer. Please report it with the last lines of {log}.\n"
              "Run again with LOCAL_COWORKER_DEBUG=1 for the full trace.", file=sys.stderr)
        return 2
