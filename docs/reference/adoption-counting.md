# Draft rules: what counts toward adoption

Adoption is how much a product is used in a month. Decide WHAT to count. A fixed formula turns the count into a level.

## Which instrument
1. Use the first of these that covers the way most people get the product:
   a. monthly downloads: PyPI, npm, crates.io, Hugging Face
   b. Homebrew installs in 30 days, only for a product that ships mainly through Homebrew
   c. monthly or weekly active users published by the maker
   d. GitHub stars
   Do not use a lower one because its number looks better.
2. If the main way to get the product publishes no monthly count, do not count a minor channel instead. Use stars.
   Lifetime totals (Docker Hub pulls, GitHub release downloads) are not monthly counts. Mention them, but do not count them.
3. Closed products, hosted services and hardware with no published count are `unsettled`. So is a product whose only
   evidence is a customer list, revenue, an award, a lifetime total or a vendor's claim without a monthly number.
4. Never add different kinds together: not models with datasets, not Hugging Face with a package registry, not downloads
   with installs. The one exception is the same product shipped as its own package on more than one package registry
   (for example PyPI and npm): add those.

## Packages
5. Count a package only if installing it gives you the product itself. A client library, SDK, plugin or connector for a
   server or hosted service measures its own users, so leave it out.
6. Check that the package is the project's own: its registry page links the project's repository, or the project's README
   installs it. The same name is not enough.
7. Look for a package even if none is listed: the README and install pages, then PyPI and npm under the product's and
   the repository's names.
8. Component packages that the main package installs by itself are not added. A package's old name is not added.
9. A package placed on a registry once and never kept up, or that covers a small part of the product, is not the main channel.

## Model and dataset families
10. Count every repository the maker published for the product itself, however small. Look at the maker's whole account,
    not only the repositories listed.
11. Generations: count all generations released under the product's name. Two exceptions: the product's name itself
    carries a version (Falcon 3, Evo 2), then count that version only; or the generation is a separate product with its
    own name.
12. Base and instruct (chat) versions: if the product's name or description says which one it is, count that one. If it
    covers the whole family, count both.
13. Leave out: quantized or converted copies (GGUF, GPTQ, AWQ, FP8, MLX, ONNX), other people's copies, checkpoints saved
    during training, extra random seeds and ablations, example fine-tunes, tokenizers and adapters, and lines with their
    own name (a guard, coding, vision or reasoning model sold under another name).
14. Datasets: count every set the maker released as part of the product, including the mixes and subsets it names in its
    own release. Leave out raw or staging pools, file lists nobody trains on, cleaned copies and sets for a later release.
15. A model's training data and a dataset's evaluation tool are not part of its count.

## Stars
16. Stars count only for a repository that is the product's own. If the repository is shared with other products, answer `unsettled`.

## Formula
| level | downloads a month (software, model) | downloads a month (dataset) | Homebrew installs | active users a month | stars |
|---|---|---|---|---|---|
| 5 | over 10M | over 1M | over 1M | over 10M | none |
| 4 | over 1M | over 100K | over 100K | over 1M | none |
| 3 | over 100K | over 10K | over 10K | over 100K | over 10K |
| 2 | over 10K | over 1K | over 1K | over 10K | over 1K |
| 1 | the rest | the rest | the rest | the rest | the rest |

17. A total within 10% of a cutoff is a close call and is never published from one reading.
