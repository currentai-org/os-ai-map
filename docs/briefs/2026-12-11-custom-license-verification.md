# Custom licenses on Hugging Face records: what the freshness check can confirm, 2026-12-11

This brief answers one question from the 2026-12-11 freshness work: can the automated
re-verification (`build/reverify.py`) confirm more products by reading the custom license a
Hugging Face record names? #1165 suggested it could, because 72 products were one source short of
re-dating and a Hub record tagged `license: other` was a common blocker. The brief measures that
claim, separates a matching license label from a confirmation of the license's terms, and records
the one fix the measurement supports. Like the other records in `docs/briefs/`, it describes the
state on the date above and is refreshed by a new brief, not edited.

The measurement uses the 339 products that cite a Hugging Face model or dataset record, with all
1,423 of their openness sources fetched at 15:28 UTC on 2026-12-11. Code is `main` at `ef2768e0`
plus #1169.

## The short answer

- **Custom licenses are a small lever.** Of the 69 products one source short today, 3 are held
  back by a custom-license Hub record. Matching the record's `license_name` would re-date none of
  them on exact names, and at most 2 even with nine curator aliases. One of those 2 would be a
  false confirmation.
- **A Hub license slug was being misread, and that is fixed here.** The check compared the Hub's
  `llama2` and `llama3.1` slugs with the recorded license without the `huggingface:` alias group
  that `sources/signal_routing.yaml` declares and that `build/license_rows.py` already reads.
  Three false refutations on two products (`aegis-guard`, `llama-guard`) go away, and both
  products become re-datable. No product loses re-datability, and no license id any product's
  export accepts today is dropped.
- **A matching label is not a reading of the terms.** The check can confirm that a record still
  carries the recorded license's name. Only the license document itself can show that the terms
  are unchanged.
- **The bigger lever is elsewhere.** On 15 of the 69, the blocker is a Hub record whose `weights`
  check abstains. On 7 of the 8 examined, that is only because the cited URL's `expand[]=` query
  leaves out the `private` and `disabled` fields.

## Recount

| | Products |
|---|---|
| Citing a Hub model or dataset record | 339 |
| Re-datable before this change | 142 |
| Re-datable with the Hub-slug fix | 144 |
| Still blocked | 195 |
| One source short (before the fix) | 69 |

#1165 reported 72 one source short. Its final checks, which read the fields of an unchanged Hub
record, held three more products back, so the count is 69 on today's `main`.

## What holds back the 69

The failing dimension of each product's one remaining source:

| Source | Dimension | Why it fails | Products |
|---|---|---|---|
| Hub model record | `weights` | The access check abstains | 15 |
| GitHub API or page | any | This session's requests were refused (HTTP 403), which says nothing about the source | 12 |
| Hub dataset record | `license` | The card's tag differs from the curated license, which abstains by design | 11 |
| Hugging Face web page | `documentation`, `data`, `license`, `availability` | No structured check; the `shows` quote failed | 8 |
| Hub model record | `license` | Custom or missing license | 4 |
| Hub listing | `license`, `weights` | A listing is many artifacts; compound license | 4 |
| Hub model record | `code`, `data` | No structured check for that dimension | 3 |
| Hub model or dataset record | `license`, `availability` | Compound recorded license; dataset access abstains | 5 |
| Other pages | `license`, `documentation` | The `shows` quote failed | 3 |
| Hub model record | `license` | Refuted: `llama-guard` is a misread slug fixed here, and `higgs-audio` cites another checkpoint | 2 |
| Hub dataset record | `data` | No structured check | 2 |

Of the 4 custom-or-missing license blockers, `omnivoice` has no license field at all. That leaves
`alphagenome`, `xtts` and `hunyuan`.

## The custom-license records

Across all 195 blocked products, 45 blocking Hub model records are tagged `license: other`. Such a
record names its license in `cardData.license_name`, a slug the uploader writes freely, and may
link the terms in `cardData.license_link`. The 29 distinct records whose recorded license is a
single name fall into four groups:

| Group | Records | Examples (`license_name` → recorded) |
|---|---|---|
| The name is the recorded license | 9 | `nvidia-open-model-license` → `NVIDIA-Open-Model-License`; `fair-noncommercial-research`; `moondream-model-license-1.0`; `zentropi-openrail-m` |
| The name needs an alias a curator would declare | 13 | `alphagenome` → `AlphaGenome-Model-Terms`; `deepseek` → `DeepSeek-Model-License`; `tencent-hunyuan-community` → `Tencent-Hunyuan-Community-License`; `lfm1.0` → `LFM-Open-License-1.0`; `llama4` → `Llama-4-Community` |
| The name lacks the version the record pins | 1 | `coqui-public-model-license` → `Coqui-Public-Model-License-1.0.0` |
| The name and the record name different things, or the record holds a class, not a name | 6 | `tencent-hunyuan-a13b` → `Apache-2.0`; `bria-fibo-edit` → `CC-BY-NC-4.0`; `apache-2.0` → `Proprietary` (Qwen3-Omni); `amazon-service-terms` → `proprietary`; `nsclv1` → `NVIDIA-License` |

### Measured effect of reading `license_name`

| Rule | Sources confirmed | Products re-datable |
|---|---|---|
| The Hub-slug fix (this PR) | +4 | 144 (+2) |
| Plus an exact `license_name` match | +9 more | 144 (+0) |
| Plus nine curator aliases, including the unversioned Coqui name | — | 146 (+2: `alphagenome`, `xtts`) |

Exact name matches land on products held back by another source as well. The aliases reach
`alphagenome` and `xtts`, and the `xtts` confirmation would be wrong in the sense below: the card
says "Coqui Public Model License" without a version, and the record says 1.0.0.

## A matching label and the terms are different evidence

The check can establish three different things about a license:

1. **A Hub slug or SPDX id matches** (`apache-2.0`, `llama3.1`). The id names one fixed license
   text, so a match corroborates the recorded license. It still does not show the record's
   qualifier is current, such as an exception or a threshold in `detail`. #1163 and #1165 confirm
   on this basis, and so does this PR's fix.
2. **A `license_name` matches.** That confirms the label only. An unversioned name can stay the
   same while the publisher revises the text behind it, so the match says nothing about the
   terms. NVIDIA publishes an Open Model License and a separate Open Model Agreement, the Coqui
   name above drops the version, and two records name a different product's license
   (`bria-fibo-edit` on RMBG-2.0). If name matching is added later, it should be reported apart
   from slug matches, labeled "license name matches; terms not re-read", and it should never
   refute.
3. **The terms are unchanged.** Only the license document shows this: the `license_link` target or
   a cited `LICENSE` file, read on the direct-document path, by digest or by the curator's `shows`
   quote. `sources/signal_routing.yaml` already keeps license documents off the metadata path for
   this reason. Today that path is weak for the largest publisher: the NVIDIA agreement pages that
   `nemotron-omni`, `nemotron-vl` and `personaplex` cite have changed since they were recorded, and
   their `shows` quotes no longer match.

## Findings for a curator

The custom-license read turned up records that disagree with what the score cites. These are
reported here, not changed:

- **`hunyuan`** records `Apache-2.0(OSI)`. The cited `tencent/Hunyuan-A13B-Instruct` card names
  `tencent-hunyuan-a13b` and links its own LICENSE in the Hunyuan-A13B repository.
- **`qwen-omni`** records `Proprietary` for Qwen3.5-Omni but cites the open
  `Qwen/Qwen3-Omni-30B-A3B-Instruct` record, which names `apache-2.0`.
- **`rmbg`** cites `briaai/Fibo-Edit-RMBG`, whose card names `bria-fibo-edit` and links CC BY-NC 4.0.
  The recorded license is RMBG-2.0's CC-BY-NC-4.0.
- **`canary`, `moshi`, `glm`, `higgs-audio` and `roblox-voice-safety-classifier`** cite a
  different checkpoint from the one their recorded license describes, and that checkpoint carries
  a different license. These refutations are correct and stay.

## Decisions requested

1. **Merge the Hub-slug fix** in this PR. It is a label check of the first kind above.
2. **Do not add `license_name` matching now.** On today's data it re-dates at most one product
   correctly, and it would need a new platform producer revision to stay in parity.
3. **Look next at the `weights` abstentions on `expand[]=` records.** 15 of the 69 products are held
   back there. Deciding whether an anonymous HTTP 200 may stand in for an omitted `private: false`
   is a separate ruling, and it isn't part of this PR.
