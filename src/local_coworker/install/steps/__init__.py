"""The setup steps. Each one is safe to repeat and says what it will do.

A step reads its choices from ``ctx.options`` (filled by the questions or an answers file), changes
only what is missing, and records what it installed in ``install-state.json``. With a dry-run runner
nothing is changed.
"""

from .addons import set_up_addons
from .agent_files import set_default_chat, set_up_agent_files
from .browser_and_desktop import browser_in_use, connect_desktop, deskdive_build, rust_for, set_up_browser, set_up_desktop
from .common import apply_patches, check_root, current_commit
from .documents import set_up_reader
from .engine import engine_facts, engine_version, set_up_engine
from .hermes import set_up_hermes, set_up_keys
from .models import model_from_link, set_up_models, set_up_profiles, set_up_roles
from .plugins import remove_plugins, set_up_plugins
from .raven import raven_installed, set_up_raven
from .service import set_up_service, set_up_traces
from .skills import CREATOR, remove_skills, set_up_creator, set_up_skills, write_skill_map
from .swarm import cannot_measure, read_table, set_up_swarm, share_from, show_table, why_no_table
from .voice import set_up_listen, set_up_voice

# In the order an install runs them.
STEPS = {
    "hermes": set_up_hermes, "engine": set_up_engine, "keys": set_up_keys, "agent-files": set_up_agent_files,
    "addons": set_up_addons, "skills": set_up_skills, "skill-creator": set_up_creator, "plugins": set_up_plugins, "models": set_up_models,
    "browser": set_up_browser, "desktop": set_up_desktop, "reader": set_up_reader, "raven": set_up_raven,
    "voice": set_up_voice, "listen": set_up_listen, "traces": set_up_traces, "roles": set_up_roles,
    "swarm": set_up_swarm, "service": set_up_service,
}

__all__ = [
    "CREATOR",
    "STEPS",
    "apply_patches",
    "browser_in_use",
    "cannot_measure",
    "check_root",
    "connect_desktop",
    "current_commit",
    "deskdive_build",
    "engine_facts",
    "engine_version",
    "model_from_link",
    "raven_installed",
    "read_table",
    "remove_plugins",
    "remove_skills",
    "rust_for",
    "set_default_chat",
    "set_up_addons",
    "set_up_agent_files",
    "set_up_browser",
    "set_up_creator",
    "set_up_desktop",
    "set_up_engine",
    "set_up_hermes",
    "set_up_keys",
    "set_up_listen",
    "set_up_models",
    "set_up_plugins",
    "set_up_profiles",
    "set_up_raven",
    "set_up_reader",
    "set_up_roles",
    "set_up_service",
    "set_up_skills",
    "set_up_swarm",
    "set_up_traces",
    "set_up_voice",
    "share_from",
    "show_table",
    "why_no_table",
    "write_skill_map",
]
