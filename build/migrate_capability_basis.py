"""Relabel `capability.basis` so `benchmark` means a measured result, whoever reported it.

## The contract this implements

**Old.** `benchmark` was defined as "a published number", and the corpus applied it two ways.
Vendor-reported measurements were labeled `benchmark` in some categories (self-reported WER in
`speech_audio`, a vendor's own MTEB table in `embeddings_retrieval`, Pinecone's load test in
`storage`) and `feature_matrix` in others, where the note discounted the figure for coming
from the vendor (`google-cloud-tpu-inference`, `together-inference-engine`). A few records
without any measurement carried `benchmark`, while their peers with the same evidence carried
`feature_matrix`.

**New** (docs/reference/capability.md, "`basis`: five genuinely different instruments").
`benchmark` applies when the band rests on an empirical result measured on a workload: an eval
score, a leaderboard placement, throughput or latency on a stated model and hardware. Who ran
it does not decide the label. A specification figure (peak FLOPS or TOPS, memory bandwidth,
parameter count, a feature list) is not a measurement, so a band read off one stays
`feature_matrix`, and so does a band placed without any measurement. Where a block cites both,
the label follows what the band rests on. Independence is a separate question about the
strength of the evidence and is not encoded in `basis`.

**The mapping.** `RELABEL` lists every record the census found labeled against that contract,
with the old label, the new one, and the evidence the band rests on. The census read every
capability block, not a keyword scan; records whose band mixes a measurement with a feature
judgment so that the deciding instrument is unclear are left as they are and listed in the
pull request for a decision rather than relabeled here.

Nothing else moves. Score, relation, peer, comparison, confidence, value, note, sources and
dates are untouched, and `basis_detail` is kept: every listed record's already names the
instrument it used. Each edit goes through `build/components.set_field`, which re-parses the
file and refuses to write unless only `capability.basis` changed; a corpus file is never
loaded and dumped. A record whose current basis is neither the old nor the new label is
refused, because the census no longer describes it. Idempotent: a second run finds nothing
to do and exits 0.

## What the relabel changes downstream

`reverify.MACHINE_REDATABLE_CAPABILITY_BASES` lets the machine lane re-date `feature_matrix`
and `training_value` bands and leaves `benchmark` to the agent lane. A record moved to
`benchmark` is re-dated only by a read from now on; one moved to `feature_matrix` becomes
eligible for the machine lane under the lane's other conditions. No gate reads `basis`
otherwise, outside `language_specific_eval_sets`.

Usage:
    uv run python -m build.migrate_capability_basis            # dry run: the plan and distributions
    uv run python -m build.migrate_capability_basis --write    # rewrite the files
"""

from __future__ import annotations

import argparse
import copy
import sys
from collections import Counter
from pathlib import Path

import yaml

from build.components import set_field

ROOT = Path(__file__).resolve().parents[1]

AXIS = "capability"
KEY = "basis"

#: slug -> (old basis, new basis, what the band rests on). Each entry restates what the
#: record's own value, note and sources already say; this migration researches nothing.
RELABEL: dict[str, tuple[str, str, str]] = {
    # --- vendor-reported measurements labeled feature_matrix ---
    "google-cloud-tpu-inference": (
        "feature_matrix", "benchmark",
        "Google's measured JetStream/Pathways throughput, 1,703 tokens/s on Llama 3.1 405B on "
        "Trillium multi-host, and about 3x the inference per dollar of TPU v5e",
    ),
    "together-inference-engine": (
        "feature_matrix", "benchmark",
        "Together's FlashAttention-4 kernel benchmarks on B200 (1.1-1.3x cuDNN, 2.1-2.7x "
        "Triton) and ATLAS's measured up-to-4x inference speedup",
    ),
    "sambanova-cloud": (
        "feature_matrix", "benchmark",
        "SambaNova's SN40L throughput benchmark (129, 457 and 1,042 output tokens/s on Llama "
        "3.1 405B, 70B and 8B) and Artificial Analysis's provider speed measurements",
    ),
    # --- no measurement at all, labeled benchmark ---
    "dia": (
        "benchmark", "feature_matrix",
        "no leaderboard entry and no shared-test-set result; placed at melotts, which records "
        "the same evidence as feature_matrix",
    ),
    "orpheus-tts": (
        "benchmark", "feature_matrix",
        "no leaderboard entry and no shared-test-set result; placed at melotts, which records "
        "the same evidence as feature_matrix",
    ),
    "pythia": (
        "benchmark", "feature_matrix",
        "the suite's research design as the paper and card describe it; the note states that no "
        "benchmark measures it against current models",
    ),
}


def migrate_text(text: str, old: str, new: str) -> str | None:
    """The file text with `capability.basis` moved from `old` to `new`, or None when it is
    already `new`. Raises ValueError for any other current value, and on any assertion failure
    in `set_field`."""
    doc = yaml.safe_load(text) or {}
    current = (doc.get(AXIS) or {}).get(KEY)
    if current == new:
        return None
    if current != old:
        raise ValueError(f"{AXIS}.{KEY} is {current!r}, expected {old!r} or {new!r}")
    return set_field(text, new, axis=AXIS, key=KEY)


def plan(root: Path = ROOT, relabel: dict[str, tuple[str, str, str]] = RELABEL) -> dict[Path, str]:
    """path -> new text, for every listed record that still carries its old label."""
    out: dict[Path, str] = {}
    for slug, (old, new, _why) in sorted(relabel.items()):
        path = root / "sources" / "scores" / f"{slug}.yaml"
        if not path.exists():
            raise ValueError(f"{slug}: no score file")
        try:
            new_text = migrate_text(path.read_text(), old, new)
        except ValueError as error:
            raise ValueError(f"{slug}: {error}") from None
        if new_text is not None:
            out[path] = new_text
    return out


def _without_basis(doc: dict) -> dict:
    rest = copy.deepcopy(doc)
    (rest.get(AXIS) or {}).pop(KEY, None)
    return rest


def report(root: Path, changes: dict[Path, str]) -> bool:
    """Print the before/after distributions; True when nothing but `capability.basis` moved."""
    paths = sorted((root / "sources" / "scores").glob("*.yaml"))
    before = {p.stem: yaml.safe_load(p.read_text()) or {} for p in paths}
    after = {p.stem: (yaml.safe_load(changes[p]) or {}) if p in changes else before[p.stem] for p in paths}
    moved = [slug for slug in before if _without_basis(before[slug]) != _without_basis(after[slug])]

    def basis(doc: dict) -> str:
        return str((doc.get(AXIS) or {}).get(KEY))

    b, a = Counter(map(basis, before.values())), Counter(map(basis, after.values()))
    print(f"{'capability.basis':<18}{'before':>8}{'after':>8}")
    for value in sorted(set(b) | set(a), key=lambda v: (-b[v], v)):
        flag = "  <-" if b[value] != a[value] else ""
        print(f"{value:<18}{b[value]:>8}{a[value]:>8}{flag}")

    # The corpus totals can balance while categories move, so the categories touched are
    # shown on their own.
    category: dict[str, str] = {}
    for path in sorted((root / "sources" / "categories").glob("*.yaml")):
        for slug in (yaml.safe_load(path.read_text()) or {}).get("products") or []:
            category[slug] = path.stem
    for cat in sorted({category.get(p.stem, "?") for p in changes}):
        members = [s for s in before if category.get(s) == cat]
        cb = Counter(basis(before[s]) for s in members)
        ca = Counter(basis(after[s]) for s in members)
        print(f"\n{cat}: " + ", ".join(f"{v} {cb[v]} -> {ca[v]}" for v in sorted(set(cb) | set(ca))))

    def score(doc: dict) -> object:
        return (doc.get(AXIS) or {}).get("score")

    sb, sa = Counter(map(score, before.values())), Counter(map(score, after.values()))
    print(f"\ncapability.score distribution, before vs after: {'identical' if sb == sa else 'DIFFERENT'}")
    for value in sorted(sb, key=str):
        print(f"  {value!s:<10}{sb[value]:>6}{sa[value]:>8}")

    print("\nper record:")
    for path in changes:
        old, new, why = RELABEL[path.stem]
        print(f"  {path.stem}: {old} -> {new} ({why})")
    print(f"\nproducts with anything other than capability.basis changed: {len(moved)}")
    return not moved


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--write", action="store_true", help="rewrite the files (default: dry run)")
    args = parser.parse_args(argv)

    try:
        changes = plan(root)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    verb = "rewrote" if args.write else "would rewrite"
    print(f"{verb} {len(changes)} score file(s): capability.basis relabeled\n")
    if not report(root, changes):
        print("error: the migration moved something it must not; nothing written", file=sys.stderr)
        return 1
    if args.write:
        for path, text in changes.items():
            path.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
