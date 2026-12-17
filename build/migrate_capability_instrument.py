"""Relabel `capability.basis` where it names the strongest evidence cited rather than the instrument
that set the band.

## The contract this implements

**Old.** Some capability blocks carried the label of the strongest evidence they cited. Storage
records kept `benchmark` because "a measurement is the stronger instrument" (the storage recipe
said so), although their bands are placed on the category's feature rungs. Dataset-processing
tools carried `benchmark` for bands read off the models trained on the corpus each tool built.
Category anchors kept `benchmark` with a feature list in `value` and the measured figure nowhere
in `value` or `basis_detail`.

**New** (docs/reference/capability.md, "`basis`: five genuinely different instruments").
`basis` names the instrument that determined the band, not the strongest evidence cited. A
placement on a category's feature rungs is `feature_matrix` even when a benchmark is cited beside
it. A band set by the performance of models trained on the data, or with the pipeline, is
`training_value`, with `basis_detail` naming the kind of evidence (`ablation` here: each record
cites a controlled training comparison). A `benchmark` band, an anchor's included, rests on an
explicit measured result, and `basis_detail` states the figure and where it was published.

**The mapping.** `EDITS` lists every record this pass changes, with the old label, the new one,
the `basis_detail` it should carry, and the evidence that determines the band. It was built by
reading each record the earlier census listed as ambiguous against its category recipe and its
sources. Records where two instruments each support the band, or where a hold governs the axis,
are left as they are and listed in the pull request for a decision rather than edited here. The
six unambiguous relabels are a separate migration (`build/migrate_capability_basis.py`, #1245).

Nothing else moves. Score, relation, peer, comparison, confidence, value, note, dates and every
source's `url`, `accessed`, `http_status` and `content_sha256` are untouched. The one source
change is a longer `shows` on vllm's AMD MLPerf citation, quoting the throughput figures that
`basis_detail` now states from the same body, whose digest was re-read and matched on
2026-12-17. Each edit goes through `build/components`, which re-parses the file and refuses to
write unless only the named field changed; a corpus file is never loaded and dumped. A record
whose current basis is neither the old nor the new label is refused, because the census no
longer describes it. Idempotent: a second run finds nothing to do and exits 0.

## What the relabel changes downstream

`reverify.MACHINE_REDATABLE_CAPABILITY_BASES` lets the machine lane re-date `feature_matrix` and
`training_value` bands and leaves `benchmark` to the agent lane. Every record moved off
`benchmark` here becomes eligible for the machine lane under the lane's other conditions; the
dry run prints, per record, what `reverify.capability_abstention` says before and after. No gate
reads `basis` otherwise, outside `language_specific_eval_sets`, and `check_capability`'s 40-
character floor on a `feature_matrix` peer's `value`, which every relabeled storage record clears.

Usage:
    uv run python -m build.migrate_capability_instrument            # dry run
    uv run python -m build.migrate_capability_instrument --write    # rewrite the files
"""

from __future__ import annotations

import argparse
import copy
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from build.components import put_field, set_field, set_source

ROOT = Path(__file__).resolve().parents[1]

AXIS = "capability"


@dataclass(frozen=True)
class Edit:
    old: str
    new: str
    detail: str
    why: str
    #: (url, {key: value}) for one capability source whose `shows` must quote what `detail` states.
    source: tuple[str, dict] | None = field(default=None)


_AMD_MLPERF = "https://rocm.blogs.amd.com/artificial-intelligence/mlperf-inf-v6.1/README.html"

#: slug -> the edit. Each entry restates what the record's own value, note and sources already
#: say; this migration researches nothing beyond re-reading two cited figures.
EDITS: dict[str, Edit] = {
    # --- storage: placed on the feature rungs, measurements cited beside ---
    "milvus": Edit(
        "benchmark", "feature_matrix",
        "category feature matrix: complete retrieval system, distributed or cluster-capable, with "
        "ANN-Benchmarks inclusion and the first-party VDB Bench harness cited beside it",
        "the 4 rung: one below vespa because no model runs in its serving path; ANN-Benchmarks "
        "publishes plots and no ranking, and no figure in the record places the band",
    ),
    "qdrant": Edit(
        "benchmark", "feature_matrix",
        "category feature matrix: complete retrieval system, distributed or cluster-capable, with "
        "ANN-Benchmarks inclusion and Qdrant's own throughput and latency benchmark cited beside it",
        "the 4 rung: at milvus, fusing scores over caller-supplied vectors rather than hosting "
        "models in the serving path, as the note says",
    ),
    "pinecone": Edit(
        "benchmark", "feature_matrix",
        "category feature matrix: distributed retrieval platform with ranking and inference, from "
        "hosted embedding and reranking models in the query path; vendor-reported production and "
        "load-test figures cited beside it",
        "the 5 rung: hosted embedding and reranking models inside the query path, which the note "
        "names as what puts it beside vespa and elasticsearch and one above milvus",
    ),
    # --- dataset processing: judged through the corpus each tool built ---
    "datatrove": Edit(
        "benchmark", "training_value", "ablation",
        "the FineWeb paper's result that the corpus datatrove builds trains better models than "
        "other open pretraining datasets; the note says the library has no benchmark of its own",
    ),
    "dclm": Edit(
        "benchmark", "training_value", "ablation",
        "DCLM-Baseline training a 7B model to 64% 5-shot MMLU on 2.6T tokens, 6.6 points above "
        "MAP-Neo, under the DataComp-LM controlled-training protocol",
    ),
    "nemo-curator": Edit(
        "benchmark", "training_value", "ablation",
        "Nemotron-CC, built with the toolkit, improving MMLU by 5.6 over DCLM at 8B parameters "
        "and 1T tokens; the note says the toolkit has no benchmark of its own",
    ),
    "dolma-toolkit": Edit(
        "benchmark", "training_value", "ablation",
        "Dolma-V1 at 35.0 CORE in DataComp-LM's 7B-1x controlled comparison, below RedPajama and "
        "RefinedWeb; the note says the toolkit has no benchmark of its own",
    ),
    # --- benchmark anchors: the measured result now named in basis_detail ---
    "vllm": Edit(
        "benchmark", "benchmark",
        "MLPerf Inference v6.1, AMD Instinct MI355X submissions served by vLLM: gpt-oss-120b "
        "Offline at 121,818 tokens/s on 8 GPUs (6.1-0003) and 1,039,900 tokens/s on 72 GPUs "
        "across nine nodes (6.1-0004, 94.9% scaling efficiency), with a published reproduction "
        "guide",
        "the MLPerf v6.1 throughput AMD measured with vLLM as the serving engine, which AMD "
        "reports ahead of NVIDIA's 72-GPU GB200 NVL72 submission on the same benchmark",
        (_AMD_MLPERF, {"shows": (
            'AMD MLPerf Inference v6.1 on Instinct MI355X: for gpt-oss-120b "tuning experiments '
            'were conducted on vLLM parameters and used to refine the configurations", for '
            'Llama2-70B AMD "optimized vLLM scheduling config", and the 72-GPU gpt-oss-120b run '
            'reached "94.9%" Offline scaling efficiency. Its scaling table lists gpt-oss-120b '
            'Offline at "121,818" tokens/s on 8 GPUs (6.1-0003) and "1,039,900" on 72 GPUs '
            '(6.1-0004), and against the GB200 NVL72 submission "AMD maintains its lead and is '
            'ahead by 18% in Offline".'
        )}),
    ),
    "openhands": Edit(
        "benchmark", "benchmark",
        "SWE-bench Verified on the OpenHands Index, the maintainers' board (500 instances, run on "
        "the OpenHands Agent SDK): 95.8 for the board's top run, and 76.4 with MiniMax-M3, the "
        "best open model",
        "the OpenHands Index SWE-bench Verified scores, already quoted from the leaderboard API "
        "and about page the record cites",
    ),
}


def migrate_text(text: str, edit: Edit) -> str | None:
    """The file text with `edit` applied, or None when it already is. Raises ValueError when
    the current basis is neither `edit.old` nor `edit.new`, and on any reparse failure in
    `build/components`."""
    doc = yaml.safe_load(text) or {}
    block = doc.get(AXIS) or {}
    current = block.get("basis")
    if current not in (edit.old, edit.new):
        raise ValueError(f"{AXIS}.basis is {current!r}, expected {edit.old!r} or {edit.new!r}")
    out = text
    if current != edit.new:
        out = set_field(out, edit.new, axis=AXIS, key="basis")
    if block.get("basis_detail") != edit.detail:
        out = put_field(out, edit.detail, axis=AXIS, key="basis_detail", before="value")
    if edit.source is not None:
        url, updates = edit.source
        entry = next((s for s in block.get("sources") or [] if s.get("url") == url), None)
        if entry is None:
            raise ValueError(f"{AXIS} cites no {url!r}")
        if any(entry.get(k) != v for k, v in updates.items()):
            out = set_source(out, AXIS, url, updates)
    return None if out == text else out


def plan(root: Path = ROOT, edits: dict[str, Edit] = EDITS) -> dict[Path, str]:
    """path -> new text, for every listed record not already in its new state."""
    out: dict[Path, str] = {}
    for slug, edit in sorted(edits.items()):
        path = root / "sources" / "scores" / f"{slug}.yaml"
        if not path.exists():
            raise ValueError(f"{slug}: no score file")
        try:
            new_text = migrate_text(path.read_text(), edit)
        except ValueError as error:
            raise ValueError(f"{slug}: {error}") from None
        if new_text is not None:
            out[path] = new_text
    return out


#: The fields this migration may change. Anything else differing is a defect.
_ALLOWED = ("basis", "basis_detail")


def _comparable(doc: dict, slug: str) -> dict:
    rest = copy.deepcopy(doc)
    block = rest.get(AXIS) or {}
    for key in _ALLOWED:
        block.pop(key, None)
    edit = EDITS.get(slug)
    if edit and edit.source:
        url, updates = edit.source
        for entry in block.get("sources") or []:
            if entry.get("url") == url:
                for key in updates:
                    entry.pop(key, None)
    return rest


def report(root: Path, changes: dict[Path, str]) -> bool:
    """Print the before/after distributions and routing; True when nothing else moved."""
    from build.reverify import capability_abstention

    paths = sorted((root / "sources" / "scores").glob("*.yaml"))
    before = {p.stem: yaml.safe_load(p.read_text()) or {} for p in paths}
    after = {p.stem: (yaml.safe_load(changes[p]) or {}) if p in changes else before[p.stem] for p in paths}
    moved = [s for s in before if _comparable(before[s], s) != _comparable(after[s], s)]

    def basis(doc: dict) -> str:
        return str((doc.get(AXIS) or {}).get("basis"))

    b, a = Counter(map(basis, before.values())), Counter(map(basis, after.values()))
    print(f"{'capability.basis':<18}{'before':>8}{'after':>8}")
    for value in sorted(set(b) | set(a), key=lambda v: (-b[v], v)):
        flag = "  <-" if b[value] != a[value] else ""
        print(f"{value:<18}{b[value]:>8}{a[value]:>8}{flag}")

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

    today = date.today()
    print(f"\nper record (machine-lane routing read for {today}):")
    for path in changes:
        slug, edit = path.stem, EDITS[path.stem]
        old_block, new_block = before[slug].get(AXIS) or {}, after[slug].get(AXIS) or {}
        was = capability_abstention(root, old_block, today, slug=slug) or "machine lane may re-date"
        now = capability_abstention(root, new_block, today, slug=slug) or "machine lane may re-date"
        print(f"  {slug}: {edit.old} -> {edit.new}, basis_detail {new_block.get('basis_detail')!r}")
        print(f"    band set by: {edit.why}")
        print(f"    routing before: {was}")
        print(f"    routing after:  {now}")
    print(f"\nproducts with anything other than basis, basis_detail or the named shows changed: {len(moved)}")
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
    print(f"{verb} {len(changes)} score file(s): capability basis named by its instrument\n")
    if not report(root, changes):
        print("error: the migration moved something it must not; nothing written", file=sys.stderr)
        return 1
    if args.write:
        for path, text in changes.items():
            path.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
