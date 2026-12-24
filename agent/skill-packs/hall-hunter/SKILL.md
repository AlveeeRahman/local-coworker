---
name: hall-hunter
description: "Hunts hallucinated and stale claims in a skill, repo, README, paper or AI-written answer: documented behaviour the code does not have, stale versions and model names, citations that do not say what they are cited for, numbers with no source, and instructions that cannot be followed. Runs the deterministic auditors first, then reports every finding with evidence and marks anything it cannot settle as UNVERIFIED. Use whenever the user asks to fact-check, verify, audit or hallucination-check a skill, documentation, a manuscript or a model's output, or says hall_hunter, hall hunter or hallucination hunter, even if they only ask whether something is accurate."
license: MIT
---

# Hall Hunter

Find claims that are **confidently written and not true**, and prove it.

The report is only worth something if a reader can check every line of it without
trusting you. A hunter that guesses is the thing it was built to catch, so: **no finding
without evidence, and no confidence without a check.**

The four deterministic tools it needs are in `scripts/`.

## The one rule

> Every finding names the claim, where it is written, and the specific fact that
> contradicts it: a file that does not exist, a flag argparse does not define, an
> import that reaches the network, a number that does not match a count, a source that
> does not say what it is cited for.
>
> If you cannot produce that fact, the finding is **UNVERIFIED**, not a finding. Say so
> plainly and move on. Reporting a suspicion as a defect is itself a hallucination.

## Pick the route

- **Target is a skill or a code repo** (has `SKILL.md`, scripts, a README describing
  commands): run Stage 1, then Stage 2, then report.
- **Target is prose only** (a paper section, a report, an AI-written answer, a docx or
  markdown file with no code behind it): Stage 1 does not apply. Say so in one line, then
  work Stage 2 categories 2, 3, 4 and 5, and report.

## Stage 1: run the tools (no judgement yet)

Deterministic checks come first. They are cheap and certain, and they tell you where to
spend judgement. Do not start by reading prose and forming impressions, because that is
how plausibility gets mistaken for truth.

The scripts sit next to this file. Set `HH` to the directory that contains this
`SKILL.md` (usually `$HERMES_HOME/skills/upstream/hall-hunter`), then run from any directory:

```bash
python3 "$HH/scripts/claim_auditor.py"  <target>     # prose vs. behaviour
python3 "$HH/scripts/spec_validator.py" <target>     # loads, uploads, triggers (skills only)
python3 "$HH/scripts/script_tester.py"  <target>     # scripts parse, import and have a CLI
python3 "$HH/scripts/skill_mapper.py"   <target>     # what is reachable from SKILL.md
```

None of them starts the target's code. `script_tester.py --run` does: it executes every script
with no arguments, with `--help` and with sample files. Such a script can upload, download or
overwrite. Read all of them first, and use `--run` only when none does that, or in a sandbox.

All four use only the Python standard library and accept `--json`. Record what each
returns. `claim_auditor.py` exit 2 means it already found contradictions. Those are
proven, so carry them forward verbatim rather than re-deriving them. Its UNVERIFIED
findings are your **worklist**: they mark exactly the claims a machine could not settle.

Do not repeat work the tools did. If `claim_auditor.py` checked 91 commands, do not
re-check 91 commands.

## Stage 2: hunt what tooling cannot decide

Work these in order of blast radius.

**1. Invented API surface.** Does the documentation describe behaviour the code does not
have? Not just flags, semantics. "Exits non-zero on failure": run it and look. "Returns
JSON with an `errors` key": run it and read the keys. Claims about what a tool does are
checked by running the tool.

**2. Stale context.** Facts that were true and are not any more: version numbers, model
names, API shapes, "as of" statements, counts of things that grow, links to moved pages,
guidance that pre-dates a spec change. For anything about an external product or API,
fetch the current source. Do not answer from memory, and do not assume a documented
limit still holds.

**3. Misattributed sources.** A citation that exists but does not support the claim is
worse than a missing one, because it survives a spot check. For each load-bearing
citation, check that the source exists and that it says the thing. Check the strongest
and the most surprising claims, not every footnote.

**4. Confident numbers with no origin.** Benchmarks, percentages, costs, "3x faster", "70% recall". Trace each to a source, a reproducible measurement or a data file. A number nobody can source is a finding even when it is plausible, and especially then. For derived numbers — percentages, ratios, bandwidths, throughputs computed from other numbers in the same document — recompute them yourself and check the result against the limits the document itself cites (interface widths, spec ceilings): a document can pass the origin check and still get scale or units wrong (a 10x decimal slip in a utilization percentage, a rate divided by a bus width). Also check each number comes from the row/column of the entity it is attributed to: results tables invite conflating adjacent entries (one model's latency quoted with another model's resource counts), and the conflation survives a spot-check of either number in isolation.

**5. Instructions that cannot be followed.** Walk the documented happy path as literally
as an agent would, from the directory the docs say to start in. Commands that only work
from another directory, steps that assume an unmentioned prerequisite, and workflows
whose step 3 needs an artifact no earlier step produces are all real failures.

**6. Inherited context that no longer applies.** In composed or forked work: guidance
about a parent project's layout, routing to skills that are not installed, CI snippets
from the upstream repo, licence and attribution that did not travel with the text.

## Stage 3: report

Rank by consequence, not by how clever the catch was. A false "this runs offline" beats a
wrong file count, because one makes a user leak data and the other raises an eyebrow.

Use this block for each finding:

```
SEVERITY  <one-line claim as written>
  where:     path:line (or section / paragraph for prose)
  evidence:  the specific contradicting fact
  check:     the exact command or URL a reader can run to confirm it
  fix:       the smallest correct change
```

Severity is about consequence:
- **critical**: acting on the claim causes data loss, data exfiltration, or a security
  decision made on false information.
- **major**: the documented path does not work, or a load-bearing factual claim is wrong.
- **minor**: drift with no functional impact, such as a stale count or a moved link.
- **unverified**: you could not settle it. Say what you tried and what would settle it.

End with what you did **not** check, and why. A report that implies coverage it did not
achieve is the same failure in a different costume.

## How to stay honest

**Prefer running to reading.** If a claim is about behaviour, execute it. Reading code and
concluding what it must do is exactly the reasoning that produces hallucinations.

**Quote, do not paraphrase.** Findings carry the claim as written. Paraphrasing lets you
drift toward the version of the sentence that supports your finding.

**Check your own negatives.** Before reporting "X does not exist", search for X by
basename across the whole tree. Most "missing file" findings are stale-path findings.

**Do not fix while hunting.** Finding and fixing use different judgement, and the urge to
justify a fix bends the finding. Report first, and fix only when asked.

**Absence of findings is a result.** If the material is accurate, say so and show what you
checked. Do not manufacture minor findings to look thorough.

## Stopping

Stop when every UNVERIFIED item from Stage 1 has been settled or returned as
still-unverified, and each Stage 2 category has been worked or recorded as not applicable
with a reason. Do not stop early because nothing has turned up, and do not keep going
once the categories are covered: an unbounded hunt drifts into rewriting the document,
which is not the job.
