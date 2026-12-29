# Official pages for products with no artifact, 2026-12-29

At `3c533e5`, 201 products declare no artifact in `sources/products/`. This brief proposes an official
page for each one, or says why there isn't one (#1387). The list changes no product, score or schema: product
files have no field for a page yet, so the list waits here until the new file format (#1382) can hold it.

The full list is the sibling file `docs/briefs/2026-12-29-official-pages.csv`, one row per product.

## Result

| Status | Products | Meaning |
|---|---|---|
| `proposed` | 195 | The page opened and is about this product. Any limit is in the row's note |
| `not_opened` | 2 | An address is proposed, but neither check could open it |
| `exception` | 2 | No page of the product's own was found |
| `being_removed` | 2 | A private test set, published nowhere. #1398 removes it from the map |

An independent agent checked 41 of the first list's rows: the 27 whose copies were old or undated, and 14
others. It also checked the 16 rows that were open questions. Its corrections are included. No person has
reviewed a row yet, so the `reviewed` column is empty for a maintainer to fill in.

## Rows that need a decision

| Product | Status | Question |
|---|---|---|
| deepseek-chat | `not_opened` | Someone needs to open chat.deepseek.com in a browser. |
| poe | `not_opened` | Someone needs to open poe.com in a browser. The site does not allow automated reading of it. |
| predibase | `exception` | The product file records that its address now redirects to Rubrik. |
| sarvam-2t | `exception` | Described only in the announcement of the Sarvam 1 model. |

For 15 of the `proposed` rows the product and the company share one home page, because the company is
named after its product or sells little else. Each says so in its note.

`anthropic-internal-coding-evals` and `openai-internal-evals` need no decision: neither is published anywhere,
so neither can have an artifact, and #1398 removes both.

## Products that are ending

The vendor pages of nine products announce an end or a deprecation. The product files now record what
those pages say. No score changed.

| Product | What the vendor's page says | Source | Copy read | Recorded |
|---|---|---|---|---|
| amazon-q-developer | Support for the IDE plugins ends on April 30, 2027 | https://aws.amazon.com/q/developer/ | saved, 2026-12-20 | Description. The date covers the plugins only, so no end date |
| codestral | Version 25.08 deprecated on November 30, 2026, retires on December 31, 2026 | https://docs.mistral.ai/models | saved, 2026-12-29 | `end_of_life` and description |
| fireworks-fine-tuning | Managed training is paused and accepts no new jobs. No date | https://docs.fireworks.ai/fine-tuning/fine-tuning-models | live | Already in the description |
| gpt-4-1 | Shuts down in the API on January 14, 2027 | https://developers.openai.com/api/docs/deprecations | saved, 2026-12-29 | `end_of_life` and description |
| gpt-5 | The original GPT-5, mini, nano and pro shut down in the API on December 11, 2026. Later models in the line continue | https://developers.openai.com/api/docs/deprecations | saved, 2026-12-29 | Description. The line continues, so no end date |
| mistral-fine-tuning-api | Deprecated and no longer actively supported. No date | https://docs.mistral.ai/resources/deprecated/finetuning | live | Already in the description |
| openai-evals-api-dashboard | Shut down on November 30, 2026 | https://developers.openai.com/api/docs/deprecations | saved, 2026-12-29 | `end_of_life`, marked ended, and description |
| openai-fine-tuning-api | Shut down on December 15, 2026 | https://developers.openai.com/api/docs/deprecations | saved, 2026-12-29 | `end_of_life`, marked ended, and description, which had said January 6, 2027 |
| snowflake-cortex-fine-tuning | Deprecation is scheduled for the first quarter of 2027 | https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-finetuning | saved, 2026-12-28 | Description. No exact day, so no end date |

`openai-evals-api-dashboard` and `openai-fine-tuning-api` are also marked as `ended`, because OpenAI says
both have shut down. They stay on the map and keep their scores. They leave the active count, their
categories' stage and routine checks. No stage or gap moves.

The capability evidence for `openai-fine-tuning-api` no longer says that jobs run until January 6, 2027.
Its score of 4 was looked at again and stays: a maintainer ruled on November 16, 2026 (#1073) that a service
winding down is not a reason to lower it, and no page read shows that the documented methods were recorded
wrongly. `amazon-bedrock-custom-models-fine-tuning` is still scored one step below it, so that comparison
now rests on an ended product. Its verification hold already covers the question.

## How the pages were chosen and read

- Pages already cited in a product's score file came first, and 132 of the 201 rows use one. The rest
  came from the vendor's own site or a search limited to it.
- A product page was preferred over documentation, and documentation over an announcement.
- `artifact_type` is `model` for a product of type `model` and `homepage` for everything else.
- Each page was read by a fetch tool that summarizes the page, not in a browser. It often returns a
  stored copy, so `page_read` is the date of the copy that was read. 21 copies are from before December,
  and 6 have no date.
- The notes report what the page said when read. No quote or content hash was recorded, so a row is not
  evidence for a score.
