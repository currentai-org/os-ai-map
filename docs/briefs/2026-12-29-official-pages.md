# Official pages for products with no artifact, 2026-12-29

At `3c533e5`, 201 products declare no artifact in `sources/products/`. This brief proposes an official
page for each one, or says why there isn't one (#1387). It changes no product, score or schema: product
files have no field for a page yet, so the list waits here until the new file format (#1382) can hold it.

The full list is the sibling file `docs/briefs/2026-12-29-official-pages.csv`, one row per product.

## Result

| Status | Products | Meaning |
|---|---|---|
| `proposed` | 185 | The page opened and is about this product |
| `check` | 10 | The page opened but covers more or less than the product |
| `not_opened` | 2 | The likely page could not be opened, so it is unconfirmed |
| `exception` | 4 | No page of the product's own was found |

No row has been reviewed by a person yet. The `reviewed` column is empty for a maintainer to fill in.

## Rows that need a decision

| Product | Status | Question |
|---|---|---|
| apheris-networks | `check` | Each network has its own page and none covers them all. Is the AI Structural Biology page acceptable? |
| fireworks-inference | `check` | The page covers the whole Fireworks platform. Is it specific enough? |
| github-copilot-ide | `check` | It has the same page as github-copilot. Can two products share one? |
| gpt-6 | `check` | The page introduces the Astra tier only. Is it acceptable for the family? |
| grok | `check` | The page covers one Grok 4.20 variant only. Is it acceptable for the line? |
| huawei-ascend-950 | `check` | The page covers the 950PR and not the 950DT. |
| ibm-spyre | `check` | The page covers IBM Z and LinuxONE and not Power. |
| o-series | `check` | The page covers o3, and o4-mini has its own page. |
| te-hiku-media-reo-maori-corpus | `check` | The page describes the recording project and not the whole corpus. |
| together-inference-engine | `check` | The page covers the inference services without using this product name. |
| deepseek-chat | `not_opened` | Someone needs to open chat.deepseek.com in a browser. |
| poe | `not_opened` | Someone needs to open poe.com in a browser. The site does not allow automated reading of it. |
| anthropic-internal-coding-evals | `exception` | A private test set. The row holds the public document its score file cites. |
| openai-internal-evals | `exception` | A private test set. The row holds the public document its score file cites. |
| predibase | `exception` | The product file records that its address now redirects to Rubrik. |
| sarvam-2t | `exception` | Described only in the announcement of the Sarvam 1 model. |

For 15 of the `proposed` rows the product and the company share one home page, because the company is
named after its product or sells little else. Each says so in its note.

## Products that are ending

Some pages carry a notice that the product file does not record as `end_of_life`. This brief changes none
of them.

| Product | What the vendor's page says |
|---|---|
| amazon-q-developer | Support for the IDE plugins ends on April 30, 2027 |
| codestral | Codestral 25.08 has been deprecated since November 30, 2026 |
| fireworks-fine-tuning | Managed training is paused and accepts no new jobs |
| gpt-4-1 | Shuts down in the API on January 14, 2027 |
| gpt-5 | The original GPT-5 shut down in the API on December 11, 2026. The product also covers later GPT-5 releases, which were not checked |
| mistral-fine-tuning-api | Deprecated and no longer actively supported |
| openai-evals-api-dashboard | Shut down on November 30, 2026 |
| openai-fine-tuning-api | Shut down on December 15, 2026. The product file says existing customers can create jobs until January 6, 2027 |
| snowflake-cortex-fine-tuning | Deprecation is scheduled for the first quarter of 2027 |

The two OpenAI model dates come from https://developers.openai.com/api/docs/deprecations, and the rest
from the page in each product's row.

## How the pages were chosen and read

- Pages already cited in a product's score file came first, and 135 of the 201 rows use one. The rest
  came from the vendor's own site or a search limited to it.
- A product page was preferred over documentation, and documentation over an announcement.
- `artifact_type` is `model` for a product of type `model` and `homepage` for everything else.
- Each page was read by a fetch tool that summarizes the page, not in a browser. It often returns a
  stored copy, so `page_read` is the date of the copy that was read. 21 copies are from before December,
  and 6 have no date. Those rows are the ones most worth opening again.
- The notes report what the page said when read. No quote or content hash was recorded, so a row is not
  evidence for a score.
