"""Setup steps: Hermes itself, and the keys for cloud models."""

from __future__ import annotations

from ...handlers.errors import CoworkerError
from ...llm import providers
from ...utils.system import download, say, sha256_file, step, which
from .. import hermes_update
from ..context import Context
from .common import apply_patches
from .engine import _has_library


def set_up_hermes(ctx: Context) -> None:
    step("Hermes Agent")
    pin = ctx.pins["hermes-agent"]
    if ctx.checkout.joinpath(".git").exists() and ctx.hermes_bin.exists() and not ctx.runner.dry_run:
        if hermes_update.patched(ctx):
            hermes_update.put_in_place(ctx)
        else:      # another version, or other patches: moved with a backup, and back again if it does not work
            hermes_update.updated(ctx, lambda: hermes_update.put_in_place(ctx))
        return
    else:
        for tool in ("git", "curl"):
            if not which(tool):
                raise CoworkerError(f"{tool} is needed to install Hermes. Install it and run again.")
        if not _has_library("libatomic.so.1"):
            # Hermes would install this itself with sudo. Local Coworker does not act as root, so it stops and says so.
            raise CoworkerError("the Node.js runtime Hermes ships needs the system library libatomic.so.1, which is "
                           "missing here.\n  Ubuntu or Debian: sudo apt install libatomic1\n"
                           "  Fedora: sudo dnf install libatomic\nThen run this again.")
        cache = ctx.root / "cache" / "local-coworker"
        installer = cache / f"hermes-install-{pin['commit'][:12]}.sh"
        if not ctx.runner.dry_run:
            cache.mkdir(parents=True, exist_ok=True)
            download(pin["installer_url"], installer)
            digest = sha256_file(installer)
            if digest != pin["installer_sha256"]:
                installer.unlink()
                raise CoworkerError("the Hermes installer does not match the pinned checksum "
                               f"(got {digest[:16]}..., expected {pin['installer_sha256'][:16]}...). Nothing was run.")
        service = "--install-gateway-service" if ctx.options.get("service") else "--no-gateway-service"
        ctx.runner.run(["bash", installer, "--commit", pin["commit"], "--dir", ctx.checkout,
                        "--hermes-home", ctx.root, "--non-interactive", "--skip-computer-use", service],
                       env=ctx.env())
    apply_patches(ctx, ctx.checkout, ctx.project / "patches" / "hermes-agent", pin["patches"])
    hermes_update.lock(ctx)
    if not ctx.runner.dry_run:
        hermes_update.record(ctx)


def set_up_keys(ctx: Context) -> None:
    step("Cloud model keys")
    keys = ctx.options.get("keys") or {}
    if not keys:
        say("  none given: the install is local only. Add one later with `local-coworker add key`.")
        return
    updates = {}
    for pid, key in keys.items():
        item = providers.provider(pid)
        problem = providers.check_key(item, key)
        if problem:
            raise CoworkerError(f"the {item['name']} key {problem}. Nothing was saved.")
        updates[item["env"]] = key
    names = providers.set_env(ctx.root / ".env", updates, dry_run=ctx.runner.dry_run)
    say(f"  {'would save' if ctx.runner.dry_run else 'saved'} to {ctx.root / '.env'} (mode 600): " + ", ".join(names))
    ctx.mark("keys", providers=sorted(keys))
