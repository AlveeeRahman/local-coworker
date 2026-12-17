"""DeskDive glue for Hermes.

DeskDive pauses desktop control the moment the user touches the keyboard or
mouse. That is its safety feature, and it stays. Two things make it awkward
from a chat:

1. After the first action DeskDive stays in ``running``. Typing the next chat
   message then counts as taking control, so the next request finds the session
   paused. A new request from the user is the signal that they want the agent to
   act again, so a paused session is resumed at the start of each turn. A session
   the user stopped on purpose (Stop button, double Escape) is left stopped.
2. The raw error, "Action rejected: session is currently paused.", gives a model
   nothing to act on. It is replaced with what happened and what to do.
3. A command typed in the DeskDive bar is stored by DeskDive and delivered into
   the latest local Hermes session, so the bar steers the same chat.
4. DeskDive cannot tell when a chat turn ends, so it is told: at the end of a
   turn that used the desktop, ``session_finish`` returns the session to ready.
   The bar then stops reading Working, and typing the next message is not a pause.

Desktop tools return screenshots. A local model without a vision projector
cannot read them, so those tools are refused for such a model with the names of
the models that can.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time

from hermes_cli.local_runtime.bootstrap import staged_model_ids
from hermes_cli.local_runtime.capabilities import managed_model_supports_vision
from hermes_cli.plugin_session import session_key
from tools.registry import registry

logger = logging.getLogger(__name__)

PREFIX = "mcp__deskdive__"
SIGHT_TOOLS = frozenset(PREFIX + name for name in ("desktop_observe", "desktop_act", "overlay_annotate"))
TAKE_COMMAND = PREFIX + "session_take_command"
FINISH = PREFIX + "session_finish"
LOCAL_SURFACES = frozenset({"cli", "tui", "local", "desktop"})
# Matches the state in plain JSON and in JSON nested as an escaped string.
_STATE = re.compile(r'\bstate\W{1,8}(ready|listening|running|reviewing|editing|paused|terminated)\b')

# The model each session is running, recorded at turn start. Tool hooks do not
# receive the model, and gating needs it.
_session_models: dict[str, str] = {}
# Latest local chat that can receive a command typed in the DeskDive bar.
_steer_session = ""
_steer_lock = threading.Lock()
# Sessions whose running turn has used the desktop, or was started from the bar.
_desk_turns: set[str] = set()
_watcher_started = False
_plugin_ctx = None

PAUSED = (
    "Desktop control is paused: the user moved the mouse or pressed a key, which hands control "
    "back to them. Do not call session_resume and do not retry. Tell the user in one sentence "
    "that you paused because they took control, say what you had done so far, and that they can "
    "reply 'continue' to carry on.")
STOPPED = (
    "Desktop control is stopped: the user pressed Stop or double Escape. Do not call "
    "session_resume unless the user's latest message asks you to act on the desktop again.")


def _remember_session(platform: str = "") -> None:
    """Keep the local session that a bar command should steer."""
    global _steer_session
    surface = str(platform or "").lower()
    if surface and surface not in LOCAL_SURFACES:
        return
    key = session_key()
    if not key:
        return
    with _steer_lock:
        _steer_session = key


def _json_objects(raw: object) -> list[dict]:
    """JSON objects inside a tool result, including JSON nested as a string."""
    found: list[dict] = []

    def walk(value: object) -> None:
        if isinstance(value, dict):
            found.append(value)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            text = value.strip()
            if text[:1] in "{[":
                try:
                    walk(json.loads(text))
                except json.JSONDecodeError:
                    return

    walk(raw)
    if isinstance(raw, str):
        walk(raw)
    return found


def _take_bar_command() -> str:
    if registry.get_entry(TAKE_COMMAND) is None:
        return ""
    for obj in _json_objects(registry.dispatch(TAKE_COMMAND, {})):
        command = obj.get("command")
        if isinstance(command, str) and command.strip():
            return command.strip()
    return ""


def _watch_bar() -> None:
    """Forward a DeskDive bar command into the latest local Hermes session."""
    while True:
        time.sleep(0.4)
        try:
            if registry.get_entry(TAKE_COMMAND) is None or _plugin_ctx is None:
                continue
            with _steer_lock:
                target = _steer_session
            if not target:
                continue
            state = _session_state()
            pending = None
            for obj in _json_objects(registry.dispatch(PREFIX + "session_status", {})):
                if isinstance(obj.get("hud_command"), str):
                    pending = obj["hud_command"]
                    break
            if not pending:
                continue
            text = _take_bar_command()
            if not text:
                continue
            if state in {"paused", "editing", "terminated"}:
                registry.dispatch(PREFIX + "session_resume", {})
            delivered = _plugin_ctx.inject_message(
                "The user typed this in the DeskDive bar to steer the current task. "
                "Follow this instruction. Desktop control is ready again.\n\n" + text,
                session_key=target,
            )
            if delivered:
                with _steer_lock:
                    _desk_turns.add(target)
            else:
                # Nothing will answer, so do not leave the bar reading Working.
                logger.warning("DeskDive bar command was not delivered to session %s", target)
                _finish()
        except Exception:
            logger.warning("DeskDive bar watch skipped", exc_info=True)


def _finish() -> None:
    """Tell DeskDive the turn is over. Older DeskDive builds have no such tool."""
    if registry.get_entry(FINISH) is None:
        return
    try:
        registry.dispatch(FINISH, {})
        logger.info("DeskDive told the turn is over")
    except Exception:
        logger.warning("DeskDive session_finish skipped", exc_info=True)


def _on_turn_end(session_id="", **kwargs):
    """End of a turn, finished or interrupted."""
    # Tool hooks name a session by id and the bar names it by route key, so match both.
    keys = {session_id, kwargs.get("session_key", "")}
    try:
        keys.add(session_key())
    except Exception:
        pass
    with _steer_lock:
        used = {key for key in keys if key and key in _desk_turns}
        _desk_turns.difference_update(used)
    if used:
        _finish()
    return None


def _session_state() -> str | None:
    """DeskDive's session state, or None when the server is not connected."""
    if registry.get_entry(PREFIX + "session_status") is None:
        return None
    found = _STATE.search(str(registry.dispatch(PREFIX + "session_status", {})))
    return found.group(1) if found else None


def _vision_models() -> list[str]:
    return [model for model in staged_model_ids() if managed_model_supports_vision(model)]


def _on_session_open(platform="", **_):
    _remember_session(platform)
    return None


def _on_turn_start(session_id="", model="", platform="", **_):
    if session_id and model:
        _session_models[session_id] = model
    _remember_session(platform)
    if str(platform).lower() not in LOCAL_SURFACES:
        return None
    try:
        state = _session_state()
        if state == "paused":
            registry.dispatch(PREFIX + "session_resume", {})
            return {"context": "Desktop control had been paused by keyboard or mouse input before "
                               "this message. It is ready again."}
        if state == "terminated":
            return {"context": "Desktop control was stopped by the user. Call the DeskDive "
                               "session_resume tool only if this message asks for desktop work."}
    except Exception:
        logger.warning("DeskDive state check skipped", exc_info=True)
    return None


def _requested_tools(tool_name: str, args: dict) -> list[str]:
    """The tool being run, looking inside the deferred-tool wrapper too."""
    if tool_name != "tool_call":
        return [tool_name]
    calls = args.get("calls") if isinstance(args, dict) else None
    return [str(call.get("name", "")) for call in calls or [] if isinstance(call, dict)]


def _before_tool(tool_name="", args=None, session_id="", **_):
    requested = _requested_tools(tool_name, args or {})
    if session_id and any(name.startswith(PREFIX) for name in requested):
        with _steer_lock:
            _desk_turns.add(session_id)
    if TAKE_COMMAND in requested:
        return {"action": "block",
                "message": "The DeskDive bar is read by Hermes. Do not call session_take_command."}
    if not SIGHT_TOOLS.intersection(requested):
        return None
    model = _session_models.get(session_id, "")
    try:
        blind = model in staged_model_ids() and managed_model_supports_vision(model) is not True
    except Exception:
        logger.warning("vision check skipped for %s", model, exc_info=True)
        return None
    if not blind:
        return None
    choices = ", ".join(_vision_models()) or "none installed"
    return {"action": "block",
            "message": f"{model} cannot read images, so it cannot see the screen. Desktop control "
                       f"needs a model with vision. Ask the user to switch with /model to one of: {choices}."}


def _explain_pause(tool_name="", args=None, result="", **_):
    if not isinstance(result, str):
        return None
    if not any(name.startswith(PREFIX) for name in _requested_tools(str(tool_name), args or {})):
        return None
    if "session is currently paused" in result:
        return PAUSED
    if "session is currently terminated" in result:
        return STOPPED
    return None


def register(ctx):
    global _plugin_ctx, _watcher_started
    _plugin_ctx = ctx
    ctx.register_hook("on_session_open", _on_session_open)
    ctx.register_hook("pre_llm_call", _on_turn_start)
    ctx.register_hook("pre_tool_call", _before_tool)
    ctx.register_hook("transform_tool_result", _explain_pause)
    # post_llm_call fires once when a turn completes; agent_loop_stopped when it is interrupted.
    ctx.register_hook("post_llm_call", _on_turn_end)
    ctx.register_hook("agent_loop_stopped", _on_turn_end)
    if not _watcher_started:
        _watcher_started = True
        threading.Thread(target=_watch_bar, name="deskdive-bar", daemon=True).start()
