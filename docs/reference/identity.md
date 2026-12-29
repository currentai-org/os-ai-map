# Identity Guide

What a product's slug is, how far to collapse it, and what happens to scores when releases
merge. Normative. When a rule here changes, change the guide first and make the code follow.

> Companion to `docs/reference/evidence-and-freshness.md`, which owns how a score earns its date, and
> `docs/reference/openness.md`, which owns the ladders. This guide owns identity: the slug,
> its aliases, a product's lifecycle (ending, ended), the boundary of the assessed product, and
> the combine rules that apply when one slug covers several releases.

## The slug is the identity

A product's slug is its filename stem, its key in every roster, its join to
`sources/scores/<slug>.yaml`, and what deep links are built on. So it has to be stable, and the
rule that makes it stable is mechanical: **a slug may leave `sources/products/` only by
appearing as an alias on the product that replaced it.** `build/validate.py` enforces both
directions — an alias may not collide with a live slug, and no two products may claim the same
one.

Aliases live on the record they describe:

```yaml
name: claude-opus
display_name: Claude Opus 4.x
type: model
aliases:
- claude-opus-4-7
- claude-opus-4-x
```

They live on the record rather than in a central alias file, and two properties of a central
file are why. A duplicate key there keeps only the last value, silently, because PyYAML does not
error on one — so a second rename of the same retired slug disappears. And a file whose job is
"the alias map" accumulates other top-level keys that look like alias maps and are not, each of
which belongs on the record it describes.

## How far to collapse: what the vendor sells

Pitch the slug at **the level the vendor markets as the product**, not at a release.

Google sells "Gemma" and 2/3/4 are versions of it, so the slug is `gemma`. OpenAI sells GPT-4o,
GPT-4.1, GPT-5 and GPT-6 as distinct lines, so those stay apart, and an older line keeps its own
slug while its API product is live rather than being read on its successor. Anthropic sells Opus, Sonnet and Haiku,
so `claude-opus` covers 4.5 through 4.8.

A slug that bakes in a version goes stale the day the next release ships, and then costs an alias
forever. `build/validate.py` rejects a version or size token in a `base_pretrained` or
`finetuned_chat` slug unless the product declares why:

```yaml
version_in_identity: OpenAI markets GPT-4o as a distinct product, not a version of GPT
```

The presence of the field is the exemption and the value is the reason — the same shape a
category's `deferred` block uses. Datasets and hardware are not
checked, because there the version genuinely is the identity: `oscar-2301` is a specific crawl,
`raspberry-pi-5` is a specific board, and the next one is a different product rather than an
update.

### A rename made before anything linked owes no redirect

**An alias is a promise to anyone holding an old link.** Where no such link could exist, make no
promise, and leave the slug free to be reused. That is why a batch of slug collapses done before
deep linking shipped carries aliases while two individual renames from the same period do not,
and re-adding those two would be a bug: `grok` became `grok-app` and the slug is now reused by a
different live product, xAI's Grok 4.20 model tier, so an alias would redirect a live page onto
an unrelated one. `github-copilot-github-microsoft` → `github-copilot-ide` is the
other, and its target sits beside a still-live `github-copilot`.

**Once links exist, a rename costs an alias forever**, which is the reason the slug is pitched at
the tier a vendor sells rather than at a release.

### A model host: a product, or an edge on the model it serves

A service that runs models for others is a product in `inference_code` when it is an
**independently identifiable inference service with its own public endpoint, documentation and
applicable terms** (R-2026-11-18-c, replacing R-2026-11-17-c). Mistral Studio is the reference case:
`api.mistral.ai`, its own API reference and its own commercial terms. Serving several models is
supporting evidence that a host is a product of its own, not a requirement: a single-model service
with its own endpoint, documentation and terms passes too. The test is the same for a national or
regional host as for a global provider. Who runs the host, and which region it serves, do not enter
into it.

**Public** means available under generally applicable eligibility and signup conditions, without
discretionary institutional approval. Payment, ordinary account verification and geographic
restrictions do not disqualify a service on their own. A service reached only through a grant,
a membership decision or an institution's approval is not public, which is why PLGrid's LLMLab,
open to PLGrid grant holders, stays parked.

What fails the test is a **distribution relationship**: a model exposed through someone else's
gateway, with no endpoint, documentation and terms of its own. That is an edge on the model's row,
recording that the model is served there, and it stays parked until the map has a many-to-many
`served_by` relationship between models and hosts. A scalar attribute on the model cannot hold it,
because one model can have several hosts and one host can serve several models. A host with no
public anchor, no page a reader can open to see the service, is parked whatever it serves, because
there is nothing to test.

Passing the test makes a host a product. It does not decide the tier. A qualifying host is scored
like any other product, and whether it sits in the head or the tail follows
[`../architecture/adr-005-closed-product-inclusion.md`](../architecture/adr-005-closed-product-inclusion.md)
with no exception for being a host. Most hosts are closed managed services, so the best-in-class
test there usually decides it.

### A record taken off the map

A record leaves without an alias only when it should not have been a product and nothing replaced
it. A maintainer decides that. The decision goes in `docs/rulings/log.yaml`, the slug goes in
`REMOVED_BY_RULING` in `build/check_retirement.py` with the ruling's id, and each deleted file gets a
`removals` entry in `warehouse/audits/externalization.json`. Its page has nowhere to redirect.
The first two are `openai-internal-evals` and `anthropic-internal-coding-evals`, private test sets
that are published nowhere and so can have no artifact (R-2026-12-29-a). A product whose service has
stopped is not this case: it keeps its record, as "A product that has ended" describes.

## A product that is ending

Between live and retired there is a third state: the product still works, still has users, and
stops on a date somebody has announced. Retirement does not fit it. Retirement here is
implemented as aliasing a dead slug onto the product that replaced it, and a withdrawal has no
successor to point at, so the mechanism has nothing to attach to. Dropping the record instead is
not available either: the gates require a product in exactly one category roster and exactly one
org roster, and a single-product organization goes with it.

So the product keeps its record and declares the date:

```yaml
end_of_life:
  date: '2026-12-31'
  source: https://perspectiveapi.com/
  shows: "'Perspective API is sunsetting and service is officially ending after 2026',
    with 'The service will remain active until December 31, 2026'"
  accessed: '2026-08-13'
```

`date` is the day service stops, not the day it was announced, because the reader's question is
how long they have. `source` and `shows` are required for the same reason a score's citation is:
an end-of-life date is the least checkable claim on the record, and a page saying support ends is
a different date from a page saying the service is switched off.

### What it changes, and what it does not

**Identity is untouched.** The slug stays live, the product stays in exactly one category roster
and one org roster, its organization stays resolvable, and its score files stay where they are.
That is the whole difference from retirement, and it is what makes declaring one cheap.

**No number moves.** Openness, adoption and capability read the same. So do the derived
`overall_score`, `tier` and `mature`, and so does the category's stage and its gaps: an
end-of-life product counts toward its category exactly as it did the day before the field was
added.

That is a deliberate rule and not an artifact of the first case. `perspective-api` is
`openness.class: closed` and the stage computation is strict open-only, so it was inert either
way — recomputing `safeguards` with the row removed returns the same Stage 3 and the same
`adoption` gap. The rule has to hold for the case that is not inert, a fully open product at 4.5
that stops in three months, and for that case the argument is:

- A stage is a **count of what exists now**. Excluding an ending product would drop a category a
  rung on a calendar tick, with no evidence change and nobody deciding anything. Promotion in
  this repo is a human act; demotion is not allowed to be cheaper than promotion.
- Where a sunset has genuinely moved usage, that belongs in the **adoption level**, written by a
  curator with a source a reader can audit. A penalty applied by the schema would double-count
  with an honest re-score and would be invisible in the numbers it changed.
- The reader is better served by the fact than by an arithmetic gesture. "This category's leading
  open option stops in December" is a sentence the map can print. A silently lowered stage is not.

**Nothing happens when the date passes.** Nothing in the build compares `end_of_life.date` to
today's date. `build/serialize.py` copies the declared date onto the product row, the gates read
it as a declared fact, and no arithmetic anywhere consults the calendar, so a record whose date
has gone by serializes, validates and scores exactly as it did the day before. A passed date is a
curation trigger, not a transition: the next curator to read the record checks whether the
service has actually stopped. If it has and a genuine successor exists, the slug retires onto it
through the alias mechanism. If it has and nothing replaced it, the curator records that it
ended, which is the next section. If the vendor moved the date, the record takes the new one.

### What a consumer sees

`build/serialize.py` emits `date` and `source` onto the product row in the payload, so a consumer
can say the product is ending and link the announcement. The `shows` quote stays in `sources/`:
the payload carries the claim, the repo carries the audit trail. `build/check_payload.py` fails
on a row whose `end_of_life` it cannot read, because a malformed record renders as nothing and
would leave the map looking as though it had checked and found no sunset. Rendering it is the
front end's side of the contract, and until `aipotluck.org` reads the key, the fact reaches a
reader only through the prose fields.

## A product that has ended

A product whose service has stopped, with no genuine successor, keeps its record and a past-dated
`end_of_life` that says so (R-2026-12-14-a). The rule is general: it does not depend on the
product, its category or how open it was, and it is lifecycle policy rather than part of any
rubric.

- **Kept:** the slug, the record, its places on one category roster and one org roster, its
  scores, its evidence and its observations, as they stood when last checked. Nothing is deleted
  and nothing is re-scored.
- **Left out:** the category's stage and gaps; the active product counts (the payload's
  `n_active`, the README's product badge, the export's `active_count` and its tier tallies); and
  routine verification, which is the oldest-first re-verification batch and the capability
  worklist (`build/reverify.py`), the claims exported for the platform freshness producer
  (`build/source_claims.py`), redate proposals (`build/proposals.py`), the adoption
  reconciliation's dates and tier-change queue (`build/adoption_freshness.py`), the Phase 4
  adoption release gate (`build/check_reconciliation.py`), the freshness window
  (`build/check_freshness.py`), the verification sweep (`build/sweep_status.py`) and the license
  leg of the contradiction sweep. The notebook's openness-mix chips, its category verdict and its
  openness-by-type bars leave it out too.
- **Shown:** its row stays in its category's `products`, flagged `ended`, so a reader can find
  the product and see that it is gone. The notebook's category table labels the row retired, and
  the count beside the category's name still includes it, because it counts listed rows.
- **Not aliased:** an alias says a slug is now another product, so an ended product with no
  genuine successor gets none. A vendor pointing users at a different kind of product is not a
  successor (`docs/workflows/refresh-category.md`). Where a genuine successor exists, the slug
  retires onto it through the alias mechanism instead, and this section does not apply.

### What declares it

The ending is a curator's declaration, `end_of_life.ended`, written from a page that says the
service is gone. It carries its own evidence, apart from whatever page dates the ending:

```yaml
end_of_life:
  after: '2026-09-17'
  source: https://pypi.org/pypi/patronus/json
  shows: PyPI lists release 0.1.26 of the patronus package, the platform's Python SDK, uploaded
    at "2026-09-17T12:22:27" and not yanked ... No source read gives the day the service stopped.
  accessed: '2026-12-14'
  ended:
    confirmed: '2026-12-13'
    source: https://docs.patronus.ai/docs
    shows: The docs home reads "This documentation is retired" and "The LLM evaluation platform
      documented on this site is retired ..." It gives no date.
    accessed: '2026-12-14'
```

What `ended.shows` quotes has to say the service is gone. An unreachable page, a 401, an empty or
archived repository and a quiet changelog are not endings: a service nobody can read is held in
`sources/verification_queue.yaml` until something says what happened to it, and archival alone
never establishes an end (R-2026-11-08-k).

### Two dates, kept apart

- **When the service stopped.** `date`, when a source documents the day. When none does, `after`
  (the latest day the service is known to have still been offered) and `on_or_before` (the
  earliest day it is known to have stopped) bound it, and `date` stays empty. Either bound may be
  missing; `source` and `shows` say what fixes each one. `on_or_before` adds something only when
  a page shows the service gone earlier than the confirmation. When the notice itself is the
  first sign, as in the record above, `after` stands alone and `ended.confirmed` is the upper
  bound.
- **When the map confirmed it.** `ended.confirmed`, the earliest dated read on record of a source
  that says the service is gone. Nobody can read that a service is gone before it goes, so this
  is an upper bound on the ending, and it is never written into `date`.

`build/validate.py` holds them in order: `after` before `on_or_before` and before
`ended.confirmed`, `on_or_before` and `date` on or before `ended.confirmed`, `ended.confirmed` on
or before `ended.accessed`, and neither observation date later than today. It also refuses `date`
beside a bound, and a bound on a record with no `ended`, whose service is still running and has
an announced day to give.

### Why a declaration and not a date

The argument for the ending state still holds: a stage must not drop a rung on a calendar tick,
with no evidence change and nobody deciding anything. `ended` keeps that property. A category's
stage moves when a curator records the vendor saying the service is gone, the same act of reading
and deciding that moves any score, and a record whose date has passed without that act counts
exactly as it did. `build.vocabulary.is_ended` is the one reader of the state, and it reads only
the declaration.

### Its holds

An ended product's undated axes are not waiting on anything. Each hold on one closes with
`settled_by: product_ended` and a reason saying the axis stands as it was. `build/review_queue.py`
leaves those out of the open questions, and `tests/test_verification_queue_consistency.py`
requires the marker on every hold of an ended product and refuses it anywhere else. Axes that
were dated keep their dates; nothing re-dates them.

### What a consumer sees

The row keeps its scores, `overall_score` and `tier`, and adds `ended`: `termination`, holding
`date` or the bounds with their `source`, and `confirmed`, holding the confirmation's `date` and
`source`. `mature` is false, because it is the flag the stage counts. `end_of_life` on the row
keeps its `{date, source}` shape and appears only where a date is documented. The top-level
`n_active` counts the rows without `ended`, and `n_total` counts every row. These are additions,
so the payload contract stays at 2. `build/check_payload.py` gates the `ended` shape, refuses an
ended row that is `mature`, and checks `n_active` against the rows.

The ended row leaves the stage count, and lineage groups are still read over the whole roster. A
member's `part_of` is its own record, so members of an ended suite go on counting once between
them, and ending a product never raises its category's stage.

## Establish the product boundary first

Establish the assessed product boundary before evaluating its axes. Capability, openness, and
adoption must describe a coherent product or product family.

- For downloadable model families, assess capability using the strongest publicly obtainable
  artifact within that boundary. Do not borrow capabilities from hosted-only releases outside it.
- For hosted services, assess the publicly accessible service and its actual restrictions.
- Adoption may aggregate qualifying releases and channels within the established boundary.
- Openness must describe the artifacts supporting the assessed capability and their necessary
  components (`docs/reference/openness.md`, "A compound license resolves on all of its parts").
- Where hosted and downloadable offerings materially diverge, consider whether they constitute
  distinct products, on the test below.

Hosting an equivalent downloadable model is a distribution channel, not a reason to split: a
hosted service that serves the same model a user can download is one product reached two ways,
and no rule makes hosted and downloadable offerings separate products. A split is appropriate
only when the offerings have materially different functionality, release identities, or access
conditions that prevent a coherent assessment across all three axes, and only once each offering
is confirmed to be independently identifiable and materially different from the other.

Where a line is assessed as one product, its boundary includes its hosted release, and all three
axes read that one boundary under the combine rules in "When one slug covers several releases".
Where it is split, each product is assessed within its own boundary:

- Each has a clear identity and its own artifact inventory.
- Capability, adoption and openness are each read inside that product's boundary. A newer
  hosted-only release does not automatically govern a separately assessed downloadable product.
- Adoption is counted once. An artifact's measurement belongs to one of the two products, never
  to both (`product_membership` in "Rulings are typed by relation").
- The historical evidence and the identity lineage of the record that covered both are kept,
  not discarded, and the split is recorded in `sources/resolution_ledger.yaml`.
- The category's resulting distribution, stage and gaps are reviewed with the split.

## When one slug covers several releases

Collapsing releases into a tier means one score describes several things. The combine rules:

| axis | rule |
|---|---|
| adoption | **sum** across every declared artifact, every release included, then band |
| capability | **max** across the tier's publicly obtainable releases inside the boundary |
| openness | **the current release inside the boundary governs** |

Adoption sums because it measures how much the family is used now, and a trailing 30-day window
already makes it a measure of now: someone still downloading last year's release this month is a
current user of the product. Taking the max instead would drop those users, and it would lower a
family's band whenever a new release split its downloads, though no one had stopped using it. The
sum is taken on raw counts before banding, never across per-release bands, and within the winning
route only; `docs/reference/adoption.md` ("Sum across the family, not per artifact") has the
mechanics and `sources/signal_routing.yaml` declares it as `sum_across_artifacts: true`.

Capability takes the max because what a family can do is set by its best release that a user
can obtain inside the boundary.

Openness differs because it is a claim about what you can obtain, and what you can obtain is what
ships now. A family whose previous release was Apache-2.0 and whose current one is not is not an
open family, and taking the max would say it was.

The governing release is recorded on the score, beside the axis it governs:

```yaml
openness:
  score: 3
  class: open_weights
  governing_release: gemma-4
```

It is **declared rather than derived**, and the reason is worth keeping: many of the products
carrying one are closed or API-only, with no artifact to date. A derivation would cover some
products and not others, and a reader could not tell which kind they were looking at.

Confirming it still points at the current release is a re-read's job, which is why it sits inside
the axis a `last_verified` covers. Held outside the score, no freshness mechanism reaches it: a
vendor ships a new release and nothing notices.

### Most-restrictive across SKUs, and where it stops

Within the governing release, openness resolves **most-restrictive across that release's
distributed SKUs**. API-only tiers and unshipped previews are excluded, and absence of evidence
never lowers a tier — the warehouse guard is `skus_mapped = skus_reachable AND tiers_seen <= 1`,
which abstains rather than reporting a most-restrictive verdict over a subset it could not fully
read.

**Most-restrictive applies only across SKUs a user cannot substitute away from** — sizes and
quantizations of one model, where the flagship governs.

It does **not** apply across independent alternatives that fully substitute. Hermes 4 is the
case: Nous ships one recipe on four bases, two Apache-licensed and two Llama-licensed, and anyone
wanting Apache takes the Seed-OSS or Qwen build and gets it. Treating those as SKUs would have
published the family as restricted while open weights were freely available.

Nor does it apply across **separately released lines** that share a brand. A
speech family's text-to-speech model is neither a size nor a quantization of its recognition
model. `voxtral` is scored on its Apache-2.0 recognition line; Voxtral 4B TTS, announced on its
own with its own card, version and CC-BY-NC-4.0 license, is recorded under `components.context`
as a separate line. `higgs-audio` is the mirror case: Boson's own repository points to Higgs TTS 3
as the current release, so the TTS model governs and the Apache-2.0 speech-to-text checkpoints,
released weeks earlier in a collection of their own, are the separate line. Which line governs is
a reading of what the row tracks, and the note says which.

**A closed current release governs only inside its own boundary.** When a vendor ships its
newest release hosted-only while an older one stays downloadable, the boundary decides which
release governs ("Establish the product boundary first"). Where the line is assessed as one
product (`skyreels`, `qwen-image`, `qwen-omni`), its boundary includes the hosted release, so the
row is scored on that current release, 1/closed, and the older open release is recorded under
`components.context` and named in the note. How far the open line trails is then an availability
question, not an openness one, and belongs to a separate attribute rather than to the score.
Where the hosted and downloadable offerings are split into separately assessed products, the
newer hosted-only release governs the hosted product only. It does not automatically govern the
downloadable product, whose openness is read on the current release inside its own boundary.

Genuinely different named licenses across the SKUs of one product are rare — `gemma` (Gemma and
Apache-2.0), `hermes` (Apache-2.0 and Llama-3) and `zephyr` (Apache-2.0 and MIT) are the shape.
More common is a set that differs only because one SKU records the Hub's `other`, which
`signal_routing.yaml` treats as an abstention rather than a license, so the set does not differ at
all.

## A declared artifact is a measurement identity

The `github`, `pypi`, `npm`, `crates`, `huggingface` and `arxiv` arrays on a product are not a
list of related links. `build/adoption_measurements.py:select_route` picks the
highest-precedence declared artifact and bands adoption from it, and `signal_routing.yaml`
routes the license and weights dimensions by artifact kind. So declaring an artifact asserts
**this thing's numbers are this product's numbers**, and getting it wrong produces a score that
is internally consistent, passes every gate, and is false.

Nothing checks this. Uniqueness, ladder replay, digest and delta checks all verify that the
recorded values reproduce the recorded score; none can verify that the artifact belongs to the
product. That makes it the one identity question a reviewer has to settle by reading, and the
three shapes below are how it has actually gone wrong.

### Homepage is evidence, not identity

`homepage` is on the artifact-kind list, but it is not a measurement identity like the others -
nothing bands adoption or routes license/weights off it. It is corroborating evidence: mainly
who owns a product, sometimes that two records are the same thing when other evidence already
points that way. The artifact id is the full canonical URL (host and path; see
`build/identity.py`'s `canonical("homepage", ...)`), not the bare domain, because one company's
domain routinely hosts several distinct products at different paths - `acme.com/widgets` and
`acme.com/gadgets` are two products, not a collision. A shared `homepage_domain` alone must never
establish equivalence between two candidates or suppress a second one from being proposed; it is
a fact to weigh alongside the rest, never a verdict by itself.

### An open satellite around a closed core

A vendor ships an open repository *for* a closed product: a recipe library, a client, a
frontend. Declaring it lets an externally-open artifact lift a closed product's openness score.

`thinking-machines-lab/tinker-cookbook` is Apache-2.0 and is the training-loop library for
Tinker, a closed managed API scored openness 1; it is recorded as `existing_product` in the
ledger with an explicit note that it must not be declared as `tinker`'s artifact.
`NVIDIA/cudnn-frontend` is Apache-2.0 and wraps a closed binary. Its stars and downloads are
likewise not the core product's adoption.

### A package whose name matches and whose project does not

Registry names collide, and the collision is usually silent — the package exists, installs, and
reports downloads for something else entirely. It is common enough to expect in any batch of
candidates: PyPI `miles` is version 0.1 with no summary and no project URL and is not
`radixark/miles`; `privategpt` belongs to `vietanhdev/pautobot`; `pgpt` to
`hackedbyagirl/programengineergpt`; npm `airi` is a 0.0.1 stub with no repository field. The
check is cheap and mandatory: does the package's `project_urls` or `home_page` point back at the
repository being declared?

### A real binding whose usage is not the head product's usage

Here the artifact genuinely relates to the product and still measures the wrong population. A
third-party language binding, a client SDK for a server, a platform wrapper: its downloads count
its own users, not the product's.

`abetlen/llama-cpp-python` and `software-mansion/react-native-executorch` are undeclared for
this reason and kept as ledger entries instead. The shape is easy to re-introduce while reading
quickly: a batch re-banding several records off packages that are all clients will often be
overwriting notes that already said so.

### Discovery may be automated; promotion may not

Candidate association scales: a sweep can propose repo, package, model and dataset links for
thousands of artifacts. Verifying that an association is a *measurement* identity does not
scale, because it is a judgment about what a number means.

So automation over this step should optimize for surfacing evidence and contradictions — a
package whose backlink is missing, a license that disagrees between two artifacts of one
product, a download count wildly out of step with a star count — and never for declaring the
artifact. An identity edge stays provisional until a person has read it.

### Rulings are typed by relation

The resolution ledger (`sources/resolution_ledger.yaml`) is not only about GitHub repositories,
and not only about whether a candidate is a new product. Every entry names an artifact - `repo`,
or `artifact: {kind, id}` for a Hugging Face model or dataset, a PyPI, npm or crates package, an
arXiv paper, or a homepage - and answers one typed question, its `relation`:

- **`product_equivalence`** - is this artifact a new product, or does it already belong to one?
  Verdicts: `existing_product`, `sku_of`, `excluded_boundary`, `excluded_maintenance`,
  `unresolved`. It is the default relation: `relation` may be omitted, and absent reads as
  `product_equivalence`.
- **`product_membership`** - does this artifact's measurement belong to `resolves_to`'s adoption
  number? Verdicts: `member_of`, `not_member_of`. A `resolves_to` is required.

A ruling answers only its own relation. `not_member_of` on `elasticsearch-py`'s PyPI package
says its downloads are not `elasticsearch`'s adoption - it says nothing about whether
`elasticsearch-py` is itself a new product, which is a separate question a person may still have
to rule on. The schema at `docs/schemas/resolution_ledger.schema.json` is normative for the
shape; `build/resolution.py` is the reader.

Membership is a relation between an artifact and a *product*, not a fact about the artifact
alone, so `resolves_to` is part of the ledger key for `product_membership` rulings - one PyPI
package may legitimately be `member_of` one product's measurement and `not_member_of` another's.
`product_equivalence` has no such second axis: an artifact either is a new product or belongs to
exactly one, so its key stays `(artifact, relation)`.

**Why the ledger exists.** A discovery sweep resolves a repository by hand — "this is the spec
repo of a product already carried", "this is a vendor's MCP surface, not a product", "this is
authored content, not software" — and records the reasoning in a pull request. Left there, the
decision sits nowhere a machine can read it, and the next bulk run re-derives the same candidate
from the same pool, finds no artifact that matches, and recreates it. `a2aproject/A2A` is the
sharpest case: it resolves to `agent2agent-protocol`, but `agent2agent-protocol` declares no
`github` artifact, so repo-level dedup cannot see the resolution and nothing else in the repo
can either.

**Verdicts**, for `product_equivalence`:

| verdict | meaning |
|---|---|
| `existing_product` | the artifact belongs to a product already in the corpus |
| `sku_of` | a surface or edition of a product, not a product of its own |
| `excluded_boundary` | out of scope for the map, with the boundary named |
| `excluded_maintenance` | archived, or absent from its host (deleted or made private); a recency window alone is not grounds (R-2026-12-21-d) |
| `unresolved` | identity genuinely undecided; needs a person, not a rerun |

and for `product_membership`: `member_of` (this artifact's measurement belongs to
`resolves_to`) and `not_member_of` (it does not, though it may look related).

A product in the corpus is a head product or a registry (tail) row: `existing_product` may name
either. Promotion changes a product's tier, not its identity, so an artifact settled onto a
registry row stays settled when that row is promoted, and is not recorded `unresolved` while it
waits.

**Consult it before proposing, and never silently overturn it.** A bulk run must consult the
ledger before proposing a product. `build/validate.py` enforces the half that can be enforced:
no product may declare an artifact the ledger resolves elsewhere, under the same relation.
Entries are appended by later sweeps; a verdict is changed only deliberately, by a person, with
`decided_in` updated.

## Organizations

Organizations carry aliases for the same reason and under the same rule. The ones that exist are
consolidations rather than renames: `google-deepmind` into `google`, `alibaba` into
`alibaba-cloud`. `org_slug` is emitted into the payload and joined in the registry, so a rename
with no forwarding address breaks a join rather than a link.

### Publisher and owner are different facts

A row's organization is the account that publishes it: the Hugging Face or GitHub account the
artifacts live under. Institutional ownership is a separate fact, and it stays unknown until a
paper, an about page or the account's own profile ties the account to the institution
(R-2026-11-18-u). An organization created for a publishing account records `type: unknown` and
says in its comments that the institution is not verified, so a later pass can attach the owner
with a citation rather than having to unpick a guess.

### Handles are ownership evidence, not adoption evidence

`sources/org_handles.yaml` (`registry.org_handles` when published) records which platform
accounts and domains an organization publishes under — `github`, `huggingface`, `homepage_domain`
— one row per `{org, platform, handle}`. It lives outside `sources/organizations/*.yaml`
deliberately: an organization's own file is a declaration and folds into
`declaration_version_id`, but who owns which account is evidence established independently of
that declaration, revisable without re-keying it. `build/declaration_version.py` classifies
`org_handles.yaml` as a non-declaration input for the same reason `resolution_ledger.yaml` is one
— see there for the ruling.

Seeded from what each org file already declares: the account segment of an *org-level*
`github[].url` (a repo-level URL such as `github.com/keirp/OpenWebMath` is parsed too, but
recorded with a `note` flagging the weaker provenance, since the owner segment of a repo URL is
still a real account); the domain of `homepage`, except on a known multi-tenant host
(`github.com`, `huggingface.co`, …) where a bare hostname identifies no single org; and
`handles.huggingface` only where a `homepage` is itself a `huggingface.co/<account>` URL, never
invented. A `github.com/<account>` homepage is read the same way — it is exactly the
`huggingface.co/<account>` case, one platform over.

A handle is never joined for scores: it says who owns an account, not how much that account is
used, and a download or star count still has to come from the artifact-level signal tables. One
`(platform, handle)` pair belongs to one organization; `build/validate.py` enforces that as a hard
error, folded the same way any other identity comparison is (case-insensitive, and a leading
`www.` stripped for a domain). Where two org files genuinely share an account or domain —
`ai2` / `allen-institute-for-ai`, `mistral-ai` / `mistral-ai-api`, `princeton-nlp` /
`princeton-nlp-openai` — the handle is assigned to the public or canonical org, and the row's
`note` names the sibling; the sibling org file is untouched.

A handle is also the graph's only route from an artifact to an org, and each route runs from one
artifact kind to one handle platform. So `build/identity_eval.py` measures `org` recall against
**recoverable** truth, decided per `(artifact, org)` pair rather than per org: a `github:owner/repo`
pair needs a `github` handle folding to `owner`; a `huggingface_model` or `huggingface_dataset` pair
needs a `huggingface` handle equal to the namespace; a `homepage` pair needs a `homepage_domain`
handle equal to the host or a parent domain of it (`acme.com` covers `docs.acme.com`). A `pypi`,
`npm`, `crates` or `arxiv` identifier names a package or a paper and never its publisher, so no
handle on any platform can bridge one and those pairs are excluded from recall entirely.

The point is that an unbridgeable pair is not a graph defect, and holding it against recall bounds
recall below 1 no matter how good the graph is. Precision truth is unaffected — every emitted org
edge is still judged against the full truth set. The eval prints what was excluded and why:
`n_truth_unrecoverable` per relation, a per-artifact-kind breakdown of it (which is what separates
`pypi`, structurally unreachable, from a `github` artifact whose org simply declares no `github`
handle), and a `handle coverage` line per route — for each route, how many of the orgs that
actually own artifacts on it declare the handle it needs.

### Recall and coverage are two different questions

**Recall = does the resolver use the evidence we gave it. Coverage = have we given it enough
evidence.** Recoverable-pair recall reads 1.000 today, and that number says nothing about how much
of the corpus the graph can reach: recoverability is defined by the same handle route the graph
emits on, so a pair no handle bridges is never in the denominator. Read as coverage it is
meaningless; read as a regression check it is exactly right — a miss means the resolver failed to
use evidence already sitting in `sources/org_handles.yaml`.

So `org` recall is a **regression invariant**, not a floor:

| Relation | Precision | Recall | Kind of check |
|---|---|---|---|
| `equivalence` | ≥ 1.00 | ≥ 0.90 | floor, floor (waived while under the minimum truth count) |
| `membership_non_scoring` | ≥ 0.98 | ≥ 0.90 | floor, floor |
| `artifact_identity` | ≥ 0.99 | ≥ 0.95 | floor, floor (waived while under the minimum truth count) |
| `membership_scoring` | — | — | never automated, so never floored |
| `org` | ≥ 0.97 | ≥ 0.99 | precision **floor**, recall **invariant** |

Both exit 1, and both are waived below the 20-item minimum truth count. The difference is what a
failure means and therefore who fixes it: a floor miss is a graph quality problem, an invariant
miss is a resolver bug, and the eval's status column labels the `org` row `recall invariant` so the
two are never confused. `FLOORS["org"]`'s recall entry is `None` for the same reason — a coverage
floor is the wrong shape for that number.

The invariant is scored **only on a live `--from-warehouse` run**. A fixture is a snapshot of what
the warehouse emitted on the day it was taken, while truth is the corpus as it is today, so
declaring one product whose org already declares a matching handle drops the fixture's recall with
the resolver behaving perfectly. On a `--edges` run the row reads `recall invariant not evaluated
(fixture)` and the run cannot fail on it. Precision floors are graded in both modes: a wrong edge
stays wrong however old the snapshot is, which is exactly what a floor asks.

Coverage is measured separately, per route, and carries **no target floor** — a floor set before
the `huggingface` route's handles have been reviewed would be a guess. What it carries instead is
a **baseline ratchet**:
`tests/fixtures/identity_coverage_baseline.json` pins today's `(orgs with a handle, orgs with
artifacts)` per route, and any run exits 1 if a route's live ratio falls below its pinned ratio.
Coverage can only go up. Read the pinned ratios from that file rather than from a copy here; the
routes and their denominators are:

| Route | Denominator |
|---|---|
| `github` | orgs owning a `github` artifact |
| `huggingface` | orgs owning a `huggingface_model` or `huggingface_dataset` artifact |
| `homepage_domain` | orgs owning a `homepage` artifact |

`uv run python -m build.identity_eval --write-coverage-baseline` re-pins the file from the corpus.
That is a deliberate act in its own commit — raising the ratchet because coverage genuinely rose,
or lowering it because a route's population genuinely shrank and the reason is written down. No
failing run ever rewrites its own baseline; a ratchet that did would ratchet nothing.

### Proposing handles

`build/propose_org_handles.py` proposes `huggingface` handles from the namespaces of already
declared `huggingface_model` / `huggingface_dataset` artifacts, since seeding a namespace as a
handle would be wrong the same way `TheBloke` or `bartowski` would be — a namespace can be a
mirror or republisher rather than the owning org. It groups each namespace by the org of the
products declared under it and proposes it only when that grouping is unambiguous: the namespace
maps to exactly one organization in the corpus, is not already declared for that or any other
organization, and is not one of the known mirror/aggregator accounts in `KNOWN_AGGREGATORS`. A
namespace that maps to more than one organization — in the corpus itself, or against an
already-declared handle — is listed as a conflict instead of guessed at.

The output is a markdown checklist plus a fenced YAML block of ready-to-paste entries, run
through review once as a GitHub issue rather than seeded silently. Ticking a box and pasting the
matching entry into `sources/org_handles.yaml` in a PR is what persists a handle; an unticked
proposal is simply not adopted, and a proposal a reviewer held is proposed again on the next run,
because nothing records a "reviewed, not adopted" disposition yet. `--check-graph` cross-checks
each proposal against `currentai.identity.org_edges`, marking one "graph agrees" when the deployed
identity graph already infers the same `(namespace, org)` pair at confidence ≥0.8 via its own
`hf_namespace` method — corroboration, not a substitute for the human tick.

**The one exception to the tick is the weekly digest's auto-adopt rule.** A ranked digest item at
confidence 1.0 whose name agrees *and* whose graph agrees is adopted by `build/identity_adopt.py`
without a human tick; the threshold is exact, so a confidence that merely
rounds to 1.0 is held, and everything below 1.0, and any 1.0 item that fails either test, stays a
review item. For an `org` item, name agreement means the account handle agrees with
the org slug or a handle the org already declares (the same `name_agrees` test the proposer's
checklist column uses), and graph agreement means the graph's own `org_handles: <org> …` evidence
names that org. For an `equivalence` or `membership` item, name agreement means the artifact's name
segment equals the product slug, and graph agreement means the 1.0 rests on an authoritative method
(`resolution_ledger` or `declared`) rather than on arithmetic alone. An adopted entry is appended to
the file that records its relation with `decided_in` naming the digest issue and a `note` starting
with `digest auto-adopt (confidence 1.0):`; a bot opens the pull request and a person merges it.
Reruns within one week land on the same `digest-adopt/<week>` branch and update its open pull
request rather than opening a second one.
`build/identity_eval.py` excludes entries carrying that prefix from truth, so the graph is never
scored against rulings it wrote itself.

### Model families bridge a release name to a tier-level slug

Vendors ship version-numbered releases under one product line — `grok-3`, `grok-4` — but the map
scores the tier-level slug a vendor sells (`grok`), not each release (see "How far to collapse:
what the vendor sells" above). `sources/model_families.yaml` records the bridge: a lowercase
glob `pattern` (`grok-*`, always the product slug plus `-*`) that matches a release name, the
`product` slug it resolves to, and `decided_in`, the pull request where a person ruled it. Each
family is one human ruling, not a mechanical inference — a discovery sweep can propose a match,
but a bridge is only real once it is in this file. `build/validate.py` rejects two families
naming the same `pattern` with different products, and requires `pattern` to equal
`<product>-*` exactly. `registry.model_families` is the published form; it is identity evidence,
not a scoring declaration, so it changes no product's `openness`, `adoption` or `capability` and
is excluded from `declaration_version_id`'s digest (`build/declaration_version.py`).

A mechanical derivation — every `type: model` product whose `aliases` already carry a
version-token variant of its own slug — is a candidate list, not a ruling. Every family in the
file was reviewed and confirmed by a person before merge, which is what `decided_in` records for
each, and an addition follows the same path: proposed, then confirmed in the pull request that
adds it.

**Overlapping patterns: the longest match wins.** Two families can legitimately overlap —
`deepseek-*` → `deepseek` and `deepseek-coder-*` → `deepseek-coder` are both real, because
`deepseek-coder` is its own tier-level slug, not a release of `deepseek` — and a release name
like `deepseek-coder-v2-instruct` matches both patterns. When that happens, **the longest
matching pattern wins**: a consumer resolving a release name must try every pattern and keep the
one with the most characters, never the first one it happens to read. `build/validate.py` flags
this shape as a warning (not an error, since it is a legitimate case) whenever one family's
pattern is a literal prefix of another's and the two name different products.

## Country, steward and languages

Three optional attributes say who and where a product comes from, as controlled fields a
question can be cut by rather than facts to be read out of prose. They are identity attributes
like an org's `type`: descriptive, carried into the payload and the registry, and **read by no
score, tier, stage or gate**. A product's openness does not change because its steward is a
foundation or its dataset is in Swahili.

| Attribute | Lives on | Value | Means |
|---|---|---|---|
| `country` | an organization | ISO 3166-1 alpha-2, upper case (`US`, `GB`, `TW`) | where the org is headquartered or legally seated |
| `steward` | a product | an org slug | the body that governs the product, when that is not the owning org |
| `languages` | a `type: dataset` product | sorted ISO 639-3 codes (`amh`, `hau`, `quz`) | the languages the dataset's content is in |

### Country

The seat of the org's headquarters or legal entity. A university lab takes its university's
country; a subsidiary recorded as its own org takes its own seat; a foundation takes its legal
seat. The United Kingdom is `GB`; `UK`, `EU` and Kosovo's `XK` are not ISO 3166-1 codes and are
refused. The evidence is a page that states the location, the org's own about, contact, imprint
or terms page first and a company or charity register next; Wikipedia only when nothing primary
exists.

**Unset means unrecorded, never domestic.** A reader must not infer a country from a homepage's
top-level domain or from the language of a README. Three kinds of org are left unset on purpose:
an individual (`type: individual`), because a person's location is personal data and the map's
question is about institutions (`build/validate.py` refuses a country on one); a community with no legal entity or an intergovernmental body,
which has no single seat; and an org whose seat cannot be established from a primary page, where
a guess is worse than a gap. A new org sets `country` when it is an institution.

Because unset is sometimes right, neither the schema nor `build/validate.py` can tell a deliberate
gap from a forgotten one. The ledgers can: a row with `country: null` or a low confidence records
why a field stays unset. `tests/test_org_country.py` fails any `company`, `lab`, `foundation` or
`government` org that has neither a `country` nor a row in a ledger under
`docs/sweeps/*/countries/`. All three workflows that create an org (`add-product`,
`promote-category`, `discover-candidates`) carry the step.

### Steward

Set `steward` only when governance has moved away from the owner: a project donated to a
foundation, a standard whose maintainers now sit in a consortium. The owning org stays the one
whose roster lists the product, because it is who built or ships it. A product the owner still
governs carries no `steward`, and `build/validate.py` refuses one equal to the owning org rather
than store the same fact twice. These attributes replaced the `governance` clause that openness
components once recorded under `context`; a record carrying it fails `build/check_components.py`.

The value is the slug of an org file, and everything else about the steward (its `type`, its
`country`) is read from that record and never copied onto the product. A body that only stewards
is recorded as an org with an empty `products` roster. The payload carries the slug, and its
`organizations` block lists every steward of a published product alongside the orgs that own
one, so the slug always resolves: `build/check_payload.py` fails a steward with no entry there,
and the Neon `products.steward` column is a foreign key to `organizations`.

A steward names a body, so it cannot say "a community maintains this". A project that left its
founder for an informal maintainer group with no legal entity or host (verl, which ByteDance Seed
started and a community now maintains) carries no `steward`, and the product's prose is where
that history lives. This is a deliberate limit of the field, not a gap in the backfill: an org
record for "the community" would have no type, country or homepage to resolve to.

### Languages

`languages` is valid on datasets only; a model or a piece of software has no content language in
this sense and `build/validate.py` rejects the field there. Codes are ISO 639-3 of scope
individual (`I`) or macrolanguage (`M`). The special codes (`mul`, `und`, `zxx`, `mis`) are
refused because they say "several", "unknown" or "none" rather than naming a language, and so
are two-letter ISO 639-1 codes, because a corpus that mixed `en` and `eng` would count one
language twice. The list is sorted so the same set never has two spellings. A suite lists the
union of its members' languages.

It is required on every product in a category named in `LANGUAGES_REQUIRED_CATEGORIES`
(`build/validate.py`) and optional on other datasets, where it is set whenever the dataset card
or paper names its languages. Absent means not recorded, never monolingual English. In a product
file it is written as a wrapped flow sequence (`languages: [amh, hau, ...]`, wrapped at the
product file width), because a multilingual corpus can list more codes than a line-per-item
block would keep readable.

`languages` says which languages, not how much of each. How many items an evaluation set holds per
language, task, component and split, and how they were made, is capability evidence, recorded as
`capability.language_coverage` on the score file, because the depth ladder reads it; so is
`capability.pivot_languages`, the listed languages the set was not built for. Their codes must be
ones `languages` lists. [`capability.md`](capability.md#per-language-coverage) is normative.

### Code lists, and who writes the fields

The schemas check only the shape of a code. The allowed sets are two files, read through
`build/vocabulary.py` (`country_codes`, `language_codes`) by both `build/validate.py` and
`build/apply_attributes.py`, so the gate and the writer cannot disagree about a code:

- `sources/snapshots/iso-3166-1.tsv`, a frozen snapshot of ISO 3166-1. A new country code enters
  by replacing the file in a reviewed change.
- `sources/snapshots/language-codes.tsv`, the ISO 639-3 codes the map's records use and no others.
  SIL's terms do not let this repository redistribute the code set, so the full code tables live
  only on Artio, inside `currentai.language_representation.classification` (R-2026-11-11-p). A
  code new to the map fails validation until `uv run python -m build.language_codes --sync`
  confirms it has a row in that table and adds it; the sync needs an OSO API key. A code with no
  row is not an ISO 639-3 code of scope individual or macrolanguage, and the sync refuses it.
  `--prune` drops a code no record uses any more, and a test fails until it is dropped.

An editor sets one of these by hand in the same PR that adds the org or product. A bulk pass
records its findings as a JSONL ledger (`docs/sweeps/2026-09-30-identity-attributes/README.md`
has the row format) and applies it with `uv run python -m build.apply_attributes --kind
country|languages|steward --ledger PATH`, which is a dry run until `--write` is given. It skips
a row with no value, no evidence URL or low confidence, refuses a value outside the vocabulary,
and replaces an existing value only with `--overwrite`. Every edit goes through
`build/components.py`, so a file keeps its hand-wrapped prose.

The payload carries `steward` and `languages` on a product row only where declared, and an
org's `country` in the `organizations` block. Payload contract 2 is the change of that field
from free text to a code; a consumer that reads contract 1 must ship support for it first. The
registry's `products` table carries `steward`
and `languages` (the codes joined by a comma), and `organizations` carries `country`.

## Suites and their members

A suite is a dataset that bundles other datasets: an evaluation suite grouping task sets, or a
loader hub shipping corpora. Where a bundled dataset is published on its own and has its own
row, that row names its suites in `lineage.part_of`. A hypothetical member row:

```yaml
name: nusax
type: dataset
lineage:
  part_of:
  - seacrowd
```

The relationship is many-to-many. A dataset in two suites lists both, and a suite's members are
every product that names it. The edge is written on the member only, and the suite carries no
list of its members, so membership has one owner and nothing has to be reconciled across two
files (the unmirrored `trains` and `derived_from` edges show what happens otherwise).

`part_of` sits in the `lineage` block beside `derived_from`, `curated_with` and `trains`, and
reaches the same places: the payload (resolved to display names, rendered as "Part of"), the
registry's `product_lineage` table and the Neon `lineage_relation` enum. Unlike those three it is
not free text. `build/validate.py` holds it to four rules:

- **Every entry names another product in `sources/products/`.** Not an alias and not a free-text
  name, because a group is built from rows on the map.
- **Member and suite are both `type: dataset`.** The ruling that introduced the relation
  (R-2026-10-30-e) concerned evaluation suites and their member sets. Using it for a software
  SDK and the protocol it implements would lower stages in categories that ruling did not
  consider, so widening it to other types needs a ruling of its own.
- **No product names itself.**
- **The edges form no cycle.** A suite inside a suite is allowed. A loop names no suite.

Category is deliberately unconstrained. A member may sit in a different category from its suite.
The evaluation sets inside a loader hub that is filed with corpora are one example. Groups form
within a category, so such an edge groups nothing in either category.

The edge is descriptive everywhere except the stage count, where a suite and its members count
once. That rule, and what it leaves untouched (every row's own scores, tier and visibility), is in
[`gap-analysis.md`](gap-analysis.md#counting-rule-a-suite-and-its-members-count-once).

**Importing is not membership.** A suite that imports another dataset's items, as SEA-HELM imports
IndicQA's and IndicSentiment's Tamil questions, does not make that dataset its member: the import
is recorded in the suite's coverage and lineage, and the imported dataset gets no `part_of` edge
to the importer (R-2026-11-18-t). Membership needs the suite to publish the member as one of its
own parts. A dataset a hub or suite carries that is also published under its own publisher, with
its own release, card or paper, gets a row of its own when that independent release meets the
product identity criteria above (R-2026-11-18-r); the hub's loader alone is not that release.
Joining a frozen roster still takes a named membership ruling per suite (R-2026-11-18-a, -d, -e).

## Where the graph lives

The identity questions this guide describes in prose are also computed as a graph on the OSO
platform, in the `currentai.identity` dataset. These models, all deployed:

| Table | What one row is |
|---|---|
| `artifact_nodes` | a folded artifact, with every declared spelling that folds onto it |
| `candidates` | an undeclared pool artifact worth reviewing |
| `artifact_identity_edges` | two declared spellings that are the same artifact |
| `membership_edges` | an artifact belongs to a product |
| `equivalence_edges` | a candidate is the same product as a declared one |
| `org_edges` | a candidate belongs to an organization |
| `digest` | a reviewable claim, ranked for the weekly sweep |

The pool feeds `signal_hfhub.model_universe`, `signal_openrouter.models` and
`signal_goodailist.repo_catalog` supply the undeclared candidates. All of these tables are
platform-owned: the repo keeps read-only mirrors under `warehouse/models/identity/` and
`warehouse/models/signal_{hfhub,openrouter,goodailist}/`, each recorded as a dependency contract
in `warehouse/dependencies.yaml` with a `mirror:` block pinning the model id, revision and file
hash (ADR-003). They are not governed assets — nothing deploys from the mirror copies, and editing
one changes nothing.

Two repo-side readers grade the deployed graph. `build/identity_eval.py` replays the four edge
tables against prior human decisions; `build/identity_digest.py` renders `identity.digest` into the
weekly review digest, and, through `build/identity_adopt.py`, writes the confirm-direction entry
for any ranked item at confidence 1.0 whose name and graph agree (see "Proposing handles" for the
two tests) into `sources/resolution_ledger.yaml` or `sources/org_handles.yaml`, listing it in the
digest's own "Auto-adopted" section rather than as a review item. Because a 1.0 equivalence rests
on a ledger ruling, the adopt leg checks the destination first: an item the file already answers
the same way is reported as already recorded and nothing is written, and one it answers differently
is held for review, never overturned. The digest model drops every equivalence proposal for an
artifact the ledger already assigns to a different product that still exists (a head product or
a tail row), before ranking and the 25-item cap, so the freed slot goes to the next item.
`build/identity_digest.py` applies the same rule again before the adopt leg and the renderer see
the rows, as a safety net. An artifact belongs to one product, and a heuristic that reaches another is not new
evidence against the ruling. An equivalence ruling whose product is not in the corpus is not
dropped, so a proposal against it can still be held.
Both readers are audit roots, which is what puts the dataset inside the repo's governed
dependency closure.

The eval's truth is every declaration, both tiers. A `sources/registry/*.yaml` tail row states that
an artifact is a product's and names the org that owns it, which is the same kind of decision a
head product file records — so tail rows carry membership truth, `org` truth, and any fold-collapse
pairs they form, read through `build/serialize_registry.py`'s own `tail_product_rows` so the eval
and `registry.tail_products` cannot disagree about which fields are artifacts. Each truth item
keeps the tier that declared it and the eval reports the head/tail split per relation. This is also
what gives `membership_non_scoring` a floor at all: `homepage` is the only artifact kind with no
adoption route, no head product declares one, and the tail rows that do are what put
`membership_non_scoring` over the minimum truth count its floor needs to mean anything. That
relation's truth set is therefore small enough that one edge decides whether it clears the
floor, so its failures need reading twice — a tail homepage edit is emitted from the last published
`registry.tail_products` until the weekly publish lands, and the same edit staleness-fails the
committed pass fixture. `build/identity_eval.py`'s module docstring carries both readings, and the
eval prints them next to the failing row.

## Related

- `docs/reference/evidence-and-freshness.md` — how a score earns `last_verified`, and the gates
- `docs/reference/openness.md` — the ladders, and the multi-SKU rule the rubric applies
- `docs/reference/product-copy.md` — the prose fields, and why a curation rationale is not a
  description
- `docs/schemas/product.schema.json` — `aliases`, `version_in_identity`, `end_of_life`, `steward`,
  `languages` and `lineage.part_of`
- `docs/reference/adoption.md` — the instruments a declared artifact routes to, and the
  precedence order `select_route` applies
- `sources/resolution_ledger.yaml` — where a rejected or reassigned identity is recorded, so
  the next sweep can read the decision
- `docs/schemas/score.schema.json` — `openness.governing_release`
- `sources/org_handles.yaml`, `docs/schemas/org_handles.schema.json` — which accounts and
  domains an organization publishes under
- `sources/model_families.yaml`, `docs/schemas/model_families.schema.json` — which release
  patterns bridge to which tier-level product
