# What counts toward adoption

**Status:** accepted. It decides what to count, for agents and people alike. It turns nothing automatic on: an agent's
decision still reaches the map through a person until ADR-007 lists adoption as a tested kind of decision.
[The adoption guide](adoption.md) explains the axis. Where the two disagree, the guide and the
[rulings log](../rulings/log.yaml) win until this file is corrected.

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
   30 days apart. With only one reading, an agent answers `unsettled`: the average since release says nothing certain
   about the latest month. The one exception is a lifetime total below the cutoff for level 2, which makes level 1
   certain. A person may still use the lifetime average as [the adoption guide](adoption.md) describes. If it publishes
   neither, use stars.
3. Closed products, hosted services and hardware with no published count are `unsettled`, even when they have a public
   repository with stars. So is a product whose only evidence is a customer list, revenue, an award, a leaderboard role,
   a lifetime count of users or a vendor's claim. A level the map already bases on such reported traction stays as it is
   until a person changes it. This is where an agent stops. A person may still set a level from a cumulative count of
   people or accounts, as R-2026-12-20-b allows.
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
    those, and every other generation the maker released under the same line. A display name that names only the newest
    generation is not a conflict. If the description and the links point to different products, answer `unsettled` and say
    that the record needs correcting. A generation that is a product of its own on the map is not counted twice.
13. Base and instruct (chat) versions: if the product's name or description says which one it is, count that one. If it
    covers the whole family, count both.
14. Count the maker's own copies at full precision in every format it ships (GGUF, MLX or ONNX, for example). Leave out:
    quantized copies (such as GPTQ, AWQ, FP8 or a Q4 GGUF), other people's copies, checkpoints saved during training,
    extra random seeds and ablations, example fine-tunes, tokenizers and adapters, and lines with their own name (a guard,
    coding, vision or reasoning model sold under another name).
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

## Changing a level the map already has
19. Agents never lower a level. A lower count is recorded, and a person decides once it has lasted eight weeks
    (R-2026-12-07-b in `docs/rulings/log.yaml`).
20. Agents never swap one instrument for another, such as stars for downloads. That is a question of what to count, so it
    goes to a person.
21. A higher level from an agent needs the same result in two readings at least a week apart. A person correcting a record
    that left out a package or repository doesn't have to wait.
