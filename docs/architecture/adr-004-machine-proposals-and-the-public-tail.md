# ADR-004: Machines propose, people set the rules and settle hard cases; the tail is public as an observed product

**Status:** Accepted 2026-09-03. Amended 2026-12-29: items 1, 2 and 4 of the decision, and the
section *What publishes without a person*.
**Proposed amendment:** [ADR-007](adr-007-tested-decisions-publish-automatically.md) would let tested
kinds of decision publish without a person. Until it is accepted and a kind is switched on, this ADR
applies as written.
**Supersedes:** two rulings in the 2026-07-30 autopilot design: "no bot opens PRs" and
"tail products are excluded from the public visualization".

## Context

The map is moving from a hand-maintained collection of scored YAML files to an editorially
governed publication layer over a continuously observed product universe. The scarce
resource is editorial review time, fixed at a weekly budget. Two earlier rulings made that
budget unreachable: if every commit needs a human dispatch, the dispatch is most of the
budget; and if the observed tier is hidden, the map cannot show coverage at all.

## Decision

1. **Automation may open pull requests. Only a human merges.** This holds for every change to
   this repository. A score that the platform publishes under *What publishes without a person*
   is not a change to the repository and needs no merge. A bot PR carries a
   machine-generated review sheet (`build/check_corpus_diff.py`) and exactly one label:
   `tail-batch`, `freshness`, `promotion`, or `re-band`. Head promotions, taxonomy changes,
   rubric changes, and category publication still originate from an explicit human
   dispatch. A stage or gap-set change requires the `stage-move` label, applied by a human.
2. **Unscored products may be listed, if they are clearly marked as unscored.** Tail products
   are public this way, as observed products. An unscored product renders with what was
   observed (detected license, download band, sources) and the statement that the product has
   not been assessed. It never carries axis scores or an overall score, and it does not
   participate in stage or gap conclusions. Head products are verified assessments. A person
   approves each product added to the map, scored or not.
3. **Corpus-wide generated fixtures are regenerated only after canonical state changes on
   `main`, and never appear in proposal PRs.** `tests/goldens/corpus.json` joins
   `build/notebook_data.json` under `regenerate.yml` and `generated-files-guard`.
   It follows that **a gate whose only repair is a corpus-wide fixture edit does not block a
   proposal PR.** Such gates — identity membership fixtures and committed coverage baselines
   among them — bind on `main`, where the fixtures are regenerated, not on the proposals that
   cannot touch them. A proposal PR failing *only* those gates is complete; a reviewer records
   the failure and merges on the sheet. This is not an exception granted per batch. Two rules
   otherwise contradict each other, and a proposal caught between them stalls with its work
   finished and unmergeable.
4. **An LLM may read, suggest and investigate. On a switched axis it never picks a score.** An
   axis is switched once a person approves its move to scoring on the platform (*What publishes
   without a person*, below). On an axis that is not switched, an agent may still propose a score
   or band from cited evidence, in a pull request that a person merges, as the capability agent
   lane does. An unscored product gets no score either way.

   | An LLM may | An LLM may not |
   |---|---|
   | Read a fact from a cited source, such as a license term or a listed feature | Choose or adjust a score, band, openness class or stage on a switched axis. A fixed formula computes those from facts |
   | Suggest a candidate, or a category for one, which a person then accepts or rejects | Add a product to the map, or create a category |
   | Investigate a held score change in triage, and clear it on the terms below | Clear a change that is reserved for a person |
   | Draft a change to a rule, prompt, formula or eval | Put that change into effect |

   A fact an LLM read is stored with its source, the LLM model and the prompt version. On an
   unscored product it is also shown as not reviewed until a person has reviewed it.

## What publishes without a person

**This section applies to an axis only once a person has approved that axis's switch to scoring
on the platform.** The axes are openness, adoption and capability, and each has its own switch.
Without that approval, every score change on the axis is a pull request that a person merges.
Stricter rules also hold until the switch, whether a reference document or a ruling in force states
them. An example is R-2026-12-07-a, that no automation ever lowers an adoption band. The pull
request that records the switch updates those documents, and records the ruling that replaces the
earlier one in [the rulings log](../rulings/log.yaml).

**Only results from approved versions publish.** Every result records the version of the rule,
prompt, formula, eval and LLM model behind it. A result from any version a person has not approved
never publishes, whatever the size of the change. An axis that uses an LLM cannot switch until its
model version is pinned, or a check compares the model that answered with the approved one and
holds the new answers when they differ.

| Change | What happens |
|---|---|
| One level up, with evidence | Publishes |
| Any downgrade | Triage |
| A move of two or more levels | Triage |
| Any change in an unusual run | Triage, for the whole run |
| A change of openness class | A person approves it |
| A change that moves a category's stage or gap set | A person approves it |
| Anything triage cannot explain | A person decides |
| A change to a rule, prompt, formula, eval or LLM model | A person approves it, after a fixed test set has been rerun |

Where two rows apply, the stricter one wins: a person, then triage, then publishing. A change no
row describes, such as a product's first score or the removal of a score, goes to a person.
"With evidence" means the change cites sources that
[the evidence rules](../reference/evidence-and-freshness.md) admit. A change without them does not
publish.

**An unusual run** changes the scores of more than 5% of all scored products (about 70 of 1,394),
or of more than 20% of the scored products in one category and at least five products in it. A run
is everything one scoring pass would publish together, and splitting a pass does not make it
smaller. When triage clears the run, each change in it still follows its own row.

**Triage** looks for the cause on the platform, in this order, and stops at the first one that
explains the change:

1. **Did the data break?** Fetch the source again, and check for missing or partial data. If it
   broke, the change is dropped and the scoring reruns on good data.
2. **Did we change something?** Look for a new rule, prompt, formula, LLM model or artifact link.
   A change that a person approved can explain the result. One that nobody approved never clears
   it, and the results stay held until a person approves the version or it is undone.
3. **Did the world change?** Look for a second source that shows it, such as a release, a license
   change or a real change in downloads.

Triage clears a change only when it finds a cause and evidence for it. If all three questions come
up empty, a person gets the case with what was checked, the likely cause and a suggested decision.
Triage never edits a rule, prompt, formula or eval to make a change pass.

**Scores stay at their last good values** while a change is in triage or waiting for a person. Every
cleared change records its cause, the evidence and who or what cleared it. Every score can be
returned to its last accepted value.

## Consequences

A registry-only batch is no longer blocked by identity gates it is forbidden to repair.
Those gates still protect the corpus from silent drift, but they do it where the drift can
happen — on `main` — rather than on a proposal that adds only registry rows.

The identity pass fixture is outside that exception. Its tail membership block is a pure
function of `sources/registry/*.yaml`, so it is derived when the fixture loads rather than
committed and regenerated on `main`. A registry-only proposal passes CI
in full, and two pull requests that add tail rows no longer conflict on the fixture. Item 3
still governs every fixture that stores corpus-derived state.

Two independent product PRs merge back to back with no fixture repair. The intentional
change gate moves from digest pins to the per-PR semantic diff. Review effort is spent on
the sheet and on confirmation tasks, not on re-pinning. The front end must implement the
observed-product presentation before any tail row is published; until then tail rows stay
out of the payload.

On a switched axis, routine increases reach the public without waiting for review, and review
time goes to openness classes, category stages, rule changes and the cases triage could not
explain. The cost is that a wrong one-level increase can be public before anyone sees it. The
evidence requirement, the unusual-run limits and the return to the last accepted value bound that
cost.

## Unchanged

One product, one category. Head products fade but are never demoted. Low-confidence
identity goes to a human. The resolution ledger never shrinks. Taxonomy cannot outrun the
rubrics. Every merge into this repository is human.
