# Openness Spectrum Guide

How openness is scored, why the raw score isn't comparable across categories, and
which field to use when you want to place a product on an openness spectrum.

> This is the data-consumer / query reference. For the reader-facing methodology
> narrative published in the notebook, see [`docs/methodology.md`](../methodology.md).
> Keep the two consistent when the openness model changes.

## TL;DR

- **`openness.class` is the cross-category normalizer.** Use it to position a product
  on a spectrum.
- **`openness.score` (0–5) is NOT comparable across categories.** It's a within-type
  grade. Treat it as a detail, not a spectrum coordinate.
- A machine-readable mapping lives in [`docs/openness-class-map.json`](../openness-class-map.json).
  It is derived from `build/render.py` (the published notebook), so reusing it keeps any
  new visualization consistent with the live map.

## The two openness fields

Each `sources/scores/<slug>.yaml` carries two separate, analyst-assigned openness fields:

| Field | Type | What it is |
|-------|------|------------|
| `openness.class` | categorical | An OSI / Model Openness Framework (MOF) label. In use today, by frequency: `open_source`, `closed`, `open`, `open_weights`, `open_core`, `source_available`, `documented`, `gated`, `restricted`, `open_toolchain`, `open_hardware`. [`openness-class-map.json`](../openness-class-map.json) is the authoritative list. |
| `openness.score` | integer 0–5 | A graded openness score with a `components` breakdown (models: `weights / data / code / checkpoints / license`; software: OSI-class license tests; datasets: access / license / documentation). |

Every non-null value needs a primary `sources:` entry. Both are analyst judgments against
MOF/OSI, which is why `components` and `note` read as editorial prose.

**A deterministic formula covers most of the map.** Every category declares a
`scoring_recipe` that names an ordered rule list over dimension values, and
`build/check_rubric.py` replays it against each product's recorded `components` to check that
the recorded score is the one the rules produce. Most recipes `extend` a shared ladder in
[`methods/gap_map_v1/rubrics/`](../../methods/gap_map_v1/rubrics/) rather than restating one: `software.yaml` covers
the software categories directly plus the software half of `safeguards`, `model.yaml` the fine-tuned and guardrail models. A category holding more
than one kind of product maps `extends` per product type.

Three caveats, because "a formula exists" is easy to over-read:

- **A recipe covers a category, not every product in it.** Every category declares one, and a
  small number of products are declared in a `deferred:` block, meaning the category has said the
  ladder does not decide them. Those scores remain editorial. `check_recipe` prints the
  per-category split and fails if a product abstains without being declared — read its output for
  the current figure rather than trusting a number typed here.
- **A recipe reproducing a score does not validate it.** It shows the rules describe how the
  category was scored. The document-grade evidence the checker reads was parsed out of the
  same files the scores live in, so agreement is a fidelity check on the formula, not on the
  facts.
- **A category can hold products back.** `scoring_recipe.deferred` lists products the rules do
  not decide, and every entry carries the reason in a `because:` string. Two reasons account for
  almost all of them: a license the ladder's tier list does not name, and a dimension not recorded
  in a form the ladder can read. Both are rubric changes rather than per-product fixes, which is
  why a deferral can be the right long-lived answer. Deferred products publish no openness
  evidence to the warehouse. `uv run python -m build.check_recipe` prints the live split.

So openness is part computed and part editorial, and which one you are looking at depends on
the category and the product. `docs/reference/evidence-and-freshness.md` tracks the work to close that gap.

## Why the raw score is not comparable across categories

The 0–5 score is graded relative to what's achievable *within a product type*, so the same
number means different things in different categories. A quick cross-tab of `score | class`
across all score files shows the overlap:

| score | classes that appear at this score |
|-------|-----------------------------------|
| 5 | `open_source`, `open`, `open_hardware` |
| 4 | `open_core`, `open_weights`, `open`, `open_toolchain` |
| 3 | `open_weights`, `open`, `source_available`, `documented`, `gated` |
| 2 | `restricted`, `source_available`, `gated` |
| 1 | `closed` |
| 0 | `closed` |

Regenerated 2026-09-20; it is a few lines over `sources/scores/*.yaml`, so regenerate it rather
than trusting it. What holds the overlap down is the producible-pair check, which rejects a
score/class pair no rule in any recipe can emit — see
`docs/reference/evidence-and-freshness.md`.

A pretrained model at **2** is genuinely restricted/gated, because the model gradient is
compressed (open weights typically land around 3, and you only reach 5 with a fully open
pipeline like Pythia or OLMo). A deployment tool at **2** sits somewhere else entirely.
**Don't compare the numbers directly across categories.**

## The normalization (use this for a spectrum)

`build/render.py` already collapses the model / software / dataset class vocabularies onto
one gradient and into a three-bucket verdict. Both are captured in
[`openness-class-map.json`](../openness-class-map.json).

**Class → 0–5 gradient** (`OPEN` dict in `render.py`) — the normalized, cross-category
spectrum coordinate:

| class | label | gradient |
|-------|-------|----------|
| `open_source` | Open source | 5 |
| `open` | Open data | 5 |
| `open_core` | Open core | 4 |
| `open_weights` | Open weights | 3 |
| `source_available` | Source available | 2 |
| `restricted` | Restricted | 2 |
| `gated` | Gated | 2 |
| `closed` | Closed | 1 |
| `open_hardware` | Open hardware | 5 |
| `open_toolchain` | Open toolchain | 3 |
| `documented` | Documented | 2 |

The last three are the **hardware** openness vocabulary (product `type: hardware`):
open schematics + toolchain = `open_hardware`; proprietary silicon but open SDK/datasheets +
retail-available = `open_toolchain`; datasheets public but proprietary design / firmware blobs =
`documented`; NDA/private-sale = `restricted` (shared with the model vocabulary).

**Class → three-bucket verdict** (`vbucket()` in `render.py`) — the coarse spectrum:

- **open** = `open_source` / `open` / `open_core` / `open_hardware`
- **open-ish** = `open_weights` / `source_available` / `gated` / `open_toolchain`
- **closed** = `restricted` / `closed` / `documented`

## The license scale

One scale across every product type. It is a **cap on the score, not the score**: the license
sets the ceiling, and the artifact dimensions decide where below it a product lands. Every
ladder checks `weights: closed` or `source: closed` before any license rung, so an OSI license
on something nobody can run is still a 1.

| cap | test | tier names |
|---|---|---|
| **5** | OSI-approved, or open by the Open Definition for data | `osi`, `open_data` |
| **4** | not OSI-approved, but no cap on who may use it or at what scale — attribution, naming, or an acceptable-use policy on conduct | `permissive_non_osi` |
| **3** | commercial use permitted but bounded — a MAU ceiling, a revenue ceiling, a territorial exclusion; for data, also a purpose bound that bars one class of use | `use_bounded` |
| **2** | commercial use prohibited or reserved to the vendor, though source or weights are published; or published with no license stated at all | `commercial_forbidden`, `competition_restricted`, `noncommercial`, `no_derivatives`, `unstated` |
| **1** | closed or private: nothing published to license, or the license reserves it outright | `proprietary` |

**The 3/2 boundary asks one question: does the license permit commercial use at all?** That is
what separates Meta's 700M-MAU clause and AI21's $50M-revenue clause — which bind almost
nobody — from CC-BY-NC and Mistral's Non-Production License, which bind everyone. It is also
where MOF draws its own line: Class III, its entry point, requires components usable
"including for commercial and educational purposes".

**Published but unlicensed is a 2, not a 1.** There is no grant to rely on, so it is not open,
but the files are out, and 1 is kept for what is genuinely closed or private. The dataset
ladder's `unstated` rung applies it, and the software, model and pretrained ladders each have
an `unstated` tier too. The corpus records the case as `none-declared`: a repository
with no LICENSE file and no manifest license field (ezkl, pytorch-hub), or a model card with no
license in its metadata (nanonets-ocr).

**A revenue- or usage-bound community license is a 3, whatever the threshold.** The Stability AI
Community License binds above USD 1M in annual revenue, LFM Open above USD 10M, Meta's Llama
licenses above 700M monthly users. The threshold changes how many users meet the bound, and it
does not change the answer to the 3/2 question, which is whether commercial use is available at
all.

**A territorial exclusion caps a license at 3.** The Tencent Hunyuan Community License leaves
out the EU, the UK and South Korea, and the MiniMax H3 Community License leaves out those and
the USA as well. Inside the territories they grant, commercial use is permitted, so neither
reaches 2. Excluding whole territories is a bound on who may use the artifact, though, so
neither can sit higher than `use_bounded`, however permissive the rest of the license is.

**Software gets a `noncommercial` tier.** Published source under a license that forbids
commercial use, or limits use to evaluation or research, caps at 2 on the software ladder, as it
already did on the model and dataset ladders. It sits below `competition_restricted`, which
forbids one class of use, because it forbids all of them. In practice a product lands here
through a bundled part (content-seal's CC-BY-NC watermarking members, maniskill's CC-BY-NC
assets, insightface's model packs), under the rule in "A bundled part governs only when the
product needs it".

**No-derivatives data is a 2, a deliberate exception to the scale's letter.** CC-BY-ND allows
commercial use and caps nobody, which by the table above would make it a 4. For a corpus the
derivative is usually the point: a model trained on the data is arguably a derivative, so
no-derivatives blocks the main reason anyone wants it. The exception is the dataset ladder's
`no_derivatives` tier; the model and software ladders do not make it.

**Restricting by who the user is does not by itself forbid commerce.** A license that is free for
some users and charges others (Esethu) permits commercial use, bounded, so it sits at 3 in
`use_bounded`.

**On data, a purpose bound is a 3 too.** The dataset ladder's `use_bounded` covers a bound on what
the data may be used for as well as a bound on who may use it. The case is
`multipl-e`: its repository license, `BSD-3-Clause-with-ML-Restriction`, is BSD-3 plus a clause
barring use of the contents "as training data for any machine learning model". Commercial use
stands, so the license does not reach 2, and a field-of-use ban fails the Open Definition, so it
cannot stay in the open bucket either. The repository license governs over the Hub copy's MIT
tag, the repository-governs ruling applied to a distribution point that states a conflicting
license rather than none. It is not `no_derivatives`, whose reasoning is about training corpora:
a no-training clause on a benchmark protects the benchmark's own purpose rather than blocking the
reason anyone uses it.

The tier names still differ per ladder, because a corpus and a codebase carry different
license families. The **caps** are what is universal.

### License slug and name aliases

A license only caps the score if it resolves to a tier, and two different sources of naming
drift keep it from resolving on its own.

**Hugging Face publishes a license slug, not the name a rubric's tier examples use.** Without a
mapping, `gemma` and `llama3.1` match no tier and the signal reads as absent while the license is
in fact present and use-restricting — the direction of error that overstates openness. A
meaningful share of base models depend on an alias to route their license at all. The mapping
(declared in `sources/signal_routing.yaml`'s `license.aliases.huggingface`) says only what a slug
is *called*; it deliberately does not say what tier it belongs to, which is each category's
`scoring_recipe`'s own judgment. A slug that aliases to a name absent from the category's tier
examples abstains, and that abstention is the signal to extend the rubric rather than to guess.

**The same problem recurs one layer over, in what a human typed into a `components` string.**
`sources/signal_routing.yaml`'s `license.aliases.recorded` canonicalizes a recorded name the way
the Hub table canonicalizes a published slug — again naming only, never a tier. Left unmapped,
these read as an absent license while the license is present and use-restricting, the same
overstatement direction. Porting the rubric to a second category surfaced several products whose
recorded license mapped to no tier, most of them nothing more than a spelling gap.
`Gemma-Terms-of-Use` is Google's published name; the alias resolves it to `Gemma-License`, the
repo's shorthand and the name the Hub alias already produces, so the two stay consistent with
each other.

### What the scale settles

One license family gets one cap wherever it appears. Without that, `Llama-3.1-Community` reads as
`3/open_weights` in one category and `2/restricted` in another, and `CC-BY-NC` caps one corpus at
2 while `CC-BY-NC-SA` leaves another at 5 — the same grant, two verdicts, decided by which
category happened to read it.

Two things worth knowing about the shape of it:

- **A full open recipe does not lift a capped license.** `tulu` releases its post-training
  data, code and RLVR recipe under Apache-2.0 and still scores 3, because the license rung
  fires ahead of the data and code rungs. The recipe is credited where it lives —
  `tulu-3-sft-mixture` is 4/open in `training_synthetic_datasets`, and the same recipe produces
  `olmo-3-instruct` at 5/open_source on an open base.
- **The dataset class vocabulary carries `restricted`** for this reason. It is otherwise the
  only product type with no word between `open` and `gated`, which is how a non-commercial corpus
  comes to sit in the `open` bucket.

### Creative Commons, vendor terms and other tier extensions

The license tiers in `methods/gap_map_v1/rubrics/pretrained.yaml` and `model.yaml` grow as new corpora and
vendor terms reach the map. Each addition is argued on the tiers' own test — does the license
cap who may use the artifact, or at what scale — not on the license family's reputation.

- **CC-BY-4.0 and CC-BY-SA-4.0** land in `permissive_non_osi`. OSI approves software licenses
  and has never approved a Creative Commons content license — CC-BY's own deed warns it is "not
  recommended for software" — so neither is `osi`. Attribution is all CC-BY asks; share-alike
  binds whoever redistributes rather than capping who may use the weights or at what scale,
  which is this tier's own test either way. `software.yaml` makes the same call for CC-BY-4.0 on
  code, for the same reason.
- **FAIR-Chemistry-License-v1** also lands in `permissive_non_osi`. It grants royalty-free
  commercial use and asks only for conduct — an acceptable-use policy — plus registration at the
  download gate. A gate is friction, not a cap on who may use the weights or at what scale, so
  this is the attribution tier and not `use_bounded`, which is reserved for a real ceiling.
- **OpenMDW-1.1**, the Linux Foundation's Open Model, Data and Weights License Agreement v1.1,
  lands in `permissive_non_osi`. Its body grants dealing in the model materials without
  restriction under copyright, patent, database and trade-secret rights, asks only that the
  agreement and origin notices travel with a redistribution, and disclaims any restriction on
  the outputs. Not OSI-approved, and no cap on who may use the weights or at what scale.
- **CC-BY-NC-4.0 and CC-BY-NC-SA-4.0** land in `commercial_forbidden`, alongside the unversioned
  `CC-BY-NC`: the NC clause answers this tier's one question — does the license permit
  commercial use at all — with no.
- **CreativeML-OpenRAIL++-M and Open-RAIL-M** land in `permissive_non_osi` with the rest of the
  OpenRAIL family: use-based restrictions only, no cap on commerce or scale.
  **OpenMDW-1.1** joins the model ladder's list, matching the pretrained ladder.
- **NVIDIA-Open-Model-Agreement** lands in `permissive_non_osi` beside the NVIDIA Open
  Model License. Its text, dated April 2, 2026, was read against the License: it states that
  works are commercially usable and derivatives may be distributed, and it restricts neither who
  may use the works nor at what scale. It is, if anything, looser, since it carries no guardrail
  termination clause.
- **Meta's DINOv3-License and SAM-License** land in `permissive_non_osi` on the model and
  pretrained ladders. They are one text under two names: a royalty-free grant to
  use, redistribute and modify, with no user or revenue cap. The limits are trade-control
  compliance, including military, nuclear, espionage and weapons end uses, and a bar on reverse
  engineering, which are conduct restrictions of the acceptable-use kind this tier admits. Meta may amend the
  terms unilaterally; no tier tests amendability, so that stays in the product notes.
- **Vendor non-commercial model licenses** land in `commercial_forbidden`: NVIDIA OneWay
  Noncommercial, the Prior Labs TabPFN licenses (Prior Labs License 1.1 included, by the ruling),
  the FLUX [dev] non-commercial licenses, the Qwen Research License, Roboflow's PML-1.0, InsightFace's
  research-only model license, the Coqui Public Model License 1.0.0 (xtts), a plain
  non-commercial grant, and the Boson Higgs TTS 3 Research and Non-Commercial License
  (higgs-audio). The Higgs license's Creator Use Grant does not lift it: the grant lets creators
  publish and monetize content made with the model, and excludes hosting the model, redistributing
  it and embedding it in a product.
- **Bounded community licenses** land in `use_bounded`: the Stability AI Community
  License, the LTX-2 and LTXV licenses, LFM Open, the Moondream Model License 1.0, and the
  territorially bounded Tencent Hunyuan, Tencent Hunyuan 3D, Tencent Hunyuan FlashVDM and MiniMax H3
  community licenses.
  The FLUX Kommunity License 1.0 (FLUX 3 Image Klein) is one too: a licensee under USD 5M in
  revenue may run the model in production for commercial output. Distributing the model or a
  derivative stays non-commercial, which does not change the 3/2 answer, and unlike the Higgs
  grant it does not exclude hosting the model or using it in a product.
  The ACE Music v1 Flash Community License is one as well: commercial use is free below USD 500K in
  yearly revenue, and offering the model as a music-generation service needs a separate license.
- **GLM-5.3-License** (`glm`) lands in `use_bounded` too. It is the MIT grant with one added
  condition: a licensee running a model-as-a-service business whose group revenue exceeds USD 10
  billion over any twelve months must pass Z.ai's security review before any commercial use. That is
  a revenue bound on commercial use, which permits commercial use for everyone below it, so it is a 3
  whatever the threshold. **GLM-5.4-License** is the same text with the threshold lowered to USD 1
  billion, and it lands in the same tier for the same reason.

### A compound license resolves on all of its parts

Plenty of products ship under more than one license at once — Apache-2.0 code beside a
custom weights license, an OSI core beside a paid enterprise tier, an Apache-2.0 recipe
assembling tasks that keep their own terms. Those are recorded on one line, joined by `+`:

```
license:Apache-2.0(code, OSI) + custom weights license(non-OSI, application step)
```

**Assess the license obligations of all substantive components necessary to obtain, use, or
reproduce the assessed product.** Every such part resolves, and the most restrictive one governs
the cap. This is the same rule `docs/reference/identity.md` states for a tier that ships several
SKUs, applied within a single recorded value: a product is as open as the most restrictive license
you have to accept.

Optional redistributions, formats, and variants do not independently determine the openness tier
where equivalent licensed functionality is available. Record material licensing differences: the
optional part goes under `components.context` with its terms, as the bundled-part rule below
records one, and the note names the difference. Audit upstream restrictions without assuming they
automatically propagate or automatically disappear. The terms a source dataset, a base model or a
vendored part carries are read for what they impose on the assessed product, as the mixed-terms
rule for a released corpus below reads a compilation's constituents.

Two properties of it are load-bearing:

- **A part that maps to no tier makes the whole value abstain.** It is not skipped. An
  unmapped part can only turn out to be more restrictive than the tier the mapped parts
  reached, so skipping it publishes an overstatement, and abstaining is the signal to
  extend the rubric — the same thing an unmapped single license already does.
- **A `+` inside a parenthetical is not a separator**, and neither is a comma. Every
  depth-zero comma in the corpus trails prose after one license (`Proprietary, proprietary
  service`), so only `+` at paren depth zero joins two licenses.

A recipe may still declare a compound as a single tier example, but only where the `+` is
not joining licenses: `follows mC4 + OSCAR-2301 terms` names two corpora in a sentence, and
there is nothing in it to decompose. A compound whose operands *are* license names does not
belong in an `examples` list — that is a per-product override, and the operands belong there
individually instead.

Reading only the first license in a compound is the failure this rule exists to prevent, and it
overstates openness every time: `internlm` resolves as `osi` on its Apache-2.0 code while the
application-gated weights license that governs the download goes unread, and `smoltalk` and
`flan-collection` resolve as clean Apache-2.0 while the half saying the assembled components keep
their own terms goes unseen.

### The `osi` tier's `examples`: literal spellings, and what's been added to it

The software ladder's tier lists spell out every license name literally rather than
normalizing them, because whether a given spelling is OSI-approved is a fact to look up, and a
fact is cheaper to get right than a regex is. A dual license under two OSI-approved terms
lands on `osi` however it is spelled: `openfn`'s `LGPL-3.0/GPL-3.0` and `megatron-lm`'s
vendored-component `Apache-2.0/MIT` both resolve because either branch is itself OSI-approved,
not because the compound-resolution rule above picked the less restrictive one.

Because the list is shared across every software category, adding a name for one product
tiers every other product that happens to record it, so each addition is checked against the
corpus before it lands. `zlib` (pybullet), `LGPL-2.1` (gensim) and `BSL-1.0` (dlib) are on the
list. BSL-1.0 is the Boost Software License, OSI-approved, and has nothing to do with the
Business Source License 1.1 that `competition_restricted` lists as `BSL-1.1`; examples match
whole names, and a test pins that neither resolves to the other. Two older names on the list
carry a ruling worth reading:

- **`GPL-2.0`**, for `slurm`. Slurm's `COPYING` body puts all Slurm code and documentation
  under the GNU General Public License. GPL-2.0 is OSI-approved and copyleft, which the
  tier's own definition already admits — AGPL sits beside Apache here — so the license was
  inside the definition and only outside the list. `orange-pi-5` records the same string, but
  under a `toolchain:` key the hardware ladder reads and this one does not, so the addition
  reached only `slurm`.
- **`Apache-2.0-WITH-LLVM-exception`**, for `cuda-tile`. LLVM's exception only widens what a
  derivative work may do with the Apache-2.0 grant — it drops the patent-notice requirement
  for object-code-only redistribution — and adds no cap on who may use the software or at
  what scale, so SPDX and OSI both treat the combination as Apache-2.0. `max` records the
  identical string under a `repo-license` key this ladder does not read, and carries a
  separate, non-OSI MAX License as its governing terms: the Apache text there covers Mojo and
  part of the repository, not MAX's binaries or the rest of its source. `cuda-tile` carries no such wrapper —
  its `LICENSE` body is the Apache-2.0-WITH-LLVM-exception text and nothing else — so the name
  resolves cleanly on its own there.

### `components-listed`: naming every component is not releasing the corpus

Between `open` and `documented-not-released` on the pretrained-model data dimension sits
`components-listed`: every component of the pretraining corpus is named and individually
resolvable — a link, or a citation identifying that specific dataset — while the mixture or
the sampling is withheld, so the corpus itself is not reproducible. RWKV is the case it is
written for: a machine-readable index with a URL column naming every component dataset, with
no assembled corpus and no reconstruction script.

**The discriminator is complete, per-component enumeration, not detail.** A composition
described in prose stays `documented-not-released` however careful the prose, and so does a
release that enumerates one stage of a mixture, or names some components while describing the
rest. Whether each named corpus is itself freely downloadable is not the test — that is a fact
about third parties, not about this release's own disclosure, and a gate on one component is
friction rather than withholding, the same reading the evidence store already applies to gated
weights.

It scores exactly as `documented-not-released` does at every rung, deliberately: the gain is
descriptive accuracy, not credit. Scoring it higher would reward publishing a list and shipping
nothing.

Shapes that fail the enumeration test rather than the availability one, and so stay at
`documented-not-released`: a partly synthetic mixture whose generated half is described rather
than named, a two-stage mixture with only the first stage evidenced, and data-preparation
documentation naming what the model consumes rather than what it was trained on.

**The release must publish an ENUMERATION, not name its inputs in prose.** This is the part of
the test that a reader can check without knowing what anybody intended, and it is what separates
the remaining held records from the ones that qualify. An enumeration is a listing with one entry
per component, carrying something per entry: a link, an identifier, a count, a scope. Prose that
names the archives a model trained on is a description of the inputs, however accurate, and the
ladder's other values already record that.

Counting sources does not decide it. `clay` qualifies on a training-data page that lists six
imagery sources one per row with coverage and ground resolution, and `rwkv` on a machine-readable
index with a URL column. `aifs` and `granite-geospatial` each name two archives, in prose
describing what the training consumed, and do not; neither do `pangu-weather` and `prithvi-eo` on
one archive each. Two entries listed as entries would pass; two archives named in a sentence do
not.

The three failure shapes above are the same test applied to a partial listing: a mixture whose
synthetic half is described rather than listed, a two-stage mixture with one stage listed, and
data-preparation documentation in place of a corpus listing. In each the enumeration exists and
does not cover the corpus.

### A released corpus is open only if its own terms permit open reuse

Ruled in R-2026-11-13-b. For a pretrained model, `data: open` needs a corpus that is
released or reproducible **and** under terms that permit open reuse, commercial use included.
Being able to download it is not enough. The pretrained ladder's `license_tier` is the weights
license, which `multi_sku_rule` resolves over the distributed SKUs, so it never reads the
corpus's terms. The data dimension has to.

A map meant to guide investment in open AI has to tell published training data apart from
openly reusable training data. Two cases follow, beside the plain one where the corpus and every
constituent are under open terms.

- **A corpus that is non-commercial as a whole is `released-restricted`.** The corpus is out and
  the run can be inspected and rebuilt, but nobody may reuse the data commercially, which the
  Open Definition requires of open data. `lucie-7b` is the case: the Lucie-Training-Dataset is
  published and ungated under CC-BY-NC-SA-4.0. Its card says most of its sources carry
  permissive terms, but the corpus a reuser downloads carries the non-commercial license, and
  that license is what this case reads. With open code it scores 4/`open_weights`, level
  with a full release under a non-OSI weights license. Either way the whole pipeline is
  published, and the terms of one part keep the product out of the `open` bucket.
- **An openly licensed compilation whose constituents keep mixed terms needs disclosure and a
  materiality assessment, and it is not downgraded automatically.** A corpus released under,
  say, CC-BY-SA-4.0 whose card says each source keeps its own terms stays `open` once the record
  names the restricted or unlicensed constituents and assesses whether they materially affect
  lawful reuse of the corpus. Materiality weighs three things together: the legal restriction
  itself, whether a reuser can identify and exclude the affected data, and how much of the
  corpus it covers. Share alone does not decide it, because a small restriction that cannot be
  separated from the rest still prevents lawful reuse of the whole. A small or uncertain
  constituent that can be identified and excluded, such as a non-commercial dialogue subset at
  a hundredth of a percent of the bytes or a source whose card states no license, does not by
  itself move the corpus to `released-restricted`. A restriction that covers a substantial
  share of the corpus, or that a reuser could not practically avoid, does.
  `luciole` is the worked case, provisionally still `open`.

`released-restricted` describes a corpus that is released. A corpus withheld for licensing
reasons is still `documented-not-released` or `components-listed`, whatever its terms would have
been. The value applies to the pretrained ladder only. `model.yaml` asks a tune's data question
about its post-training mixture and is unchanged.

### A web-crawl corpus is open when its release documents a basis for reuse

R-2026-11-13-d, on the brief in `docs/briefs/2026-11-13-web-crawl-corpus-licenses.md`. Web-crawl
corpora (C4, FineWeb, DCLM, Dolma, RefinedWeb, DataComp and their kin) publish an open license on
the compilation while the crawled pages keep their authors' rights. An open compilation license
does not establish that every page may be redistributed or reused commercially, and ordinary
unresolved web copyright does not force every web-trained model down either. The test is whether
the release offers a credible, documented basis for lawful reuse and discloses its material
limits. A corpus that is wholly or mostly web crawl is `open` when the release, or the named crawl
whose documented terms it binds the reuser to, documents all four of:

1. **Open terms.** The compilation, or the output of its published reconstruction scripts, is
   licensed for redistribution and commercial use, with no binding commercial or field-of-use bar
   on the corpus or its crawl source. Conduct terms (comply with the law, respect third-party
   rights) and advisory intended-use statements do not fail this unless they are incorporated into
   enforceable license, access or contractual terms, but the record quotes them. Crawl terms of use
   such as Common Crawl's grant limited access to a service and preserve third-party rights; they
   are not by themselves an open license over the crawled documents, so this element needs a
   compilation license or another grant.
2. **Named provenance.** The crawl it came from and the processing applied, so a rights holder can
   tell whether a page is in it.
3. **Disclosed page rights.** A statement that the pages keep their own rights or terms, in the
   release's own words or through crawl terms it binds the reuser to.
4. **Opt-out handling.** How publisher opt-outs were honored during the collection that produced the
   scored corpus: robots.txt at crawl time as the named crawler documents it, an opt-out form, or
   retroactive filtering. Documentation of a later tool or a later rebuild is useful context but
   does not show what happened in the original collection. This element records documented
   practice. It is not proof that reuse of any page is lawful, and robots.txt compliance alone is
   never treated as one.

Documentation inherited from the named crawl counts: a release that binds the reuser to Common
Crawl's Terms of Use and names CCBot as its crawler meets elements 3 and 4 through those documents.
A removal route for rights holders or data subjects (a takedown process, an opt-out or PII form) is
recorded and bears on confidence, not on the value.

The outcomes: all four documented gives `open`. An affirmative legal restriction that fails
element 1 gives `released-restricted`, the value R-2026-11-13-b defines. Missing evidence warrants
a hold, not an automatic downgrade: where any element is undocumented in what was read, the
dimension is held in `sources/verification_queue.yaml` with the missing element named, and it stays
held until the evidence is found. A release that publishes URLs rather than content, such as
DataComp-1B's URL and caption index, can count as a released corpus when a sample-level index with hashes, selection
metadata and working reconstruction code make reconstruction materially possible; byte-for-byte
archival preservation is not required, but how much of the governing corpus can still be recovered
has to be shown rather than assumed, without a fixed minimum percentage. A corpus that cannot in
practice be reconstructed is assessed against `components-listed` or `documented-not-released`, not
`released-restricted`. `openclip` is the case under review.

The dataset ladder applies the same four elements to its `open_data` tier, language corpora
included, so a web corpus cannot be open as a dataset and not open as a model's training data on
the same evidence.

Five clarifications refine the test:

- **An adopted license is release documentation** (R-2026-11-14-a). The provisions of a license
  the release expressly adopts count toward the four elements without being repeated on the card.
  ODC-By §2.4, which says rights in the individual contents may exist separately and are not
  covered, discloses page rights. It does not show that any page is lawful to reuse, which the
  test never asks.
- **Separate guidelines count as binding only on documented incorporation or acceptance**
  (R-2026-11-14-b). Separate guidelines are treated as binding for scoring only when the
  release's license or distribution terms expressly incorporate them, or affirmative acceptance
  is documented. This is an evidentiary standard for scoring, not a legal conclusion about
  whether such terms are enforceable, which can depend on applicable law and how acceptance
  happened. A link for more information is not
  enough for a downgrade, and the guidelines are not declared advisory either: the record quotes
  them and their restrictions, and the dimension is held on that narrow question until
  incorporation is confirmed or ruled out. The terms of an earlier release do not carry over to a
  new release because one links to the other; each release is read on its own terms.
- **The governing corpus decides, not the constituent that passes** (R-2026-11-14-c). Where one
  corpus dominates a training phase, that corpus is assessed for it; a smaller constituent with a
  documented license cannot establish openness for phases it does not govern. A compilation
  released with no license of its own is missing evidence, not a restriction, so the dimension is
  held until a grant is documented or a constituent-level ruling settles it.
- **A grant by the publisher counts wherever it is made** (R-2026-11-14-d). An explicit license
  grant in the paper describing a release is affirmative evidence and is not set aside because the
  card fails to repeat it. What decides is whether its scope clearly covers the scored release; if
  it does, the record cites it as the licensing source with the constituent-rights caveat, and if
  it does not, the dimension stays held pending clarification. A license name is not added to a
  rung's examples just to make a held score reproducible.
- **Environment-specific scripts are not unreconstructibility** (R-2026-11-14-f). Reconstruction
  scripts written for one compute environment, with their dependencies and pipeline documented,
  support a released corpus unless an actual material obstacle to reconstruction is shown.

**How recoverability of a URL index is shown** (R-2026-11-14-h). A per-sample URL index released
with published hashes and features, selection metadata and working reconstruction tooling can meet
the reconstruction requirement when material recovery is demonstrated empirically, not assumed:
a reproducible sample of the governing index, fetched under documented polite rules, with each
outcome class reported separately, byte-exact matches counted against the published hashes, and
visually equivalent copies identified against the published features with calibrated controls.
Recovery at the image-content level counts. Exact replication of the original training bytes and
complete coverage are not required, and the record does not claim either: it states the byte-exact
and the equivalent figures side by side, the unavailable and opted-out shares, the limits of the
calibration, and how unevenly recovery falls across source types. No fixed percentage applies,
to this corpus or to any later one; materiality is judged on the evidence each time. A finding of
recoverability settles only that question. It is not a finding that every training example is
still available, that the training set can be reproduced, or that the recovered content may be
reused lawfully, and it leaves the other elements of the test, including opt-out handling during
the original collection, to be met on their own evidence. DataComp-1B is the first case: on a
1,000-row sample, 34.3% byte-exact and about 58.6% exact or visually equivalent, it is treated as
provisionally materially reconstructible at the image-content level.

### `self-host` and `core-gated` are one question

The software ladder asks whether functionality is withheld from the published source for a
paid tier, and records the answer under `core-gated` with values `gated` and `ungated`. The
corpus also answers that question under `self-host`, in a vocabulary of its own: `yes`,
`primary`, `only` on one side and `no`, `none`, `enterprise-only`, `enterprise-tier` on the
other. Whether a vendor lets you run the published thing yourself *is* whether the core is
withheld, so these are one dimension recorded under two keys rather than two facts.

An undeclared key is dropped before the formula runs, so a record answering only under
`self-host` leaves the dimension unanswered and the ladder abstains. Two mechanisms carry the
answer instead, and they do different jobs:

- **`reads:`** widens which recorded KEY answers a dimension. `core_gated` reads
  `[core-gated, self-host]`, first key whose value lands in the enum winning.
- **`value_aliases:`** widens which recorded VALUE does. `reads:` selects a key and takes its
  value verbatim, so a synonym key with its own vocabulary still reads as unanswered without
  a translation table. `dataset.yaml`'s `availability` handles the same problem the other way
  round, by declaring every spelling as its own value and writing rules that test only one
  polarity — which works there because the other polarity falls through to the license rungs.
  `core_gated` has a rung on both sides, so nothing falls through and the spellings have to
  collapse onto the two declared values.

A spelling with no entry in `value_aliases` is not guessed at. It stays outside the enum, the
dimension reads as unanswered, and the formula abstains, which is the same treatment an
unmapped license part gets and for the same reason: the software ladder declares no
`otherwise`, so abstaining is what the ladder does with evidence it does not understand.

Reading the second key is conservative by construction, and rule ordering is why. Most records
answering under `self-host` alone are hosted products recording `source: closed`, where the first
rung fires on `source` alone and `core_gated` is never read — the software ladder already says the
dimension is "only meaningful where `source` is public". That is the case worth being careful
about, since a hosted service has no core to gate, and the ordering neutralizes it before the
dimension is consulted.

### Selling something is not gating a core

This is the distinction between 4/`open_core` and 5/`open_source`, and it is the one that gets
scored wrongly most often.

`core_gated` asks whether functionality is withheld **from the published source**. It does not
ask whether the vendor makes money. A separate hosted product, a managed service, or a different
SaaS built around an otherwise complete open core does not gate that core, however much it
costs. A `commercial:` or `service:` clause is therefore not evidence either way, and the ladder
reads neither key — where that is all a product records, the dimension is unanswered and the
formula abstains.

Such a clause is still worth recording, and the record says outright that it is not scored: it
sits under `components.context` rather than beside the dimensions. The rule is mechanical, not a
per-key ruling. Any key the product's ladder neither declares nor names in a `reads` list goes
there, and `build/check_components.py` fails a record where it does not, in either direction. So a
ladder that starts reading a key forces the key out of `context`, and a new key nobody has ruled
on lands in `context` until someone does. A top-level key no ladder reads would drop out of the
score without a word, which is what the gate prevents. Moving a key across the line changes
nothing a reader sees: `raw` is untouched, and `components_of` lifts `context` back in.
`uv run python -m build.route_context --write` does the move.

`governance` is not a key that can be recorded there. It was, as a clause naming who governs the
product, and it was never scored. That fact now sits on identity records: the owning org's
`country` and `type`, and the product's `steward` when a different body governs it
([`identity.md`](identity.md), "Country, steward and languages"). `build/check_components.py`
fails a record that brings the clause back under `context` and names the replacement.

What gates a core is a piece of the product *itself* being withheld: a closed package the open
one depends on, an enterprise or `ee/` directory under a different license, a license key that
unlocks functionality, or a commercial edition sold beside the open repository with functionality
the open build lacks. `paradedb` (index replication in ParadeDB Enterprise), `quilt` (a catalog
stack that needs a license key or a Quilt Business subscription) and `opik` (user management only in
Comet's paid tier) are that last shape, and score 4/`open_core`.

`langgraph` and `langchain` are the pair to hold onto, because from outside they are the same
picture — one vendor, one paid platform — and they score differently:

| Product | Reading | Why |
|---|---|---|
| `langgraph` | `gated`, 4/open_core | The Agent Server ships as a closed Elastic-2.0 `langgraph-api` package that exists in no public repo, and self-hosting it needs `LANGGRAPH_CLOUD_LICENSE_KEY`. |
| `langchain` | `ungated`, 5/open_source | Every package in the repo is MIT with no enterprise directory; LangSmith is a separate observability and deployment platform sold beside it. |

`llama-index` (LlamaParse), `pydantic-ai` (Logfire), `zed` (Zed-hosted inference) and `otari`
(the hosted Otari.ai platform) are all the `langchain` shape and all sit at 5. `litellm` is on
the other side with `langgraph`: its 4 rests on an `enterprise-dir` inside its own repo, not on
the hosted product beside it.

Every one of the ungated cases above is a product a `commercial:` clause would have scored
4/open_core — on the vendor selling something at all. The rule is stated here and in
`methods/gap_map_v1/rubrics/software.yaml` so it is applied from the rule rather than inferred from a
precedent somebody happened to read.

One caveat for anyone applying it: not every `core-gated: gated` in the corpus was recorded
against this test. Some products reaching the gated rung record their gate as a managed cloud
"on top" of a complete OSI core — the shape this section says is *ungated* — with no withheld
component named, and have not been re-read since. A `gated` value is not evidence that somebody
applied this rule; check what the record says is actually withheld.

### The `ungated` acceptance standard, and why it is prospective

`ungated` is a negative: no document asserts that nothing is withheld, so a reviewer can
always claim the cited evidence establishes something weaker and be literally right. That
makes the negative unfalsifiable rather than rigorous unless the standard for accepting it is
written down.

The standard: a recursive tree showing no `ee/`, `enterprise/`, `commercial/` or
`proprietary/` path establishes path absence and nothing more, and is never sufficient alone.
Pair it with a statement from the party that would do the withholding — a vendor naming its
commercial offering as a separate product, or foundation or academic governance meaning no
commercial party is positioned to withhold anything. This is a human-reviewed policy: no gate
enforces it, because whether a page names a separate offering is not mechanically decidable
from its URL.

What displaces the standard and makes a product `gated` instead is direct evidence of the
mechanism, which is always citable: a closed package the open one pulls, a license key in the
published source, or an `ee/` tree under different terms. Gating is provable and `ungated` is
a negative no document asserts, which is why the burden sits where it does.

The standard applies **prospectively**, not to the existing corpus. Most of today's
`core-gated` citations are a first-party repository read alone, without a separate vendor or
governance statement beside it — the standard is stricter than that practice, and applying it
backward would flag a large share of existing records as under-evidenced on citations nobody
has re-examined, unsettling foundation projects on evidence that was never in question.
Sweeping the back catalogue against the new standard is a separate, deliberate migration, not
something a category promotion does on the side.

### A license is read from the released artifact, and never inferred

The terms that count are the ones governing the actual released artifact, not those a paper
describes (R-2026-11-18-m). A paper's licensing paragraph is evidence about intent; where the
released files carry no terms, or different ones, the artifact's own state is what the record
reads, and a conflict between the two is held. A license is never inferred from a sibling
release, a catalog, the publisher's habits or the absence of a restriction: a candidate with no
stated license stays held (R-2026-11-18-s). A catalog's assertion of a license, ATLAS's for
example, is sufficient for discovery, not verified openness: it can place a tail row, and a
promotion cites the publisher's own terms (R-2026-11-18-n). Where two sources disagree on a license
and no reading moves the score, the discrepancy is documented in the record and not held; a hold is
for a conflict that is material to scoring (R-2026-11-18-l).

### A product is scored on the artifact it ships, not on what it can load

A harness that runs against a model you supply is scored on the harness. The model it happens to
be shipped alongside is a different product with its own score, and scoring the harness down for
it would count the same license twice.

`llamafirewall` is the case the rule is settled on. It is an MIT firewall that
inspects prompts and code and calls out to whatever guard model you point it at; the PurpleLlama
monorepo ships it next to Prompt Guard 2 and Llama Guard, which carry the use-restricted Llama
Community License. The repository makes the split explicit — the root `LICENSE` is the Llama 3.2
Community License and `LlamaFirewall/LICENSE` is plain MIT — and both guard models are separately
scored on this map at 3/open_weights. So the restrictive terms are not being overlooked; they are
recorded against the artifact they actually govern. `llamafirewall` is 5/open_source.

`openai-evals` resolves the same way: it records
`license: MIT`, `source: public(full framework + registry)` and
`per-dataset-licenses: mixed(CC/CC0/Apache for bundled data)`, and scores 5 on the framework.
Any further bundle of this shape resolves the same way.

The rule does have an edge, and it is worth stating so nobody stretches it. It applies where the
bundled artifact is *substitutable* — you can point LlamaFirewall at a different model and it
still works. Where the published thing genuinely cannot run without the restricted component, the
component is not a bundle but a dependency, and `core_gated` is the dimension that asks about it.

### A bundled part governs only when the product needs it

The section above scores a harness on the harness. This rule, written into the software and
model ladders as `bundled_part_rule`, says when a separately distributed part
does count: it is the compound-license rule above, read for a part the product ships apart from
itself. **A part governs a product's tier if it is required for the product's ordinary
advertised capability, or the software downloads it automatically or by default, unless
equivalent, permissibly licensed functionality is available and the product's own documented
path accepts it.** A part that governs is recorded under `license` beside the product's own
license, and the most restrictive part wins. A part with such an equivalent is optional, as is a
part nothing needs: it is still recorded, under `context` with its terms, the note names the
difference, and it does not govern. Downloading a part by default does not by itself make it
govern; this is the compound-license rule's clause on optional variants, applied to a part.

The cases it has settled:

- **insightface** is governed by its non-commercial model packs, because the default
  `FaceAnalysis()` flow downloads `buffalo_l`, and every pack the library provides carries the
  same terms, so its own path offers no permissive equivalent. It scores 2 on the software
  ladder's `noncommercial` tier.
- **liveportrait** is governed by the InsightFace detection models in its weight tree. The
  pipeline builds its face cropper, which loads them, on every run, and the README's one download
  command fetches them with the weights. Its LICENSE tells commercial users to replace them, but
  its own code accepts no other detector. It scores 2/restricted, down from a hand score of 3.
- **latentsync** is governed the same way: lip-syncing a video runs every frame through a face
  detector built on InsightFace models, and `face_detector.py` builds no other. 2/restricted,
  down from 3.
- **triposg** stays on its own terms, 3/open_weights under Tencent's territorial licenses. Its
  image-to-3D script downloads and loads BRIA's non-commercial RMBG-1.4 background remover on
  every run, but calls it only on an input without a usable alpha channel, so an image already
  cut out with a permissively licensed remover such as BiRefNet (MIT) skips it. RMBG-1.4 is
  recorded under `context`.
- **open-sora** is governed by the HunyuanVideo VAE that every text-to-video and image-to-video
  config loads, under the territorially bounded Tencent Hunyuan Community License: 3/open_weights.
  FLUX.1 [dev]'s non-commercial weights sit in the same checkpoint repository, which the README's
  download command fetches, but only the optional text-to-image-to-video pipeline loads them and
  the direct text-to-video configs load no FLUX weights, so they are recorded under `context` and
  do not govern.
- **detectron2** stays governed by its Apache-2.0 framework, because its CC-BY-SA-3.0 model zoo
  is optional output of training. **dlib** stays on BSL-1.0, because the non-commercial 68-point
  landmark model is a manual, optional download. **habitat** stays on MIT, because its CC
  BY-NC-SA task datasets are optional downloads with a CC BY 4.0 substitute in ReplicaCAD.

### What `partial` and `closed` source mean

Ruling R-2026-12-13-c defines two of the software ladder's three `source` values in
`methods/gap_map_v1/rubrics/software.yaml`. The third, `public`, means the running product builds from the
published repo.

- **`partial`:** source implementing some substantive functionality of the evaluated product is
  published, but the complete implementation is not.
- **`closed`:** no source implementing the evaluated product's core functionality is published.
  Client SDKs, API wrappers and deployment tooling alone do not qualify.

Two kinds of product show where the line falls:

- **API vendors that publish only client SDKs.** `linkup`, `tavily-search-api`, `reducto` and
  most of the hosted search, document-conversion and evaluation APIs publish client libraries at
  most. A client calls the product and implements none of it, so these are `closed`, 1/`closed`.
  A repository's existence is not enough for `partial`.
- **Closed software installed in the customer's cloud.** Northflank (`northflank-sandboxes`)
  runs inside a customer VPC or on premises, LangSmith (`langsmith`) sells bring-your-own-cloud
  and self-hosted deployments, and Linkup Enterprise is deployed in a customer's own cloud.
  `reducto` is the same shape: Enterprise customers install it in their own cloud or on premises
  from a Helm chart in Reducto's registry, which needs a login, and no source of the parsing
  engine is published. All of them are `closed`. Whether a product can be self-hosted does not
  decide `source`, because a deployment of closed software publishes nothing.

So the question is what the published code does, not whether a repository exists or where the
product runs. Published code that implements part of what the product does, such as a core
library, a server component or an on-device runtime, makes a product `partial` even where the
rest stays closed. `memori`, the example in the formula's `because`, publishes the core that
stores and recalls memories, while the engine that extracts them is not published. A repository
whose code only calls, wraps or installs the product, or only tracks its issues, leaves it
`closed`. The machine signal follows from this: a repository's presence on GitHub never settles
`source`, because it cannot say what the code implements.

The two definitions are written from opposite ends. `partial` asks for *substantive*
functionality and `closed` for none of the *core* functionality, so a product that publishes
code for a peripheral feature and nothing of its core is decided by reading what that code
does. The regression check run with the ruling,
[`docs/sweeps/2026-12-13-source-definitions-regression.md`](../sweeps/2026-12-13-source-definitions-regression.md),
read every `partial` and `closed` record on the software ladder against these definitions. The
maintainer then decided the three questions it left open:

- **A project the vendor releases separately does not count** toward the product that runs it
  (R-2026-12-13-f). Graphiti, the graph framework inside Zep, does not make `zep` partial, and
  Flyte does not make `union` partial. The project is assessed as its own product, as
  R-2026-11-12-i already held for `arcade`.
- **An app or extension on the user's machine counts when it does substantive work there**,
  such as running the agent, and not when it is a thin interface to a remote service
  (R-2026-12-13-g). Lumo's desktop app reads and edits local files, runs shell commands and calls
  MCP servers for the assistant through its own tool registry and approval gate, so `lumo` is
  `partial`. An app that only shows a hosted service in a web view, as Lumo's iOS app does, is a
  client.
- **Unmaintained code counts only with credible evidence that it still implements the current
  product** (R-2026-12-13-h). R-2026-11-08-l already rules out an archived server release, which
  keeps `daytona-sandbox` closed. An open client the vendor has replaced with a closed one counts
  for nothing either: `amazon-q-developer` is `closed`, because its open CLI gets only security
  fixes and AWS offers the closed Kiro CLI in its place (R-2026-12-13-e).

### A closed binary the product depends on: core, default build, or optional

The rule above is about a published part whose license restricts it. A closed part is a different
case: a binary or package whose source is not published at all, under a vendor license that grants
use and nothing more. Recording it as a `license` part does not work, because a proprietary part
over public source matches no rung on the software ladder. So it is read through `source` and
`core_gated` instead, by what the closed piece does for the product:

- **The closed piece is the product's core function → `source: closed`, 1/`closed`.** A wrapper
  around a closed agent or engine publishes an interface to something you cannot read, and none of
  the work. `claude-agent-sdk` is the case: its MIT Python wrapper cannot run without the bundled
  Claude Code binary, which is the agent (R-2026-12-13-d, replacing the first clause of
  R-2026-10-08-w).
- **The default build requires a closed component, beside an open core → `core-gated: gated`,
  4/`open_core`.** The product's own code is open and does the work, but the install a user
  actually gets does not come from open source alone. `flashinfer` and `sglang` list NVIDIA's
  proprietary `nvidia-cutlass-dsl` (and, for `sglang`, `nvidia-mathdx`) among their required
  dependencies; `tensorrt-llm`'s default CMake build links a prebuilt `internal_cutlass_kernels`
  static library that ships without source.
- **An optional closed dependency does not gate.** `flash-attention`'s default package builds
  FlashAttention-2 with only PyTorch and einops; FlashAttention-4 needs `nvidia-cutlass-dsl`, but it
  ships as a separate `flash-attn-4` package, so the product stays 5/`open_source`.

In the two lower cases the closed piece is still recorded, under `components.context`, so the
record names what it is and under which license. The `core-gated` detail says which case applies.
This extends "Selling something is not gating a core" rather than contradicting it: what gates the
core is still a piece of the product withheld from the published source, and a closed component
the default build cannot do without is that, whether or not anyone charges for it.

### `permissive_non_osi`: attribution-only licenses, and the artifact they have to attach to

`permissive_non_osi` holds a license that is not OSI-approved but caps neither who may use the
software nor at what scale — attribution and naming are all it asks. Two rulings populate it
for software.

**CC-BY-4.0**, for `model-context-protocol`. A protocol may license its documentation under
Creative Commons on the same reading "Creative Commons, vendor terms and other tier extensions"
gives the model ladder's copy of this tier: attribution is all CC-BY asks, so it sits above
`competition_restricted` rather than beside a scale cap. MCP is the only software product that
reaches it; the CC-BY-4.0 records on `codecontests`, `dclm-baseline`, `gpqa`, `mbpp` and `synth`
are corpora scored by `dataset.yaml`'s own tier list, not this one.

MCP is also the case for a narrower rule: **a license on the project's documentation is not a
license on the product.** MCP's CC-BY-4.0 covers documentation other than the specifications, so
it belongs under a `docs:` key this ladder does not read rather than inside the `license`
compound, where most-restrictive-wins would let a license over the project's prose decide the
score of the artifact people actually run. `autogen` records the identical shape — MIT under
`license`, CC-BY-4.0 under `docs:` — and scores 5.

**`Crawl4AI-Attribution-License`**, for `crawl4ai`. Its `LICENSE` is the stock Apache-2.0 text
followed, after "END OF TERMS AND CONDITIONS", by an appended Attribution Requirement binding
"all distributions, publications, or public uses" to carry a credit line. It lands in
`permissive_non_osi` rather than `osi` because Apache-2.0 section 4(d) binds redistribution of
the work while this clause binds public *use* of it, and section 4 permits added terms only
over a contributor's own modifications — so the composite is not the OSI-approved license
GitHub's classifier reports. It lands here rather than in `competition_restricted` because
attribution is all it asks: it caps neither who may use the software nor at what scale, which
is this tier's definition stated directly.

### `competition_restricted`: the vendor licenses that land here, and why

`competition_restricted` holds a published, readable source whose license forbids or charges
for a class of use — competing hosted services, for-profit production above a threshold, use
before a delayed conversion date. The reader can audit the code and still not be free to run
it, which is why it sits below the OSI tiers rather than beside them; it is not `proprietary`
because the source itself is published.

- **`n8n-Enterprise-License`** covers the `ee/` directories n8n ships inside the same public
  repository as its Sustainable-Use-License core. The source is published and readable, and
  running the gated pieces needs a paid license key — this tier's definition almost word for
  word.
- **`MAX-License`**, for `max`, is Modular's MAX License. `Modular-Community-License` names
  the same license and stays listed beside it, because records and history spell it that way.
  It lets MAX and works derived from it be redistributed only "in object code
  form", forbids using MAX as training data "to produce software that reimplements or
  substitutes for MAX", and requires a company that offers MAX commercially as a hosted or
  managed AI service to carry Modular's mark. Each restricts a class of use; none is
  attribution alone.
- **`Dify-Open-Source-License`** is Apache-2.0 plus a multi-tenant service restriction and
  branding conditions; the multi-tenant clause is the anti-compete clause.
- **`OpenConnector-License`**, for `open-connector` (R-2026-12-13-b), is Apache-2.0 plus one
  condition: offering it to third parties as a hosted connector service needs a commercial license
  from OOMOL, while internal, client and embedded use remain permitted.
- **`Open-WebUI-License`** is BSD-3-Clause plus a branding-retention clause that binds above 50
  end-users per 30 days unless an enterprise license is bought — a threshold above which
  production use is charged for.
- **`LobeHub-Community-License`** is Apache-2.0 plus a requirement to buy a commercial license
  before distributing a derivative work. It restricts distribution rather than running, the
  loosest fit of this group, but a paid gate on derivatives is still a class of use charged
  for, and it is plainly neither OSI nor `permissive_non_osi`, which admits attribution and
  naming and nothing more.
- **`PolyForm-Shield`** forbids use in anything competing with the licensor's product — this
  tier's first clause stated directly. It governs `autogpt_platform/`, AutoGPT's active
  product; the legacy MIT components do not lift it.
- **`MinerU-Open-Source-License`**, for `mineru`, and **`AI-Pubs-Open-RAIL-M-Modified`**, for
  `marker`, are both an Apache or RAIL base with a revenue or funding threshold above which a
  separate commercial license is required: MinerU is Apache-2.0 "subject to the additional
  terms below", needing a commercial license above 100M MAU or USD 20M monthly revenue;
  marker's weights are free below USD 5M funding or revenue and licensed commercially above
  it. Datalab's `chandra` (USD 2M) and `surya` (USD 5M) weights carry the same text, headed "AI
  PUBS OPEN RAIL-M LICENSE (MODIFIED)" on the Hub, and record it under this name rather
  than as a vendor-named OpenRAIL variant; the anti-compete clause in the same attachment binds
  at any size. The two other OpenRAIL records on the map, `zentropi-cope` (zentropi-openrail-m) and
  `starcoder2` (BigCode-OpenRAIL-M), are `type: model`, scored by `model.yaml` against its own
  tier list, and spell their licenses differently besides.
- **`NXAI-Community-License`**, for `mlstm-kernels`. The NXAI Community License Agreement is a
  Llama-3-style base with its own "Additional Commercial Terms": above EUR 100,000,000 in
  consolidated annual revenue, incorporating the material into a commercial product or service
  needs a separate license NXAI may grant at its sole discretion — a revenue threshold above
  which a class of use is charged for, the same shape MinerU and marker hold under different
  vendor names. It is not `use_bounded` in the sense the model ladder uses that word for
  Llama-family licenses, because the software ladder has no such tier: `competition_restricted`
  is where a bounded-commercial license lands for software, the same reading
  `n8n-Enterprise-License` and `Modular-Community-License` were added under.

### Where openness and capability rest on different SKUs, say which and why

`multi_sku_rule` resolves openness on the most restrictive license among the SKUs whose weights
are actually distributed, within the governing release (see identity.md). Which artifacts the two
axes may read at all is a boundary question, and `docs/reference/identity.md` ("Establish the
product boundary first") is its home: capability does not borrow from a hosted-only release outside
the boundary, and openness describes the artifacts supporting the assessed capability and their
necessary components.

Inside one boundary the two axes can still rest on different SKUs, and that is invisible to a
reader who sees only two numbers. So the record has to disclose it. Where the SKU carrying the
openness score is not the SKU carrying the capability score, the openness note names which tier
each axis reads and the capability note names the tier its number came from. One sentence each;
the point is that a reader who takes the openness score as a statement about the benchmarked model
is corrected by the record rather than by a maintainer. Where they rest on the same SKU, the record
names the tier anyway, so a reader can tell the difference. `esm-3` is that case: it ships a 1.4B
checkpoint you can download beside 7B and 98B tiers served through the Forge API, and its
capability attributes are read off the open checkpoint's own documentation, so both axes rest on
the same artifact.


### An accessory tracks the platform it completes

An add-on is not a board, and asking board questions of one answers about the wrong artifact.
What a builder gets from a HAT or a carrier is the openness of the system it completes.

`raspberry-pi-ai-hat-plus` is the case. It publishes a HAT+ mechanical specification
rather than board design files, and its toolchain is half open — the Pi driver integration is
open, Hailo's Dataflow Compiler is registration-gated. Both of its own answers are `partial` and
neither describes the system anyone runs. It plugs into a `raspberry-pi-5`, and takes that board's
score.

This is recorded as an `accessory_host` dimension in `methods/gap_map_v1/rubrics/hardware.yaml` rather than
as an extra rung. The rung version — `{schematics: partial, toolchain: partial}` → 4 — would have
reproduced the number the HAT then held and been non-monotonic: `ti-am67a` and
`qualcomm-dragonwing-rb3-gen-2` both record `{partial, open}` and score 3, so it would have ranked
strictly weaker evidence strictly higher. An accessory records its host rather than needing a
rung of its own.

Tracking the host rather than freezing a number is what keeps the accessory honest when the host
moves: when `raspberry-pi-5` reads 3/documented, the HAT reads 3/documented with it, without any
new evidence about the HAT. A frozen number would leave the accessory reading more open than the
system it completes. `accessory_host` carries a rung for each host class the corpus holds,
`open_toolchain` and `documented`, and none for `open_hardware`, which no accessory has met.

### A board question asked of a chipset answers about the wrong artifact

The same lesson one kind of product over.

`edge_hardware` holds boards, modules and bare chipsets, and five of the ladder's eight rungs turn
on `schematics` — were the board design files published, and may they be reused. A chipset has no
board, so it records nothing there, correctly, and a ladder without a chipset rung abstains on it:
the product is deferred on a question it cannot be asked.

`form_factor` (`board` / `module` / `chipset`) is recorded on every product in the category and decides which
questions apply before any of them are asked. A chipset takes a rung of its own, testing whether
its datasheets are public and whether anybody can buy one — which is what `documented` means in
this category, "datasheets public + buyable, but no design files of its own". A module keeps the
design rungs, because `schematics: none` on an M.2 card means withheld, which is an answer; on a
chipset it means there was never a board.

Two details are worth carrying forward. **Rung order is not a guard.** First match wins, so
putting the chipset rung above the design rungs does not keep a chipset off them — a chipset that
fails its own rung meets a board's next, and scores 3 on a reference design that is not its own.
Every design rung tests `board_design` as its first condition instead. **And `board_design` is a
derived dimension**: `reads: [form_factor]`, with `board` and `module` both aliased onto `exists`
and `chipset` onto `none`, because a rung matches one value exactly and "board or module" needs a
name of its own. `availability` does the same over `retail`, collapsing `open_market` and
`distributor` onto `buyable`. Both use the `reads:`/`value_aliases:` pair described above — the
first use of it to give a ladder its own vocabulary rather than to absorb a contributor's.

### The toolchain gates the ceiling, the design sets it

Hardware's level 4 is a claim about the toolchain — `open_toolchain` is the class name — so a
board whose model compiler is closed or registration-gated does not reach it however much of the
design it publishes. `google-coral-dev-board` is the case: the baseboard schematic, its Altium
source and the Allegro layout are all public in an Apache-2.0 repository, and the Edge TPU
compiler is a closed binary, so it sits at 3/documented, which the category's own ladder defines
to include a closed or registration-gated SDK. It stops short of the top schematics value for a
second reason worth stating: only the baseboard is covered, and the SoM that carries the SoC and
the Edge TPU has no design files. Publishing a reusable design for half a two-part product is
`published`, not `open` — the same reasoning that makes a partly-mapped SKU set abstain elsewhere
in the corpus.

### A rule that cannot fire is a place for a later edit to hide

A formula that resolves first-match-wins can declare a rule for a combination no product records,
and that rule will sit there, untested, until a later edit either fires it by accident or amends
it without anyone noticing it never ran. Two hardware rulings turn on treating that as a defect
rather than a completeness feature.

`hardware.yaml`'s `schematics` dimension has no rung for `{schematics: open, toolchain: closed}`
— open design files paired with a non-open toolchain — on exactly this reasoning: no product on
the roster records that pair, so a rung for it would be unreachable and therefore untestable.

The same reasoning keeps a `restricted`/1 rung out of the formula entirely, even though the
category's own prose ladder describes one (an NDA, a design win, or a private-sale-only part) and
the vocabulary for it — `datasheets: nda`, `retail: restricted` — is fully declared. No product
on the roster is one, so declaring the rung would add a rule that cannot fire. A chipset that would sit on that rung today —
one recording `datasheets: nda` or `availability: gated` — matches no rung instead, and the
category defers it with a reason. That is a weaker claim than 1/restricted, and the only one the
evidence supports: being unable to read a datasheet is not the same finding as a vendor gating the
part behind an NDA, and one rung cannot tell the two apart. The tier stays written down in
`methods/gap_map_v1/rubrics/hardware.yaml`'s comments so the vocabulary is not lost, and becomes a rung the
first time a part actually needs it.

### Reaching buyers through module partners is a retail channel, not a proxy for one

`hardware.yaml` asks a chipset two questions no board rung reads: are its datasheets public
(`datasheets`), and can anyone buy one (`retail`, read into a `buyable`/`gated` dimension named
`availability`). Together they are what the category's own vocabulary means by `documented`:
"datasheets public + buyable, but no design files of its own." A board's `schematics` answer
already implies both halves, which is why no board rung asks either one — but a bare chipset has
no design to read, so both have to be asked directly or the rung would hand out `documented` on
one fact alone.

**What counts as "buyable" for silicon.** An application-processor SoC does not reach buyers
through a cut-tape listing of bare die; it reaches them through the module and board partners who
design it in. `rockchip-rk3588`, `ti-am67a` and `nxp-imx-8m-plus` all record `buyable` on that
basis — `ti-am67a` has an ACTIVE order path on TI's own product page, `rockchip-rk3588` and
`nxp-imx-8m-plus` reach buyers through their module partners — and the rung's note names which
channel was read. Requiring a bare-part purchase would mark almost every SoC in the category
ungated-and-unbuyable, which is the less true answer; the module/board channel *is* the retail
channel for application-processor silicon, not a stand-in for one.

**Rentable silicon counts as buyable.** A datacenter part sold only as rented
capacity is obtained commercially in the form it is sold in, which is the test above, so `retail`
has a `rentable` value that `availability` reads as `buyable`. It means anyone can provision an
instance or slice of the silicon itself at a published price: `google-tpu-ironwood` as Cloud TPU
capacity priced per chip-hour, `aws-trainium3` as EC2 Trn3 instances and UltraServers. A hosted
API in front of the silicon is not rentable silicon; that product belongs to inference_code. The
category's own litmus already said as much ("a chip, board or system you rack or rent as
silicon"). `restricted` stays `gated`, so a part offered only to approved customers
(`d-matrix-corsair`) still matches no rung.

**`gated` collapses two different reasons nobody can buy a part**, and does so deliberately: an
NDA or design-win part (`restricted` in `retail`'s own vocabulary, which `d-matrix-corsair`
records) and a withdrawn one (`discontinued`). `google-coral-dev-board` is the `discontinued`
case: Seeed marks both variants out of stock, and `coral.ai/products/dev-board` redirects to a
page naming no hardware and linking no purchase route. It fit none of
`open_market`/`distributor`/`restricted` — `restricted` means gated by NDA or design win, which is
a part somebody *can* buy under terms, and a withdrawn part is a different fact about a different
question. The change was deliberately score-neutral: no rung read `retail` at all when it landed,
and the chipset rung that reads it today asks only whether anybody can buy one, which is the same
answer either way. A board's own design-file rungs never read `retail`, so `google-coral-dev-board`
staying at 3/documented on its schematics is not a consequence of this ruling — extending the
condition to the design rungs would be a separate curation decision, made on purpose rather than
as a side effect.

### A vocabulary needs definitions before it needs a rung

`hardware.yaml`'s `blobs` dimension — does booting or inference need proprietary firmware — is
declared, recorded on every product, and tested by no rung: every part in the category runs on a
proprietary SoC that needs firmware, so it is a caveat on every product in the category and a
discriminator between none of them. It follows that level 5 cannot ask for "no blobs" — that would
be unreachable, `beagley-ai` included, and the category's prose ladder does not ask for it.

The values need definitions, because without one a curator guesses at where the line between
`minimal` and `required` sits and two guesses disagree on the same shape of fact. The test is
**necessity, not size**:

- `none` — boots and runs inference with no proprietary firmware. Nothing in this category
  records it, and nothing is expected to.
- `minimal` — proprietary firmware exists but is *optional*: the part boots and runs inference
  without it, and the blob buys an extra peripheral or an accelerated path rather than a working
  system.
- `required` — booting or inference needs it. The ordinary case: a vendor BSP ships firmware you
  cannot substitute, whether that is a whole boot chain or a single Wi-Fi blob.

## How the buckets relate to MOF and OSAID

The Model Openness Framework and the OSI's Open Source AI Definition are both **binary**.
MOF says so directly: openness "has always been a binary decision in the open-source
movement", and it warns the reader not to read its Class I/II/III as a gradient — those
classes measure how *complete* a release is, once it has already passed the license test.
OSAID requires the freedom to use a system "for any purpose", so a field-of-use or commercial
restriction disqualifies. Under MOF, a release under OpenRAIL, a Llama community license or
AI2 ImpACT is *source-available*, not open.

This map is a 0–5 score, which is a different instrument. The 2024 Columbia Convening
catalogs three families of approach — gradient, score, and binary — and adopts none; the
score family is the one the map belongs to.

The two stay compatible through one rule:

> **The `open` bucket requires a license that is open by an external standard** — OSI
> approval for code and weights, the Open Definition for data. The score may subdivide the
> region below that line as finely as it likes, and nothing below it enters the `open`
> bucket.

So MOF's binary line sits between the `open` bucket and the `open-ish` bucket, exactly where
MOF puts it, and our 4/3/2/1 subdivide what MOF treats as one undifferentiated
"source-available" bucket. `render.py` calls this the "strict OSI/MOF cut".
`tests/test_openness_buckets.py` enforces it against every ladder, and it is a live check
rather than a comment: a rung emitting an `open`-bucket class from a non-OSI license tier breaks
the rule whether or not it can currently fire, and an empty `examples` list is exactly what keeps
such a rung from being noticed by reading.

### Two places the map deliberately departs from MOF

Both are choices, not oversights, and neither moves the binary line.

- **We are stricter than MOF Class III.** Class III is MOF's entry point and needs
  architecture, final weights, and light documentation including a *data card* — not the
  data. So an Apache-2.0 open-weights model with a good card and closed training data is
  fully open under MOF and scores **3/`open_weights`** here. Do not read our 5 as Class I or
  our 3 as failing MOF. We are tighter than Class III on training data and looser than
  Class I, which additionally wants the research paper, intermediate checkpoints and
  training logs — none of which we score.
- **We rank acceptable-use policies above commercial caps; MOF ranks neither.** MOF excludes
  a release that implements "restrictions or acceptable uses" outright. We put an
  attribution-or-conduct license at 4 and a 700M-MAU commercial cap at 3: a prohibition on illegal
  or military use caps neither commerce nor reach, and collapsing it into the same bucket as a
  revenue ceiling discards information the map exists to surface. Both still sit below the `open`
  bucket, so the outcome agrees with MOF even where the reasoning does not.

### Where the boundary is currently weakest

The **dataset** vocabulary has no middle. Its classes are `open`, `gated`, `restricted`
and `closed`, and `open` is the only word above `gated`, so every corpus classed `open` sits
in that bucket, including ones scored below 5. A model at 4
is `open_weights` and open-ish; a corpus at 4 is `open`. `the-pile` (license deferring to
per-subset terms, Books3 removed) and `stack-edu` (deferring to The Stack v2's gated terms)
are counted as open on that basis. Closing it means giving the vocabulary a middle class and
re-scoring, so the two rungs involved sit in `KNOWN_VIOLATIONS` in the bucket test with the
reasoning attached, and the test fails if that list stops being accurate in either direction.

**Hardware has no license gate at all.** `hardware.yaml` scores design, toolchain and
availability rather than a source license, by design, and `open_hardware` sits at 5 in the
`open` bucket. The analogue that keeps the rule honest is OSHWA certification plus design
files under a license permitting reuse, which is what `beagley-ai` has. That analogue should
be written into the ladder when `edge_hardware` gets a recipe rather than left implicit.

### A corpus has no source or weights to gate

A dataset ladder cannot ask the software question or the model question: there is no runtime
to self-host and no weights to download, so `source` and `core-gated` have nothing to bind to.
What decides a dataset's openness instead is whether you can get it, whether the license that
covers it covers all of it, and whether anything documents what is inside — availability,
license, documentation, in that order of weight. `methods/gap_map_v1/rubrics/dataset.yaml` declares all
three; no dataset or benchmark category asks a fourth.

### An answer withheld is a different limitation from a locked door

A benchmark can hide two different things behind a gate: the questions, or just the answers.
`availability` records the first. A separate `answers` dimension records the second, and it
exists only for benchmarks — a training corpus has no answer to withhold, so it is declared and
never fires for a training-data category. That is a legitimate shape for a *dimension*: one no
product in a category records is unremarkable. A *rung* nothing reaches is not, which is why the
ladder still separates the two ideas rather than declaring `answers` unconditionally answered.

`gaia` and `gpqa` are the pair the dimension exists to tell apart. Both are login-walled, so
`availability` reads them alike. `gaia` publishes its validation split and keeps roughly 300 test
answers private; `gpqa` is equally gated and explicitly ships no hidden split at all. One of them
you can run and not grade; the other you can run and grade in full. `availability` cannot see
that difference, `answers` can, and the two rungs it feeds — `held-out` and `private`, one per
recorded spelling of the same shape — sit ahead of the gate rungs, because a benchmark you cannot
score yourself is a bigger limitation than a login wall.

`public` is deliberately not a value of this dimension. A dozen other keys — `paper:public`,
`splits:public` — carry the same word for an unrelated fact, so declaring it would make those keys
read as answer evidence on products recording no answer state at all, and `check_recipe` reports it
because no rung tests it. A value earns a place in a dimension's vocabulary only if it is
unambiguous there.

### A card is required at the top rung so unrecorded evidence cannot resolve as clean

The dataset ladder's availability rungs fire on *positive* evidence: every spelling of "there is
a barrier" is a distinct token, and every spelling of "no barrier" — including simply recording
nothing — falls through toward the open end. Left alone, that would let "nobody recorded an
availability key" resolve the same as "ungated," which is not the same finding. Requiring a
dataset card at the top rung closes that gap: a corpus reaches 5/open only with a license, an
ungated download, *and* documentation, so silence at the gate cannot masquerade as an
open door.

`present` and `card`/`dataset_card` are one fact recorded under `documentation` in
`training_synthetic_datasets`; `'yes'` and `datasheet` are the same fact, spelled differently, in
`benchmark_eval_data`. Both spellings carry the top rung, which is why the formula has two
5/open rules rather than one — a components normalization across the two categories would
collapse them back into a single rung without moving any score.

### When the local checker and the warehouse must agree on "no license"

`methods/gap_map_v1/rubrics/dataset.yaml` declares `none` under its `unstated` tier and `closed` and
`proprietary` under its `proprietary` tier, explicitly, rather than leaving them to
`check_rubric`'s definitional fallback, which resolves those three values, and only those, to a
tier *named* `proprietary`; any other unmapped name abstains. Leaving the values implicit put the local checker and the warehouse in
disagreement without either being wrong on its own terms. The local checker invented
the fallback tier and scored the affected internal-eval products on their `availability` rung
instead; the warehouse joined a real lookup table, found no row for a tier that was never
declared, and suppressed the score. Declaring the three values puts both computations on the same
table and the same answer.

## Caveats — these are editorial choices

The mapping is the analysts' judgment, not a law of nature. Two things to know before you
lean on it:

- **The gradient and the bucket don't perfectly align.** `source_available`, `restricted`,
  and `gated` all share gradient = 2, but bucket differently: `source_available` and `gated`
  are *open-ish* while `restricted` is *closed*. If your visualization shows both a fine
  gradient and a coarse bucket, expect them to disagree at the 2-fill band.
- **Some distinctions collapse.** `open_source` and `open` both map to 5; `documented`
  and `closed` both sit in the closed bucket. That's intentional for the map but may be too
  coarse depending on what you're showing.

If you want a different lens than the published map, you're free to define one — just do it
deliberately and note where it diverges from this table.
