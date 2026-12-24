## What changes

One sentence on what this pull request does and why.

## How it was checked

- [ ] `python3 -m unittest discover -s tests` passes
- [ ] `./install.sh --yes --dry-run --root /tmp/coworker-test` finishes and changes nothing
- [ ] A new step or option is safe to run twice, and does nothing but print under `--dry-run`
- [ ] Anything a user notices is in the README in the same pull request

## Checklist

- [ ] One change per pull request
- [ ] No home paths, machine names, keys or tokens in the diff
- [ ] Anything new that is downloaded is pinned (commit, version with hash, or checksum) in `config/versions.json` or `requirements/`
- [ ] Numbers in the README or a profile come from a measurement; what was not tested is said
