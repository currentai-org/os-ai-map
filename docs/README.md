# os-ai-map documentation

Start here. This repo is organized around the **task you arrived to do**, not the internal
name for it. Find your task below, open the one workflow it points to, and follow it. Each
workflow names the reference material and the exact gates it needs; you should not have to
know the internal vocabulary before you begin.

## The doors

| I want to… | Workflow | Skill |
|---|---|---|
| Find products the map does not have yet | [`workflows/discover-candidates.md`](workflows/discover-candidates.md) | `discover-candidates` |
| Add a new product to the map | [`workflows/add-product.md`](workflows/add-product.md) | `add-product` |
| Change something about an existing product | [`workflows/update-product.md`](workflows/update-product.md) | `update-product` |
| Create a category, or change its definition, weights, or roster | [`workflows/edit-category.md`](workflows/edit-category.md) | `edit-category` |
| Turn a preliminary category's seed roster into published products | [`workflows/promote-category.md`](workflows/promote-category.md) | `promote-category` |
| Re-verify a whole category against its sources | [`workflows/refresh-category.md`](workflows/refresh-category.md) | `refresh-category` |
| Change the schema or meaning of an axis, corpus-wide | [`workflows/migrate-axis.md`](workflows/migrate-axis.md) | `migrate-axis` |

`update-product` is a router: describe what changed and it sends you to the right procedure.
When in doubt about which door, start there.

## The kinds of document

- **`workflows/`** answers *how do I accomplish this task?* — one per contributor intent, all
  in the same template.
- **`reference/`** answers *what rules and concepts govern the task?* — the normative specs the
  workflows point at. A rule lives here once; workflows reference it rather than restating it.
- **`operations/`** is maintainer-only: deploying warehouse models, publishing the map, running
  the fetchers, stopping and undoing automatic publishing
  ([`operations/automatic-publishing.md`](operations/automatic-publishing.md)), and one-off migrations such as the Phase 2 source-table rename in
  [`operations/artifact-state-rename.md`](operations/artifact-state-rename.md). Editors do not
  run these (see `AGENTS.md` on the read-only boundary).
- **`schemas/`** is the machine-readable JSON Schema for the source files.
- **`rulings/`** is the maintainer's decision log: every ruling an agent could not make, who
  made it, why, and where the rule it changed now lives. Read it before asking the maintainer
  anything. The format is in [`rulings/README.md`](rulings/README.md), and
  `build.review_queue` lists what is still waiting on one.
- **`briefs/`** holds dated gap reports on questions the map answers without scoring, such as
  public AI compute, which is not product-shaped. Like the sweep records in `sweeps/`, each brief
  is a record of what its sources said on its date. It gets refreshed by a new brief, not edited.

## What belongs in a doc

These documents describe how the system works **now**. Someone reading `main` should not have
to mentally subtract six weeks of migration history to understand the current contract.

**Authorship is the test, not subject matter.** A mutable fact may appear only when it is
generated from source at build time. A human must not hand-maintain a value that changes
through normal operation of the system.

| Keep | Delete |
|---|---|
| What a field means, who owns it, how a gate behaves, what the architecture is | Migration chronology: "it was `max()` until…", "these were numbered G1-G6 until…" |
| A current operational limitation, in its one canonical place | Point-in-time observation: "as of 2026-08-20, of 22 datasets, 13 carry…" |
| A date that identifies an immutable artifact — an accepted ADR, a frozen baseline capture, a schema example, a temporary rule while it is still in force | A hand-typed corpus size: "522 products", "openness on all 522 rows" |
| A count interpolated at render time, as `docs/methodology.md` does via `build/render.py` | A count someone typed and must remember to update |

Growth of the corpus should almost never require a documentation change. If adding a product
would make a sentence wrong, that sentence is describing the size of a mutable set — rewrite it
structurally ("adoption may be absent where no qualifying instrument exists") or delete it.

**Every rule has one normative home.** Reference docs own domain semantics; architecture docs
and ADRs own system boundaries and architectural decisions; operations docs own maintainer
procedures. Every other document links to that home rather than restating the rule. Two
plausible-looking statements of the same rule are more dangerous than one stale number, because
both read as authoritative. This applies within a file as much as across them.

## Reference material

| Doc | What it governs |
|---|---|
| [`reference/identity.md`](reference/identity.md) | Slugs, aliases, the assessed product's boundary, and how releases combine into a tier |
| [`reference/data-format.md`](reference/data-format.md) | The files under `data/` where products, organizations and categories are edited, and the copies generated from them |
| [`reference/openness.md`](reference/openness.md) | The openness ladders, license tiers, and classes |
| [`reference/adoption.md`](reference/adoption.md) | The adoption bands and instruments |
| [`reference/adoption-counting.md`](reference/adoption-counting.md) | Draft rules for what counts toward adoption: packages, model and dataset families, stars, close calls |
| [`reference/capability.md`](reference/capability.md) | The capability axis and the peer-comparison instrument |
| [`reference/evidence-and-freshness.md`](reference/evidence-and-freshness.md) | What `last_verified` means, how an axis earns it, the gates |
| [`reference/where-scores-live.md`](reference/where-scores-live.md) | Which axis is in the repo, which is in the warehouse, and which tables only look like scores |
| [`reference/product-copy.md`](reference/product-copy.md) | The prose guide: `description`, `comments`, the score notes, `shows`, and editor-facing prose |
| [`reference/gap-analysis.md`](reference/gap-analysis.md) | How the map derives gaps from scores |
| [`reference/language-classification.md`](reference/language-classification.md) | How a language is classified, and how the classification feeds category membership and the size yardsticks |
| [`reference/queries.md`](reference/queries.md) | Query conventions for the warehouse |
| [`reference/sibling-invariants.md`](reference/sibling-invariants.md) | What must hold between a product and its siblings |
| [`reference/notebook-design.md`](reference/notebook-design.md) | The published map's visual style |

## Architecture

How the data assets fit together, as opposed to what any one of them means. Read these
before moving a table between namespaces, retiring a model, or changing what a schedule
claims.

| Doc | What it governs |
|---|---|
| [`architecture/data-architecture.md`](architecture/data-architecture.md) | The namespaces, the target DAG, the gates and their protected edges |
| [`architecture/adr-001-repo-owns-scoring-semantics.md`](architecture/adr-001-repo-owns-scoring-semantics.md) | Replaced by ADR-006; its rules apply to each score until that score switches |
| [`architecture/adr-002-registry-curated-catalog-discovered.md`](architecture/adr-002-registry-curated-catalog-discovered.md) | `registry` versus `catalog`, and which tables are misfiled today |
| [`architecture/adr-003-repository-scope-boundary.md`](architecture/adr-003-repository-scope-boundary.md) | What this repository governs, and what belongs to the platform |
| [`architecture/adr-004-machine-proposals-and-the-public-tail.md`](architecture/adr-004-machine-proposals-and-the-public-tail.md) | The tail tier, who may merge what, which score changes publish without a person, and where an LLM may judge |
| [`architecture/adr-005-closed-product-inclusion.md`](architecture/adr-005-closed-product-inclusion.md) | Why closed products are on the map, and the guidance for the borderline ones |
| [`architecture/adr-006-public-rules-scoring-on-the-platform.md`](architecture/adr-006-public-rules-scoring-on-the-platform.md) | Who owns scoring: public rules here, scoring code on the platform, and what a switch requires |
| [`architecture/adr-007-tested-decisions-publish-automatically.md`](architecture/adr-007-tested-decisions-publish-automatically.md) | Which decisions can publish without a person, the test each must pass first, and what stops them |
| [`architecture/current-state-dag.md`](architecture/current-state-dag.md) | Generated dependency graph |

The inventory those documents specify is [`warehouse/assets.yaml`](../warehouse/assets.yaml),
gated by `tests/test_assets_inventory.py`. It is the authority on what an asset is, who reads
it, and whether its schedule has ever fired — check it before assuming a table is unused.

## Skills off the primary path

Every skill is classified in `skills/registry.yaml` (validated in CI). Beyond the six primary
doors above:

- **Advanced** — deep editorial skills for maintainers: `build-rubric` (derive a category's
  scoring ladder), `clean-corpus-prose` (rewrite notes, `shows` and footnotes that were written
  for the score auditor rather than the visitor, one category per pass, never a score or a
  date), `refresh-all-categories` (drive the whole-corpus sweep), and `ruling-session` (clear
  the maintainer's open decisions in one walk-and-talk pass and record them in the rulings log).
- **Internal** — infrastructure and analysis, not map-editing: `add-data-source` (record a new
  data input: an OSO-owned dependency contract or a repo-owned asset, under ADR-003),
  `pyoso-analyst` (read-only warehouse analysis), `publish-release` (cut a versioned release and
  update the changelog; maintainer only), and `audit-repo-accuracy`
  (check that the skills, docs, tests and fixtures still describe the system; read-only).

For the repo map, build pipeline, and data model, see `AGENTS.md`.
