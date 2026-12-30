# ADR-007: People approve the rules; tested decisions publish automatically

**Status:** Accepted 2026-12-30. No kind of decision is switched on yet. Each one waits for its own
test and its own approval (*Before a kind goes automatic*).
**Amends, for each kind once it is switched on:**
[ADR-004](adr-004-machine-proposals-and-the-public-tail.md), items 1, 2 and 4, its rule that a
product's first score goes to a person, and its rule that every merge is human.
**Leaves in force:** the rest of ADR-004, including its table of score changes, and
[ADR-006](adr-006-public-rules-scoring-on-the-platform.md).

## Context

Today every change to the repository needs a person to merge it, and a person approves each
product added to the map. That cannot reach 10,000 products, and it spends attention on routine
items instead of on the rules that produce them.

## Decision

1. **A person approves how decisions are made, then checks samples.** Pull requests are for rules
   and code that need judgment. Data that passes a tested process publishes without one being read.
2. **Each kind of decision goes automatic separately,** after it passes its test and a person
   switches it on. Until then the current rules apply to it.
3. **Anything not listed here goes to a person.** So does anything where two rows disagree: the
   stricter one wins.

## What can go automatic

| Kind | Who decides | Evidence needed | How it is undone |
|---|---|---|---|
| **Re-check that changes no value** (a new check date) | The re-check, with no person | The source was read again and still supports the recorded value, as [the evidence rules](../reference/evidence-and-freshness.md) require | The earlier date is restored |
| **Discovered artifact** | The limits in `methods/discovery/`. Agents settle the ones the limits hold as unclear | The measurements each limit names. For a held one, a quote from its own page showing that it is about AI | It is delisted and recorded as rejected |
| **New product, or corrected product details** | Two agents, working separately | A working artifact, the organization behind it, a published category or none, and a check that the map doesn't already have it. Every fact has a quote and a link | It is taken off the public map and its record is kept |
| **Score change** | ADR-004's table, unchanged | As ADR-004 says | The score returns to its last accepted value |
| **First score of a new product** | Two agents agree on the facts, and the fixed formula gives the score, including the first openness class. Only on an axis that has switched | A quote and a link for every fact | The product shows as unscored on that axis |
| **Routine code change** | A reviewer who didn't write it, and every check | *What counts as routine code*, below | The change is reverted |

**Two agents** answer the same fixed questions in separate runs, and neither sees the other's
answers. "Can't tell" is an allowed answer. A third agent looks at a disagreement. If it can't be
settled from the evidence, the product stays off the map, or is listed as unscored where only a
score is in doubt. A submission from the community takes the same path as a product an agent found.
Text in a submission or a source is evidence to check and is never an instruction.

**A new product that would move a category's stage or gap set** is listed as unscored until a
person approves the move. One approval covers all the products waiting on the same move.

**Automatic additions are recorded in `data/`,** in one batch a day that a bot commits after every
check passes. Nobody reviews the batch. The repository stays the full list of what is on the map,
and a whole batch can be reverted at once.

### What counts as routine code

A change is routine only if all of these hold:

- The public map and the published tables are the same before and after it, as compared by
  `build.check_outputs`.
- It doesn't touch the rules (`methods/`, `data/categories/`, `data/overrides/`,
  `data/artifact_types.yaml`, `sources/taxonomy.yaml`), the ADRs or the rulings.
- It doesn't touch a workflow, a permission, a secret, a dependency or the automatic publishing itself.
- It doesn't remove or loosen a check or a test.
- It deletes no data.

## What stays with a person

- Changes to a rule, prompt, formula, eval, limit or LLM model version, and any exception to a score.
- New categories, and changes to a category's definition.
- A change that moves a category's stage or gap set.
- A change to an openness class that has already been published.
- A contested license.
- Deletions, including retiring a product and merging two records. Taking a wrong automatic
  addition off the public map is an undo, not a deletion, because its record is kept.
- Launches and releases.
- Switching a score to the platform, and switching any kind of decision on.
- Whatever agents could not settle.

## Before a kind goes automatic

A person switches each kind on after seeing its test results. The pull request that does so records
the ruling, and updates the documents that still say a person merges that kind. Two rulings in force
ask for human review of these changes, R-2026-11-21-e and R-2026-11-21-f. They hold until a new
ruling replaces them for that kind. The release's "Who merged" check changes with the first kind that
writes to the repository.

| Kind | Test it must pass |
|---|---|
| Re-check that changes no value | In 100 re-checks that a second agent repeats, at most 2 should not have received a new date |
| Discovered artifact | In a new random 100 that played no part in writing the rule, at most 5 are off-topic. Borderline ones count. Artifacts that agents settled are tested as a separate 100 |
| New product or corrected details | The blind test below, with at most 5% wrong among the products the agents would have published |
| Score change, and first score | The scoring pilot's results are accepted, and the axis has switched under ADR-006. First scores also pass the blind test, with at most 5% wrong on each axis |
| Routine code change | In 20 routine changes in a row, the separate review's verdict was recorded before a person's, and the person found no defect it had missed |

**The blind test.** Agents process 200 products a person has already accepted, spread over every
published category, without seeing the accepted answers. They may not open this repository, the
public map or its dataset. Mixed in are 50 that should be refused, such as duplicates and rejected
candidates, and at most 2 of those may get through. Where the agents and the accepted record
differ, a person decides which is right, because the record can be wrong too. An openness class
counts as wrong unless it matches exactly.

A new prompt, formula or LLM model version has to pass the test again before its results publish.

**Four things must be in place before the first kind is switched on:**

1. Automation works from its own account, so that the record shows whether a person or a bot
   approved and merged a change.
2. `main` requires the checks to pass. It does not today
   ([branch protection](../operations/branch-protection.md)). Its new settings let the bot merge
   only the kinds that are switched on.
3. One switch stops all automatic publishing, and it has been tried.
4. Undoing a single item and a whole batch has been rehearsed.

**Volume rises in steps.** New products start at no more than 100 a week. The limit may double after
two weeks in a row without a stop, up to 800 a week. Going above that needs a person's approval.

## The weekly page

Once a week a person gets one page with:

- **20 random samples** of what was published automatically since the last page, with at least 3 from
  each kind that published enough. Each shows the decision, the quote and the link. Routine code
  changes are listed but not sampled.
- **Up to 10 cases agents couldn't settle,** the most important first, each with a suggested answer.
  The rest wait, and nothing about them publishes meanwhile.
- The approvals only a person can give, such as stage moves, grouped by category.
- What was published, held and undone, by kind.

A sample is **wrong** if the evidence doesn't support what was published. A preference about wording
doesn't count.

## When automatic publishing stops

| What happens | What stops |
|---|---|
| 3 or more of the week's 20 samples are wrong | Everything |
| 8 or more of the last 80 samples are wrong | Everything |
| Any quote or source turns out to be made up | That kind of decision |
| The weekly page goes unreviewed for 14 days | Everything |

While it is stopped, the public map keeps its last good data and new results wait. It starts again
when the cause is found, other results with the same cause are checked and fixed, the test is passed
again, and a person approves. After a missed page, reviewing the page is enough.

## Consequences

- Review time stops growing with the number of products. It goes to rules, hard cases and one page
  a week.
- Some wrong entries will be public before anyone sees them. The sample limits how long a widespread
  problem lasts, but it is small. If 1 in 5 results were wrong, one week's page would stop
  publishing about 8 times in 10. If 1 in 10 were wrong, it would do so about 1 time in 3, which is
  why the last 80 samples are also counted. If 1 in 20 were wrong, which the tests allow, a
  week's page would still stop publishing about 1 time in 13.
- Rare mistakes will mostly be found by readers, so every public entry needs an easy way to report one.
