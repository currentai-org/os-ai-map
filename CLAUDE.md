# CLAUDE.md

Entry point for agent sessions in `os-ai-map`. Four things, then get to work:

1. **`AGENTS.md` is the repo map** — directory layout, the `build/` stages, the data model,
   how to write to `data/` and `sources/`, and the traps that have caught people before. Read it.
2. **`docs/README.md` routes your task to its workflow.** Find yours there and follow the
   workflow document; do not improvise a procedure one already carries.
3. **Use the registered skill for that workflow.** They live under `.claude/skills/` (symlinks
   into `skills/`), so the Skill tool should list them by name; if it does not, read
   `skills/<name>/SKILL.md` directly. `update-product` is the router if you are unsure which
   door.
4. **Warehouse writes are maintainer-only.** UDM revisions, static-model reloads and notebook
   publishes are steps under `docs/operations/`. An editor session works in `data/`, `sources/`, `docs/`
   and `notebooks/`, and opens a PR.

## Scope boundary

This repository governs the **Open Source AI Gap Map's data system**, not the OSO organization's
warehouse. Two files, kept disjoint: a **governed asset** belongs in `warehouse/assets.yaml` only if it
is a governed output (a published table powering the map), repo-owned computation implementing/auditing
map semantics, a repo-owned data artifact, or a temporary repo-owned compatibility shim with an exit
(there are none as of 2026-09-20 — the last two were platform-authored and were retired). A **direct
OSO input** those depend on belongs in `warehouse/dependencies.yaml` as a contract (not owned) —
**never in `assets.yaml`**, and the `PLATFORM MIRROR (read-only)` banner on a `warehouse/models/` file
is how that file says so, with no exception (gated by `mirror_ownership_violations`). A table
that merely exists on OSO, or is read only by a standalone notebook or another platform product, is
**out of scope** entirely — it lives on OSO. See `docs/architecture/adr-003-repository-scope-boundary.md`
(Accepted; fully implemented). ADR-003 is **done**: the mechanism (the `role` field,
`warehouse/dependencies.yaml` contracts, the root-scoped DAG, the anti-reintroduction gates) and the
externalization (the 28 backlog assets removed from this repo's inventory + publisher and frozen under
platform ownership — disposition `frozen-without-producer`, no OSO deletion; see
`warehouse/audits/externalization.json`) have both landed. The governed inventory is the Gap Map's own
data system — 45 governed assets + 45 dependency contracts; `population: long_tail` is retired and the
gates keep peripheral OSO tables out. The old Phase-5 namespace-move runbooks stay **superseded**.

## Conventions

- `uv` for everything Python. `uv run python -m build.<module>`; every module takes `--help`.
- Trino SQL for warehouse work.
- American English. No AI tells in commits, PRs, or prose.
- Category slugs are `underscore_form`; product and org slugs are `kebab-case`.
