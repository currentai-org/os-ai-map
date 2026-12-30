# Official pages for products with no artifact, 2026-12-29

At `3c533e5`, 201 products declare no artifact in `sources/products/`. This brief proposes an official
page for each one, or says why there isn't one (#1387). The pages a maintainer has accepted are now
artifacts in `data/products/` (#1388).

The full list is the sibling file `docs/briefs/2026-12-29-official-pages.csv`, one row per product.

## Result

| Status | Products | Meaning |
|---|---|---|
| `proposed` | 197 | The page is about this product. Any limit is in the row's note |
| `exception` | 2 | No page of the product's own was found |
| `removed` | 2 | A private test set, published nowhere. #1398 removed it from the map |

An independent agent checked 41 of the first list's rows: the 27 whose copies were old or undated, and 14
others. It also checked the 16 rows that were open questions. Its corrections are included.

## Review

On 2026-12-29 a maintainer decided the 57 rows that raised a question, and `reviewed` holds that date for
them. The maintainer decided each group from a written summary with links, and opened two of the pages,
chat.deepseek.com and poe.com.

| Rows | Question | Decision |
|---|---|---|
| 15 | The product and the company share one home page, because the company is essentially its product | The page counts |
| 21 | The page doesn't use our name for the product, often because the vendor renamed it | The page counts. Our own names are unchanged |
| 9 | The page covers one version, one part or something next to the product | Accepted |
| 7 | The page is an announcement, article or datasheet | Accepted, as the best page found |
| 1 | `ragaai-catalyst`: the documentation opens, but the service address did not respond | Accepted. Whether the product has ended is a separate question |
| 2 | `deepseek-chat` and `poe`: automated reading failed | Accepted |
| 2 | `predibase` and `sarvam-2t` have no page of their own | Kept as exceptions, with no artifact |

Of the 55 pages accepted in that table, 22 had been read only as copies from before 2026-12-29. After the
decision an agent read all 22 again that day. Each opened and still covers the same product. Google had moved
two, `gemini-flash` and `gemini-pro`, from ai.google.dev to aistudio.google.com, so those rows have the new address.

The maintainer accepted the other 142 rows as one batch on the same day, not one by one, and asked for a
spot check of the remainder. The 72 that had been read only as older or undated copies were chosen for it, and an
agent tried to read each again on 2026-12-29:

| Rows | Result |
|---|---|
| 66 | The page opened, covers the product and shows no new problem. For `apple-core-ml-runtime` only the title could be read |
| 4 | `github-copilot`, `intel-gaudi-3`, `pipedream` and `wikidata`: only a stored copy could be read, so the live page is not confirmed. Accepted with that limit |
| 2 | `cursor` and `snorkel-flow`: raised a question, then accepted by a maintainer the same day |

- `cursor`: the live page says "Cursor is now Grok Build". The [announcement](https://grok.com/news/cursor-is-now-grok-build),
  dated 2026-11-30, combines the two products, and Grok Build already has its own entry on the map.
  The maintainer kept both entries and accepted cursor.com as Cursor's page.
- `snorkel-flow`: the documentation can't be read automatically, and the company's home page no longer names the
  product. The maintainer opened the documentation in a browser, and it still names the platform.

The other 70 were read on 2026-12-29 for the first list, live or as a same-day copy.

`anthropic-internal-coding-evals` and `openai-internal-evals` need no decision: neither is published anywhere,
so neither can have an artifact, and #1398 removed both.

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
both have shut down (R-2026-12-14-a). They stay on the map, and leave the active count (1,392 to 1,390),
their categories' stage and routine checks. No stage or gap moves. The ruling keeps an ended product's scores
and evidence as they were, so the fine-tuning API's capability evidence still gives the earlier date of
January 6, 2027.

## How the pages were chosen and read

- Pages already cited in a product's score file came first, and 132 of the 201 rows use one. The rest
  came from the vendor's own site or a search limited to it.
- A product page was preferred over documentation, and documentation over an announcement.
- `artifact_type` is `model` for a product of type `model` and `homepage` for everything else.
- Each page was read by a fetch tool that summarizes the page, not in a browser. It often returns a
  stored copy, so `page_read` is the date of the copy that was read. For the rows read again on 2026-12-29
  it is that day.
- The notes report what the page said when read. No quote or content hash was recorded, so a row is not
  evidence for a score.
