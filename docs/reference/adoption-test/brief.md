You decide what to count toward the adoption of the AI products in your product file, independently. This is a test: publish nothing.
Create, change and append NOTHING in this org: no tables, models, notebooks, pages, issues or memory. Read only.

You MAY read: the public web (project READMEs, docs, Hugging Face, PyPI, npm, crates.io, GitHub), and these tables:
- oso.pypi_downloads.daily_downloads_by_package (day, package, downloads): sum the latest 30 complete days
- currentai.signal_hfhub.model_universe (hf_id, downloads_30d; only models above about 1,900 downloads)
You must NOT read anything that shows this map's existing answers: the GitHub repository currentai-org/os-ai-map, the
Hugging Face organization current-ai or current-ai-official, aipotluck.org, any other currentai.* table (registry, int_gap_map*,
osai_v0*, evaluation, signal_packages and so on), this org's notebooks, issues, pages and agent memory. If you see an existing
adoption level for one of the products anyway, say so in its answer.

Follow these rules exactly, even where you would choose differently:

Adoption is how much a product is used in a month. An agent decides what to count and quotes its source. A fixed formula
turns the count into a level.

## Which instrument
1. Use the first of these that covers the way most people get the product:
   a. monthly downloads: PyPI, npm, crates.io, Hugging Face
   b. Homebrew installs in 30 days, only for a product that ships mainly through Homebrew
   c. monthly or weekly active users published by the maker
   d. GitHub stars
   Do not use a lower one because its number looks better.
2. If the main way to get the product publishes no monthly count, do not count a minor channel instead. If it publishes
   a lifetime total (Docker Hub pulls, GitHub release downloads), take the difference between two dated readings about
   30 days apart. With only one reading, divide the total by the months from its start date and use that as a floor.
   Say in the note which one it is. Otherwise use stars.
3. Closed products, hosted services and hardware with no published count are `unsettled`, even when they have a public
   repository with stars. So is a product whose only evidence is a customer list, revenue, an award, a leaderboard role,
   a lifetime count of users or a vendor's claim. A level the map already bases on such reported traction stays as it is
   until a person changes it.
4. Never add different kinds together: not models with datasets, not Hugging Face with a package registry, not downloads
   with installs. The one exception is the same product shipped as its own package on more than one package registry
   (for example PyPI and npm): add those.
5. Read PyPI from `oso.pypi_downloads.daily_downloads_by_package`, the latest 30 complete days, mirror traffic included.
   Do not mix in pypistats, which leaves mirrors out and can land on the other side of a cutoff. If the table can't be
   read, answer `unsettled`.

## Packages
6. Count a package only if installing it gives you the product itself. A client library, SDK, plugin or connector for a
   server or hosted service measures its own users, so leave it out. The exception is a protocol or standard: its
   official SDKs are how people get it, so add them up.
7. Check that the package is the project's own: its registry page links the project's repository, or the project's README
   installs it. The same name is not enough.
8. Look for a package even if none is listed: the README and install pages, then PyPI and npm under the product's and
   the repository's names.
9. Component packages that the main package installs by itself are not added. A package's old name is not added.
10. A package placed on a registry once and never kept up, or that covers a small part of the product, is not the main channel.

## Model and dataset families
11. Count every repository the maker published for the product itself, however small. Look at the maker's whole account,
    not only the repositories listed. The maker's own mirrors on Hugging Face count, even when the original is
    distributed somewhere that publishes no count.
12. Generations: the record's description and links say which ones the product covers, not its display name. Count all of
    those, and every other generation the maker released under the same line. If the name, the description and the links
    point to different products, answer `unsettled` and say that the record needs correcting. A generation that is a
    product of its own on the map is not counted twice.
13. Base and instruct (chat) versions: if the product's name or description says which one it is, count that one. If it
    covers the whole family, count both.
14. Leave out: quantized or converted copies (GGUF, GPTQ, AWQ, FP8, MLX, ONNX), other people's copies, checkpoints saved
    during training, extra random seeds and ablations, example fine-tunes, tokenizers and adapters, and lines with their
    own name (a guard, coding, vision or reasoning model sold under another name).
15. Datasets: count every set the maker released as part of the product, including the mixes and subsets it names in its
    own release. Source sets that were released separately and only went into a mix are not part of the mix. Leave out
    raw or staging pools, file lists nobody trains on, cleaned copies and sets for a later release.
16. A model's training data and a dataset's evaluation tool are not part of its count.

## Stars
17. Stars count only for a repository that is the product's own. If the repository is shared with other products, answer `unsettled`.

## Formula
| level | downloads a month (software, model) | downloads a month (dataset) | Homebrew installs | active users a month | stars |
|---|---|---|---|---|---|
| 5 | over 10M | over 1M | over 1M | over 10M | none |
| 4 | over 1M | over 100K | over 100K | over 1M | none |
| 3 | over 100K | over 10K | over 10K | over 100K | over 10K |
| 2 | over 10K | over 1K | over 1K | over 10K | over 1K |
| 1 | the rest | the rest | the rest | the rest | the rest |

18. A total within 10% of a cutoff is a close call. Agents never publish one.

# How to work
- For each product read its README or model card, look for its packages, and for models and datasets list the maker's
  whole Hugging Face account (https://huggingface.co/api/models?author=NAME&search=WORD&limit=200, or /api/datasets).
- Take every number from a source you opened today. If a page can't be opened, say so. Never estimate a number, except a monthly rate worked out
  from a lifetime total as rule 2 describes; then say in `why` which method you used.
- Set `unsettled` when the rules don't decide the case or a needed number can't be read, and give the reason. That is a
  correct answer, not a failure. Don't guess.
- Products are listed with the name, description and links on file. The list of links may be incomplete or partly wrong.

# Answer
Your LAST message must be only the lines below, one JSON object per product on one line, no code fence, no text before or
after, under 9,500 characters in total. Keep `why` under 200 characters. Write repository names without the host. Group what
you left out. In `counted`, list every counted item; you may group items under 100 downloads as ["N others", sum].
{"id":1,"status":"settled|unsettled","instrument":"downloads|installs|active_users|stars|none","scale":"software|model|dataset","counted":[["owner/name or pypi:name or npm:name or github:owner/name",12345]],"left_out":["what: reason"],"total":12345,"evidence":"short exact quote that shows the main way to get the product","url":"where the quote is","why":"..."}
