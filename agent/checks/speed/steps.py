#!/usr/bin/env python3
"""Where the time went in the agent's most recent sessions.

    steps.py [N]        the last N sessions (default 1)

Reads the agent's session database read-only. For each model call it prints how
long the model took, how much it reasoned, and which tools it called; then the
split between model time and tool time for the session.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
import sys
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME") or Path(__file__).resolve().parents[2])


def tool_names(raw: str | None) -> str:
    """The tools named in one assistant message, looking inside the tool_call bridge."""
    if not raw:
        return ""
    names = []
    try:
        for call in json.loads(raw):
            function = call.get("function") or {}
            name = function.get("name", "?")
            if name == "tool_call":
                inner = json.loads(function.get("arguments") or "{}").get("calls") or [{}]
                name = "tool_call:" + str(inner[0].get("name", ""))
            names.append(name)
    except (ValueError, TypeError, AttributeError):
        return "?"
    return ",".join(names)


def main() -> int:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    database = sqlite3.connect(f"file:{HOME / 'state.db'}?mode=ro", uri=True)
    database.row_factory = sqlite3.Row
    sessions = database.execute("select * from sessions order by started_at desc limit ?", (count,)).fetchall()
    for session in reversed(sessions):
        started = datetime.datetime.fromtimestamp(session["started_at"]).astimezone().strftime("%H:%M:%S")
        print(f"=== {session['id'][:12]} {session['model']} {started} "
              f"in {session['input_tokens']} out {session['output_tokens']} cached {session['cache_read_tokens']}")
        rows = database.execute(
            "select role, tool_name, tool_calls, timestamp, length(content) as size, "
            "length(coalesce(reasoning, '') || coalesce(reasoning_content, '')) as reasoning "
            "from messages where session_id = ? order by id", (session["id"],)).fetchall()
        previous = None
        model_seconds = tool_seconds = 0.0
        calls = reasoning = 0
        for row in rows:
            elapsed = row["timestamp"] - previous if previous else 0.0
            previous = row["timestamp"]
            if row["role"] == "assistant":
                model_seconds += elapsed
                calls += 1
                reasoning += row["reasoning"]
            elif row["role"] == "tool":
                tool_seconds += elapsed
            print(f"  {row['role'][:9]:9} +{elapsed:6.1f}s  text {row['size'] or 0:6}  reasoning {row['reasoning']:5}  "
                  f"{row['tool_name'] or ''} {tool_names(row['tool_calls'])}")
        per_call = model_seconds / calls if calls else 0.0
        print(f"  TOTAL model {model_seconds:.0f}s in {calls} calls ({per_call:.1f}s each), tools {tool_seconds:.1f}s, "
              f"reasoning {reasoning} characters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
