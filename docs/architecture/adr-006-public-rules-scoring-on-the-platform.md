# ADR-006: The rules are public in the repository; the platform runs the scoring

**Status:** Accepted 2026-12-29. Takes effect one score at a time, as described under
*When it takes effect*.
**Replaces:** [ADR-001](adr-001-repo-owns-scoring-semantics.md).
**Context:** `data-architecture.md` AD-1, AD-2, AD-8

"The platform" is Artio. Other documents here call it OSO, its earlier name.

## Decision

1. **The repository holds the rules, in public.** They are:
   - **prompts**, which tell an agent how to read a source and turn it into a fact;
   - **formulas**, which turn facts into a score: weights, bands, thresholds, license tiers,
     routing and abstentions;
   - **evals**, which are examples with answers a person has approved;
   - **screening limits**, which decide what discovery may list;
   - **human decisions**: rulings, and exceptions to a score with a reason and a review date.

   Product, organization, category and artifact identity stays here too, with category
   membership and the taxonomy.
2. **The platform holds and runs the scoring code.** The code applies the rules and adds none of
   its own. A threshold, a precedence order or an abstention that exists only in platform code is
   a defect, and the fix is to write the rule here.
3. **Agents produce facts. They never pick a score directly.** An agent answers a specific question
   and cites its evidence. A fixed formula turns the answers into the score, so the same facts and
   the same rules always give the same score. This covers capability: an agent may judge whether a
   product meets a checklist item, and may not choose the 1 to 5 level. Until a score switches, an
   agent may still propose a value for it in a pull request that a person merges.
4. **A person approves every change to the rules.** That includes a change to a prompt, a formula,
   an eval, a screening limit or the LLM model that reads the prompts. Prompt and model versions
   are pinned, and a changed prompt, formula or model passes the evals before it is used. Where the
   platform cannot pin a model version, a check compares the model that answered with the approved
   one and holds the new answers when they differ. Results from an unapproved version never publish.
5. **Every score records what produced it:** the version of the rules, as a commit of this
   repository, the run, the evidence, and the LLM model and prompt version where one was used.
6. **Current facts and scores come from the API.** The repository does not carry a running copy.
   Anyone may take the facts and score them with their own rules and evals.
7. **Each release keeps a fixed copy of its scores in the repository.** A past release stays
   readable from git whatever happens to the platform.
8. **The platform's data and code can be exported in full:** facts, evidence, scores, history and
   the scoring code. The export is enough to recompute a release's scores without the platform. It
   is tested before the first score switches.

This ADR does not say which score changes need a person before they publish. That is
[ADR-004](adr-004-machine-proposals-and-the-public-tail.md)'s subject, and ADR-004 governs it.

## When it takes effect

Openness, adoption and capability switch separately. **Until a score switches, ADR-001's rules
apply to it:** `sources/scores/` is the accepted record, the repository's evaluator is the canonical
one, and a change is accepted through a pull request that a person merges.

A score switches when a person approves the switch. Before that:

- the platform's results have run beside the accepted ones for at least two weekly cycles, and for
  openness also for the two releases that `data-architecture.md` §9.2 asks for;
- the export in item 8 has been tested;
- if the score uses an LLM, its model version is pinned or the check in item 4 is in place.

The last accepted results are kept, so that a switched score can go back to them.
`data-architecture.md` AD-1 records which scores have switched.

Rulings in force also hold for a score until it switches. The pull request that makes a switch records
the ruling that replaces any of them, in `docs/rulings/log.yaml`.

Nothing is deleted from the repository because of this ADR. A file leaves only after its copy on the
platform is proven complete and a person approves the deletion.

## Why

ADR-001 kept rules, code and accepted scores together, so that no scoring change could happen
without a diff somebody reads. That protection is about the rules. It holds as long as every rule
is public and versioned here, and every score names the version it used.

Keeping the code and the scores here as well has a cost that grows with the map. The score files
grow with every product, and each new measurement needs a commit before anyone can use it. The
evidence is collected on the platform, so the scoring belongs beside it.

Two risks come with the move, and the decision answers each:

- **The public cannot read the scoring code in the repository.** The rules, the evals and the facts
  are public, so anyone can check a score against them.
- **Scoring depends on a closed platform.** The export and the release copies are what make leaving
  possible, which is why both are requirements.

## Consequences

- A formula here has to be complete. Whatever the code needs in order to score, including route
  order, caps, freshness limits and abstentions, is declared, or the code would have to invent it.
- Both openness computations stay until openness switches. Agreement between them is evidence for
  the switch, not permission to retire the platform's computation.
- After a score switches, the repository's evaluator for it is the duplicate. Retiring it is a
  separate change that a person approves.
- Tables the platform's scoring writes are platform-owned. Where a release copy reads one, it is a
  dependency contract under [ADR-003](adr-003-repository-scope-boundary.md), not a governed asset.
- Collecting evidence for scoring, or scoring itself, moves off the repository only under this ADR.
