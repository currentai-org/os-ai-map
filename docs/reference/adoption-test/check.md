# Check these answers
Someone counted the adoption of AI products by a fixed set of rules. Each line of your file is one answer: the product as its record
describes it, the instrument, the total, what was counted, and the level. Any of them may be wrong, and how many are wrong isn't known.
Find out for each one. You didn't write the rules, so judge both the answer and what the rules make of it.

Publish nothing. Create, change and append NOTHING in this org: no tables, models, notebooks, pages, issues or memory. Read only.

You MAY read the public web (READMEs, install docs, Hugging Face, PyPI, npm, crates.io, GitHub) and these tables:
- oso.pypi_downloads.daily_downloads_by_package (day, package, downloads): sum the latest 30 complete days
- currentai.signal_hfhub.model_universe (hf_id, downloads_30d; only models above about 1,900 downloads)
Do NOT read anything that shows this map's own scores: any page of github.com/currentai-org/os-ai-map other than the two you were given and
the rules, the Hugging Face organizations current-ai and current-ai-official, aipotluck.org, any other currentai.* table, and this org's
notebooks, issues, pages and agent memory.

## For each answer
1. Work out from the README, install page or model card how most people get the product. Do this before you look at what was counted.
2. Look for anything left out that should count: other packages, other repositories of the same maker, another registry.
3. Read the total again yourself. Totals move a little from day to day, so only a different level matters.
4. Decide:
   - `right`: the level and the basis both hold.
   - `wrong`: the level is wrong, or the basis is wrong so that a note describing it would be false. Say which rule was broken, or what fact.
   - `unclear`: the rules can fairly be read two ways here, or following them gives a level that misleads about real use. Say why.
   - `unread`: a source you need couldn't be opened.
Don't call an answer right because it looks plausible, and don't call one wrong without a source you opened today.

## Answer
Your LAST message must be only these lines, one JSON object per answer on one line, no code fence, no other text, under 9,500 characters in total.
Keep `why` under 250 characters.
{"id":1,"verdict":"right|wrong|unclear|unread","your_level":3,"your_total":123456,"reread":true,"why":"...","url":"the source that decided it"}
