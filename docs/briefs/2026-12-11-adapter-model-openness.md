# Adapter-based models: how an adapter release is recorded and scored, 2026-12-11

This brief prepares a general ruling on models that ship as an adapter. An adapter here means LoRA
or other parameter-efficient weights that load onto a base model distributed separately. Today
the map records the two such products it holds in two different ways. The automated
re-verification added in #1165 also reads one of them as contradicting its own record. The brief
proposes one rule for both, set out under [Decisions requested](#decisions-requested). It changes
no score, record, recipe or category. Like the other records in `docs/briefs/`, it describes the
state on the date above and gets refreshed by a new brief, not edited.

Every fact about a product is quoted from its score file on `main` at `ef2768e0`, or from the
Hugging Face model API read on 2026-12-11.

## The short answer

An adapter that loads onto a downloadable base lets anyone run the tuned model locally. That is
the question the model ladder asks of `weights`, so the answer should be "open" in substance. It
should be recorded under its own value, though, so that readers and the automated check both know
the release is an adapter rather than full weights. The recommendations:

- Add `adapter` to the model ladder's `weights` values. It scores like `open`, so no score moves.
- Make the license the more restrictive of the adapter's and the base's.
- Cite the base's own record as evidence.
- Keep the identity boundary on whose model line it is, not on the file format.

## What the corpus holds

Of the 463 Hugging Face model records fetched this week for #1165's measurement and its follow-ups, two ship adapter files only. Both are
products in `safeguards`, which extends the shared model ladder (`sources/rubrics/model.yaml`).

| | Zentropi CoPE (`zentropi-cope`) | NVIDIA Aegis guard (`aegis-guard`) |
|---|---|---|
| Adapter repository | `zentropi-ai/cope-a-9b` | `nvidia/Aegis-AI-Content-Safety-LlamaGuard-Defensive-1.0` |
| Files | `adapter_config.json`, `adapter_model.safetensors`, `LICENSE.md`, `README.md` | `adapter_config.json`, `adapter_model.safetensors`, `README.md` |
| Adapter gate | `auto` (contact-information form) | none |
| Adapter license | `zentropi-openrail-m` (`permissive_non_osi`) | Llama 2 Community (`use_bounded`) |
| Base it loads on | `google/gemma-2-9b`, gate `manual`, `license: gemma` (`use_bounded`) | `meta-llama/LlamaGuard-7b`, gate `manual`, `license: llama2` (`use_bounded`) |
| Recorded `weights` | `open`, raw `zentropi-ai/cope-a-9b on HF` | `adapter-open`, raw `adapter-open(HF) but base LlamaGuard gated via Meta access` |
| Recorded license | `zentropi-openrail-m` only | Llama-2-Community |
| Openness | 3 / `open_weights` | 3 / `open_weights` |

NVIDIA also publishes a sibling adapter, `…-Permissive-1.0`, of the same shape; the product
declares only the Defensive one.

The discovery producer has judged 85 candidates since it went live. None is an adapter by name
or description. Its revision 6 tells the LLM to park "an adapter such as a LoRA" that exists to
accompany another model.

## What the rules say today

- **The ladder's question.** `weights` asks "Are the tuned model weights downloadable and
  runnable locally?", with the values `open`, `closed` and `pending`. The formula's only `weights`
  rung is `closed`, which scores 1. Every other value falls through to the license rungs. That is
  why `adapter-open`, a value the ladder does not list, scores the same as `open`.
- **Gates.** A gate is friction, not a cap on who may use the weights or at what scale
  (`docs/reference/openness.md`). Both bases' manual gates therefore leave them downloadable.
- **Licenses.** R-2026-10-08-za ruled that a base's license restriction travels to a fine-tune
  (`vibethinker`). Nothing extends that to an adapter, whose user must also download and accept
  the base's license to run it. Neither record lists its base's license.
- **Identity.** media_generation's contested ruling (3) holds that "adapters and derivative
  checkpoints are not products": Civitai LoRAs and merges, ControlNet, custom-node packs. The
  resolution ledger applies it as the `adapters-and-derivative-checkpoints` boundary, most
  recently to Huihui's refusal-removed Qwen4 in #1151. The #1151 review drew the line at whether
  the publisher delivers a distinct model with a capability proposition of its own. CoPE and
  Aegis are each the publisher's own named model, a content-policy evaluator and a content-safety
  classifier, that happen to ship as adapters.
- **Automated confirmation.** #1165 confirms `weights: open` from a Hub record only when the file
  list holds full weights. An adapter-only list is a disagreement, so CoPE goes to the agent leg
  on every run. Aegis's `adapter-open` is a value the check does not read, so it abstains every
  run. Neither can be re-dated automatically, and neither outcome reflects an actual change.

## Options for the record

| | How it is recorded | For | Against |
|---|---|---|---|
| A | `weights: open`, with the detail naming the adapter and base | No vocabulary change | The automated check would have to read the detail's prose to tell an adapter from full weights. A reader of `weights: open` cannot tell either. |
| B | `weights: adapter`, defined below | Machine-readable. The check confirms on an adapter file list without reading prose, and `aegis-guard`'s `adapter-open` normalizes to it. | A new vocabulary value, on two products |
| C | Cap an adapter below full weights | None found | The ladder has no reason to rank a runnable adapter on a downloadable base below a merged checkpoint of the same model. Both give the user the same model under the same terms. |

## Decisions requested

1. **Does an adapter release answer the `weights` question?** I'd say yes, when the base it loads
   onto can be downloaded, gated or not. It would be `closed` when the base cannot be downloaded,
   because then nobody can run the tuned model. Agree?
2. **How is it recorded?** I'd say option B: add `adapter` to the model ladder's `weights`
   values, meaning "downloadable adapter weights that load onto a named base whose weights are
   downloadable". It scores like `open` with no formula change, because only `closed` has a rung.
   The weights detail names the base repository. Agree?
3. **Which license governs?** I'd say the more restrictive of the adapter's and the base's,
   extending R-2026-10-08-za from fine-tunes to adapters. Both licenses are recorded. For CoPE
   that adds Gemma-License (`use_bounded`). For Aegis it changes nothing, since the adapter and
   base share Llama 2 Community. Neither score moves: `permissive_non_osi` and `use_bounded` both
   land on 3 here. Agree?
4. **What does the automated check accept?** I'd say a Hub record holding only adapter files
   confirms `weights: adapter`, and never confirms `open`. A record that now holds full merged
   weights abstains, leaving the change for a person. The base's own record is cited under
   `weights` and confirmed like any other record, so the base's availability is checked too. This
   keeps an adapter from confirming a full-weights claim, which is the CoPE disagreement #1165
   found. Agree?
5. **When is an adapter a product?** I'd say the boundary stays on whose model line it is, not on
   the file format:
   - a publisher's own named model with a capability of its own is a product, even when it ships
     as an adapter (CoPE, Aegis);
   - an adapter a third party publishes onto another vendor's line is not (Civitai LoRAs,
     LightX2V's distillation LoRA for MiniMax-H3), and neither is one that accompanies a product
     already on the map.

   This states media_generation's ruling (3) and the producer's revision 6 wording as one rule
   rather than changing either. Agree?

## If adopted

These are the edits the ruling would carry, each in its own PR:

- `sources/rubrics/model.yaml`: the `adapter` value and an evidence line. Plus a short
  "Adapters" passage in `docs/reference/openness.md` for decisions 1 to 3, and a line in
  `docs/reference/identity.md` for decision 5.
- `zentropi-cope`:
  - `weights: adapter`, with the detail naming `google/gemma-2-9b`;
  - Gemma-License added beside `zentropi-openrail-m`;
  - the base's Hub record cited under `weights`.
- `aegis-guard`: `adapter-open` becomes `adapter`, with `meta-llama/LlamaGuard-7b` named and
  cited.
- `build/reverify.py`:
  - `adapter` joins the values the Hub record check reads, with decision 4's behavior;
  - `tests/test_reverify.py` stops listing `adapter-open` among the values the check does not
    read;
  - platform producer revision 7 ports the same rule.

The map's openness scores, classes and category stages are unchanged by all of it.
