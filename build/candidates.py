"""Apply `new-candidate` proposals: re-derive each candidate and append it to the tail registry.

The handler `build.proposals` runs for the `new-candidate` kind (docs/operations/proposals-bridge.md).
A platform producer proposes a product the map does not hold yet: its artifacts, one suggested
category, and the signals it saw. This module does what `docs/workflows/discover-candidates.md`
asks of a sweep, deterministically, and writes only what it derived itself:

- **Every artifact is resolved against its own registry** (GitHub, Hugging Face, PyPI, npm,
  crates.io, arXiv). The registry's canonical id is what gets written, so a renamed repository
  lands under its current name, and an artifact that does not resolve is not written at all.
- **The row comes from the primary artifact, never from the proposal.** A Hugging Face model,
  else a Hugging Face dataset, else a GitHub repository is primary. It sets the row's `type`
  (model, dataset, software), its `display_name` (the artifact's own name), its `slug` (that name
  in kebab case, or owner and name when the name alone is taken) and its `org` (the publishing
  account, through `sources/org_handles.yaml`; R-2026-11-18-u). An account that is not a declared
  handle but already publishes a product or registry row is held for a person, so a known
  publisher never gets a second, `type: unknown` org.
- **A stated license is required** (R-2026-11-18-s: candidates with no stated license are not
  emitted, and licenses are not inferred). A GitHub repository whose license file GitHub could not
  identify (`NOASSERTION`) is held for a person rather than refused.
- **Dedup runs in the workflow's order**: live product slugs, retired aliases, registry slugs and
  every artifact a head or tail product already declares, then the resolution ledger (a
  NOT_A_NEW_PRODUCT ruling refuses the candidate, `unresolved` holds it), then the run itself.
- **The category is checked, not chosen.** It must be a category in `sources/taxonomy.yaml`. The
  producer's suggestion may be an LLM's; ruling R-2026-11-21-c allows that as a proposal, and the
  person who merges the pull request is the approval.
- **Writes are appends.** A row is appended to `sources/registry/<category>.yaml` as text, after
  a comment naming the proposal, so the rows people wrote are never reformatted. A new org gets
  `data/organizations/<first character>/<org>.yaml` with `type: unknown` and its handle in
  `sources/org_handles.yaml`, inserted in order.

It never touches `tests/fixtures/identity_edges_pass.json`, and needs no regeneration: that
fixture derives its tail rows from the registry when it loads, so a pull request that appends
registry rows passes CI as it stands.

Every proposal ends in one outcome:

    applied          resolved, licensed, new, and appended (or would be, on a dry run)
    not_confirmed    could not be settled today: a registry did not answer, the license file is
                     unidentified, the ledger holds it for a person, no free slug, no org
                     (an undeclared account that already publishes a product or row), or its only
                     overlap with the map is a paper another product cites
    already_current  the map or the registry already holds one of its artifacts, or another proposal
                     in this run does; a shared paper alone does not count (see SHARED_KINDS)
    rejected         fails the schema, names no known category, no stated license, a fork, an
                     archived repository, or a resolution-ledger ruling that it is not new
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

import yaml

from build import convert_layout
from build.identity import fold_for_proposal, fold_handle, id_from_url
from build.resolution import NOT_A_NEW_PRODUCT, artifact_of, relation_of
from build.resolution import load as load_ledger
from build.taxonomy import category_statuses

KIND = "new-candidate"
LABEL = "tail-batch"

APPLIED, NOT_CONFIRMED, ALREADY_CURRENT, REJECTED = (
    "applied", "not_confirmed", "already_current", "rejected")

#: The registry row's artifact keys, in the order a row writes them.
ARTIFACT_KINDS = ("github", "huggingface_model", "huggingface_dataset", "pypi", "npm", "crates",
                  "arxiv")
#: Artifacts several products can cite: a paper can describe a model family and a companion
#: encoder, or a code base and its weights. A match on one of these alone does not make a candidate
#: the product that cites it; a person decides.
SHARED_KINDS = frozenset({"arxiv"})
#: The first of these a candidate has is its primary artifact: it sets type, name, slug and org.
PRIMARY_KINDS = ("huggingface_model", "huggingface_dataset", "github")
TYPE_OF = {"huggingface_model": "model", "huggingface_dataset": "dataset", "github": "software"}
#: The `sources/org_handles.yaml` platform an owner account of each primary kind is declared on.
HANDLE_PLATFORM = {"github": "github", "huggingface_model": "huggingface",
                   "huggingface_dataset": "huggingface"}

#: "Not now", not "not here" (the rule build/fetch_source.py applies): retried, then reported as
#: transient rather than as a missing artifact.
TRANSIENT = {403, 408, 425, 429, 500, 502, 503, 504}
USER_AGENT = "os-ai-map-proposals/1.0 (+https://github.com/currentai-org/os-ai-map)"

HttpJson = Callable[[str], tuple[int, object]]


def http_json(url: str, *, retries: int = 3, backoff: float = 2.0, timeout: int = 20) -> tuple[int, object]:
    """GET a registry API. Returns (status, parsed JSON or None); status 0 is a network failure.

    Uses `GITHUB_TOKEN` and `HF_TOKEN` when set: the anonymous GitHub limit is 60 requests an
    hour, which one day's proposals can exhaust.
    """
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    host = urllib.parse.urlparse(url).hostname or ""
    if host == "api.github.com" and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    if host == "huggingface.co" and os.environ.get("HF_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['HF_TOKEN']}"
    status = 0
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                        timeout=timeout) as res:
                body = res.read()
                try:
                    return res.status, json.loads(body)
                except ValueError:
                    return res.status, None
        except urllib.error.HTTPError as err:
            status = err.code
            if status not in TRANSIENT:
                return status, None
        except (urllib.error.URLError, TimeoutError, OSError):
            status = 0
        if attempt + 1 < retries:
            time.sleep(backoff * (attempt + 1))
    return status, None


@dataclass
class Resolution:
    """One artifact as its own registry reports it."""

    kind: str
    ident: str
    status: str  # "ok" | "missing" | "transient"
    name: str = ""
    owner: str = ""
    license: str | None = None
    archived: bool = False
    fork: bool = False


def _api_url(kind: str, ident: str) -> str:
    quoted = urllib.parse.quote(ident, safe="/@")
    return {
        "github": f"https://api.github.com/repos/{quoted}",
        "huggingface_model": f"https://huggingface.co/api/models/{quoted}",
        "huggingface_dataset": f"https://huggingface.co/api/datasets/{quoted}",
        "pypi": f"https://pypi.org/pypi/{quoted}/json",
        "npm": "https://registry.npmjs.org/" + urllib.parse.quote(ident, safe="@"),
        "crates": f"https://crates.io/api/v1/crates/{quoted}",
        "arxiv": f"https://export.arxiv.org/abs/{quoted}",
    }[kind]


def _hf_license(data: dict) -> str | None:
    card = data.get("cardData") if isinstance(data.get("cardData"), dict) else {}
    value = card.get("license")
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, str) and value.strip():
        return value.strip()
    for tag in data.get("tags") or []:
        if isinstance(tag, str) and tag.startswith("license:") and tag[8:].strip():
            return tag[8:].strip()
    return None


def resolve(kind: str, ident: str, http: HttpJson = http_json) -> Resolution:
    """Resolve one artifact. The identifier written is the registry's, not the proposal's."""
    status, data = http(_api_url(kind, ident))
    if status in TRANSIENT or status == 0:
        return Resolution(kind, ident, "transient")
    if status != 200:
        return Resolution(kind, ident, "missing")
    data = data if isinstance(data, dict) else {}
    if kind == "github":
        owner = (data.get("owner") or {}).get("login") or ident.split("/")[0]
        lic = (data.get("license") or {}).get("spdx_id") if isinstance(data.get("license"), dict) else None
        return Resolution(kind, data.get("full_name") or ident, "ok", name=data.get("name") or ident.split("/")[1],
                          owner=owner, license=lic, archived=bool(data.get("archived")),
                          fork=bool(data.get("fork")))
    if kind in ("huggingface_model", "huggingface_dataset"):
        if data.get("private") or data.get("disabled"):
            return Resolution(kind, ident, "missing")
        canonical = data.get("id") or ident
        owner = data.get("author") or canonical.split("/")[0]
        return Resolution(kind, canonical, "ok", name=canonical.split("/", 1)[-1], owner=owner,
                          license=_hf_license(data))
    if kind == "pypi":
        info = data.get("info") if isinstance(data.get("info"), dict) else {}
        return Resolution(kind, info.get("name") or ident, "ok")
    if kind == "npm":
        return Resolution(kind, data.get("name") or ident, "ok")
    if kind == "crates":
        crate = data.get("crate") if isinstance(data.get("crate"), dict) else {}
        return Resolution(kind, crate.get("id") or crate.get("name") or ident, "ok")
    return Resolution(kind, ident, "ok")


def kebab(text: str) -> str:
    """A slug from a name: lowercase, every run of other characters one hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@dataclass
class Corpus:
    """What the map and the registry already hold, as the dedup order reads it."""

    slugs: dict[str, str] = field(default_factory=dict)
    artifacts: dict[tuple[str, str], str] = field(default_factory=dict)
    handles: dict[tuple[str, str], str] = field(default_factory=dict)
    orgs: set[str] = field(default_factory=set)
    #: (handle platform, folded account) -> the first product or registry row it publishes.
    account_holders: dict[tuple[str, str], str] = field(default_factory=dict)
    categories: dict[str, str] = field(default_factory=dict)
    ledger: dict = field(default_factory=dict)


def _account_key(kind: str, ident: str) -> tuple[str, str] | None:
    """The (handle platform, folded account) that publishes an `owner/name` artifact."""
    platform = HANDLE_PLATFORM.get(kind)
    owner = ident.split("/", 1)[0] if "/" in ident else ""
    return (platform, fold_handle(platform, owner)) if platform and owner else None


def load_corpus(root: Path) -> Corpus:
    corpus = Corpus()
    taxonomy = yaml.safe_load((root / "sources" / "taxonomy.yaml").read_text()) or {}
    corpus.categories = category_statuses(taxonomy)
    product_org: dict[str, str] = {}
    for path in sorted((root / "sources" / "organizations").glob("*.yaml")):
        for slug in (yaml.safe_load(path.read_text()) or {}).get("products") or []:
            if isinstance(slug, str):
                product_org.setdefault(slug, path.stem)
    for path in sorted((root / "sources" / "products").glob("*.yaml")):
        product = yaml.safe_load(path.read_text()) or {}
        corpus.slugs[path.stem] = f"product {path.stem}"
        for alias in product.get("aliases") or []:
            if isinstance(alias, str):
                corpus.slugs.setdefault(alias, f"a retired alias of {path.stem}")
        for kind in ARTIFACT_KINDS:
            for artifact in product.get(kind) or []:
                url = artifact.get("url") if isinstance(artifact, dict) else None
                ident = id_from_url(kind, url) if isinstance(url, str) else None
                if ident:
                    corpus.artifacts[(kind, fold_for_proposal(kind, ident))] = f"product {path.stem}"
                    account = _account_key(kind, ident)
                    if account:
                        org = product_org.get(path.stem)
                        corpus.account_holders.setdefault(
                            account, f"product {path.stem}" + (f" (org {org})" if org else ""))
    for path in sorted((root / "sources" / "registry").glob("*.yaml")):
        record = yaml.safe_load(path.read_text()) or {}
        for row in record.get("products") or []:
            if not isinstance(row, dict) or not row.get("slug"):
                continue
            where = f"registry row {row['slug']} in {path.stem}"
            corpus.slugs.setdefault(row["slug"], where)
            for kind in ARTIFACT_KINDS:
                if isinstance(row.get(kind), str):
                    corpus.artifacts.setdefault((kind, fold_for_proposal(kind, row[kind])), where)
                    account = _account_key(kind, row[kind])
                    if account:
                        corpus.account_holders.setdefault(
                            account, f"registry row {row['slug']}" + (f" (org {row['org']})" if row.get("org") else ""))
    handles_doc = yaml.safe_load((root / "sources" / "org_handles.yaml").read_text()) or {}
    for entry in handles_doc.get("handles") or []:
        if isinstance(entry, dict) and entry.get("org"):
            key = (entry.get("platform"), fold_handle(entry.get("platform"), str(entry.get("handle"))))
            corpus.handles[key] = entry["org"]
    corpus.orgs = {p.stem for p in (root / "sources" / "organizations").glob("*.yaml")}
    corpus.ledger = load_ledger(root / "sources" / "resolution_ledger.yaml")
    return corpus


def _ledger_ruling(corpus: Corpus, kind: str, ident: str) -> dict | None:
    for entry in corpus.ledger.values():
        if relation_of(entry) == "product_equivalence" and artifact_of(entry) == (kind, fold_for_proposal(kind, ident)):
            return entry
    return None


@dataclass
class Plan:
    """What applying one proposal writes."""

    category: str
    row: dict
    comment: str
    new_org: dict | None = None
    handle: tuple[str, str, str] | None = None  # (org, platform, handle) to declare


def _producer_label(proposal: dict) -> str:
    producer = proposal.get("producer") if isinstance(proposal.get("producer"), dict) else {}
    model = str(producer.get("model") or "?")
    return f"{model}@{producer['revision']}" if producer.get("revision") else model


def _org_for(corpus: Corpus, primary: Resolution, slug: str, today: date) -> tuple[str | None, dict | None, tuple | None, str]:
    """The row's org: the declared owner of the publishing account, or a new `type: unknown` org.

    Returns (org slug, new org record or None, handle to declare or None, reason when None).
    """
    platform = HANDLE_PLATFORM[primary.kind]
    known = corpus.handles.get((platform, fold_handle(platform, primary.owner)))
    if known:
        return known, None, None, ""
    holder = corpus.account_holders.get((platform, fold_handle(platform, primary.owner)))
    if holder:
        return None, None, None, (f"the {platform} account {primary.owner} already publishes {holder} "
                                  "but is not a declared handle of any org; a person decides")
    org = kebab(primary.owner)
    if not org:
        return None, None, None, f"no org slug derives from the account {primary.owner!r}"
    if org in corpus.orgs:
        return None, None, None, (f"an org named {org} exists but the {platform} account "
                                  f"{primary.owner} is not declared as its handle; a person decides")
    record = {"name": org, "display_name": primary.owner, "type": "unknown"}
    if platform == "github":
        record["github"] = [{"url": f"https://github.com/{primary.owner}"}]
    record["products"] = []
    record["comments"] = (f"Added {today.isoformat()} by the proposals bridge with the candidate {slug}, "
                          f"from the {platform} account {primary.owner}. What kind of body it is has "
                          "not been checked.")
    return org, record, (org, platform, primary.owner), ""


def plan_proposal(proposal: dict, corpus: Corpus, today: date, http: HttpJson,
                  seen: dict[tuple[str, str], str]) -> tuple[str, str, Plan | None]:
    """Decide one proposal: (outcome, reason, plan or None)."""
    pid = str(proposal["proposal_id"])
    category = proposal["category_slug"]
    if category not in corpus.categories:
        return REJECTED, f"no category {category!r} in sources/taxonomy.yaml", None
    proposed = {k: v for k, v in proposal["artifacts"].items() if k in ARTIFACT_KINDS}
    primary_kind = next((k for k in PRIMARY_KINDS if k in proposed), None)
    if primary_kind is None:
        return NOT_CONFIRMED, ("no GitHub or Hugging Face artifact to derive the row from; a "
                               "package- or paper-only candidate needs a person"), None

    resolved: dict[str, Resolution] = {}
    for kind in ARTIFACT_KINDS:
        if kind not in proposed:
            continue
        r = resolve(kind, proposed[kind], http)
        if r.status == "transient":
            return NOT_CONFIRMED, f"{kind} {proposed[kind]}: the registry did not answer; next run retries", None
        if r.status == "ok":
            resolved[kind] = r
    primary = resolved.get(primary_kind)
    if primary is None:
        return REJECTED, f"{primary_kind} {proposed[primary_kind]} does not resolve", None

    # Dedup, in the workflow's order: the map and the registry, then the ledger, then this run.
    keys = [(k, fold_for_proposal(k, r.ident)) for k, r in resolved.items()]
    keys += [(k, fold_for_proposal(k, v)) for k, v in proposed.items()]
    owned = [key for key in keys if key[0] not in SHARED_KINDS]
    for key in owned:
        if key in corpus.artifacts:
            return ALREADY_CURRENT, f"{key[0]} {key[1]} is already {corpus.artifacts[key]}", None
    named = {(k, r.ident) for k, r in resolved.items()} | set(proposed.items())
    for kind, ident in sorted(named):
        ruling = _ledger_ruling(corpus, kind, ident)
        if ruling and ruling.get("verdict") in NOT_A_NEW_PRODUCT:
            target = ruling.get("product") or ruling.get("resolves_to") or ruling.get("boundary") or ""
            return REJECTED, (f"the resolution ledger rules {kind} {ident} {ruling['verdict']}"
                              + (f" ({target})" if target else "")
                              + f", decided in {ruling.get('decided_in', '?')}"), None
        if ruling and ruling.get("verdict") == "unresolved":
            return NOT_CONFIRMED, f"the resolution ledger holds {kind} {ident} for a person", None
    for key in owned:
        if key in seen:
            return ALREADY_CURRENT, f"the same candidate as {seen[key]} in this run", None
    for key in keys:
        if key[0] in SHARED_KINDS and (key in corpus.artifacts or key in seen):
            holder = corpus.artifacts.get(key) or f"the proposal {seen[key]} in this run"
            return NOT_CONFIRMED, (f"{key[0]} {key[1]} is cited by {holder}, but none of the "
                                   "candidate's own artifacts is; whether it is that product or a "
                                   "separate one needs a person"), None

    # The refusals that rest on what the registry says about the artifact.
    if primary.kind == "github" and primary.fork:
        return REJECTED, f"github {primary.ident} is a fork", None
    if primary.kind == "github" and primary.archived:
        return REJECTED, f"github {primary.ident} is archived", None
    if not primary.license:
        return REJECTED, (f"{primary.kind} {primary.ident} states no license; candidates with no "
                          "stated license are not emitted (R-2026-11-18-s)"), None
    if primary.license == "NOASSERTION":
        return NOT_CONFIRMED, (f"github {primary.ident} has a license file GitHub could not "
                               "identify (NOASSERTION); a person reads it"), None

    slug = next((s for s in (kebab(primary.name), kebab(f"{primary.owner}-{primary.name}"))
                 if s and s not in corpus.slugs), None)
    if slug is None:
        return NOT_CONFIRMED, f"no free slug for {primary.ident}: {kebab(primary.name)!r} is taken", None
    org, new_org, handle, why = _org_for(corpus, primary, slug, today)
    if org is None:
        return NOT_CONFIRMED, why, None

    row = {"slug": slug, "display_name": primary.name, "type": TYPE_OF[primary.kind], "org": org}
    for kind in ARTIFACT_KINDS:
        if kind in resolved:
            row[kind] = resolved[kind].ident
    comment = (f"Added {today.isoformat()} by the proposals bridge from {_producer_label(proposal)} "
               f"({pid}). {primary.kind} license: {primary.license}. The category is the producer's "
               "suggestion, approved by merging.")
    for key in keys:
        seen[key] = pid
    return APPLIED, "", Plan(category, row, comment, new_org, handle)


def _yaml_scalar(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def append_row(root: Path, plan: Plan) -> None:
    """Append the row to its category's registry file as text, never re-dumping the file."""
    path = root / "sources" / "registry" / f"{plan.category}.yaml"
    if path.exists():
        text = path.read_text()
        rows = re.findall(r"(?m)^( *)- slug:", text)
        indent = rows[-1] if rows else ""
        if re.search(r"(?m)^products:\s*\[\]\s*$", text):
            text = re.sub(r"(?m)^products:\s*\[\]\s*$", "products:", text, count=1)
        elif not re.search(r"(?m)^products:\s*$", text):
            raise ValueError(f"{path}: no `products:` list to append to")
    else:
        text, indent = f"category: {plan.category}\nproducts:\n", ""
    # One blank line between the new row and whatever ends the file, so a trailing comment block
    # (a sweep's header, say) does not read as introducing the bridge's row.
    text = text.rstrip("\n") + "\n"
    if not re.search(r"(?m)^products:\s*\Z", text):
        text += "\n"
    lines = [f"{indent}# {plan.comment}", f"{indent}- slug: {plan.row['slug']}"]
    for key, value in plan.row.items():
        if key == "slug":
            continue
        rendered = value if key in ("type", "org") else _yaml_scalar(value)
        lines.append(f"{indent}  {key}: {rendered}")
    new_text = text + "\n".join(lines) + "\n"
    parsed = yaml.safe_load(new_text) or {}
    if (parsed.get("products") or [None])[-1] != plan.row:
        raise ValueError(f"{path}: the appended row does not read back as written")
    path.write_text(new_text)


def write_org(root: Path, record: dict) -> None:
    path = convert_layout.record_path(root, "organizations", record["name"])
    if path.exists():
        raise ValueError(f"{path} exists")
    if convert_layout.generates(root):  # where each product names its owner instead
        record = {key: value for key, value in record.items() if key != "products"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(record, sort_keys=False, allow_unicode=True, width=100))


def declare_handle(root: Path, org: str, platform: str, handle: str) -> None:
    """Insert one handle into sources/org_handles.yaml in (org, platform) order, as text."""
    path = root / "sources" / "org_handles.yaml"
    text = path.read_text()
    block = f"- org: {org}\n  platform: {platform}\n  handle: {_yaml_scalar(handle)}\n"
    starts = [m for m in re.finditer(r"(?m)^- org: (.+)\n  platform: (.+)\n", text)]
    at = next((m.start() for m in starts if (m.group(1).strip(), m.group(2).strip()) > (org, platform)),
              None)
    new_text = text + ("" if text.endswith("\n") else "\n") + block if at is None else text[:at] + block + text[at:]
    entries = (yaml.safe_load(new_text) or {}).get("handles") or []
    if not any(e.get("org") == org and e.get("platform") == platform and e.get("handle") == handle
               for e in entries if isinstance(e, dict)):
        raise ValueError(f"{path}: the declared handle does not read back")
    path.write_text(new_text)


def apply_new_candidate(root: Path, proposals: list[dict], today: date, *, dry_run: bool = False,
                        http: HttpJson | None = None, schema: dict | None = None,
                        schema_error=None, **_ignored) -> dict:
    """Apply `new-candidate` proposals and return the report. Rows of another kind are left."""
    http = http or http_json
    corpus = load_corpus(root)
    outcomes: list[dict] = []
    rows: list[dict] = []
    seen_ids: set[str] = set()
    seen_keys: dict[tuple[str, str], str] = {}
    for proposal in proposals:
        if not isinstance(proposal, dict) or proposal.get("kind") != KIND:
            continue
        pid = str(proposal.get("proposal_id") or "")
        if pid and pid in seen_ids:
            continue
        seen_ids.add(pid)
        entry = {"proposal_id": pid, "producer": _producer_label(proposal),
                 "category_slug": proposal.get("category_slug"),
                 "artifacts": proposal.get("artifacts"), "evidence": proposal.get("evidence"),
                 "slug": "", "outcome": "", "reason": ""}
        error = schema_error(proposal, schema) if schema_error else None
        if error:
            outcomes.append({**entry, "outcome": REJECTED, "reason": f"schema: {error}"})
            continue
        outcome, reason, plan = plan_proposal(proposal, corpus, today, http, seen_keys)
        if plan is not None and not dry_run:
            try:
                if plan.new_org:
                    write_org(root, plan.new_org)
                if plan.handle:
                    declare_handle(root, *plan.handle)
                append_row(root, plan)
            except ValueError as err:
                outcome, reason, plan = NOT_CONFIRMED, f"not written: {err}", None
        if plan is not None:
            corpus.slugs[plan.row["slug"]] = f"registry row {plan.row['slug']} in {plan.category}"
            if plan.new_org:
                corpus.orgs.add(plan.new_org["name"])
            if plan.handle:
                corpus.handles[(plan.handle[1], fold_handle(plan.handle[1], plan.handle[2]))] = plan.handle[0]
            rows.append({"category_slug": plan.category, **plan.row,
                         "new_org": bool(plan.new_org), "comment": plan.comment})
        outcomes.append({**entry, "slug": plan.row["slug"] if plan else "", "outcome": outcome,
                         "reason": reason})
    return {"kind": KIND, "label": LABEL, "today": today.isoformat(), "dry_run": dry_run,
            "proposals": outcomes, "rows": rows}


LIST_CAP = 200


def _capped(lines: list[str]) -> list[str]:
    if len(lines) <= LIST_CAP:
        return lines
    return lines[:LIST_CAP] + [f"... and {len(lines) - LIST_CAP} more, in the run's report artifact"]


def summary_markdown(report: dict) -> str:
    """The pull request body for a new-candidate run."""
    proposals = report["proposals"]
    counts = {name: sum(p["outcome"] == name for p in proposals)
              for name in (APPLIED, NOT_CONFIRMED, ALREADY_CURRENT, REJECTED)}
    producers = sorted({p["producer"] for p in proposals})
    lines = [
        "Applied from the platform proposals table by the daily bridge (`build.proposals`, kind "
        "`new-candidate`). Every row below was derived from the artifact's own registry: the name, "
        "owner, license and canonical id come from GitHub or Hugging Face, not from the proposal. "
        "Each row is an unscored tail candidate (ADR-004).",
        "",
        "**Check each category.** It is the producer's suggestion, possibly an LLM's (ruling "
        "R-2026-11-21-c). The bridge checked only that the category exists; merging approves it. A "
        "row in the wrong category is fixed by moving it before merging.",
        "",
        f"{len(proposals)} proposal(s) read from {', '.join(f'`{p}`' for p in producers) or 'no producer'}:",
        "",
        f"- **{counts[APPLIED]} applied.** Resolved, licensed, not on the map, appended.",
        f"- **{counts[NOT_CONFIRMED]} not confirmed.** Could not be settled today; a later run or a "
        "person decides.",
        f"- **{counts[ALREADY_CURRENT]} already current.** The map or the registry holds it already.",
        f"- **{counts[REJECTED]} rejected.** Unknown category, no stated license, a fork, archived, "
        "or ruled not new in the resolution ledger.",
        "",
        "Every CI failure on this pull request is real: the identity fixture derives its tail "
        "rows from the registry, so new rows need no fixture change.",
        "",
        "Each run rebuilds this pull request from `main` with that day's proposals and every "
        "carried one that is not yet on the map or rejected, so a candidate stays in it until it "
        "merges, however long ago it was proposed. A run that applies none closes it. Once a "
        "commit other than the bridge's is pushed to this branch, runs leave it as it is, and "
        "carry the proposals they read to the first run after it merges, until it merges or "
        "carries the `proposals-supersede` label.",
    ]
    if report["rows"]:
        lines += ["", "## Rows added", "", "| Category | Slug | Type | Org | Artifacts |",
                  "|---|---|---|---|---|"]
        for row in report["rows"]:
            arts = ", ".join(f"{k} `{row[k]}`" for k in ARTIFACT_KINDS if row.get(k))
            org = f"{row['org']} (new, `type: unknown`)" if row["new_org"] else row["org"]
            lines.append(f"| {row['category_slug']} | {row['slug']} | {row['type']} | {org} | {arts} |")
    held = [p for p in proposals if p["outcome"] != APPLIED]
    if held:
        lines += ["", "<details><summary>Proposals not applied</summary>", "", "```"]
        lines += _capped([f"{p['outcome']:15} {p['proposal_id']}  {p['reason']}" for p in held])
        lines += ["```", "", "</details>"]
    if proposals:
        lines += ["", "<details><summary>What the producers reported (untrusted; nothing in it was "
                  "written)</summary>", "", "```"]
        body: list[str] = []
        for p in proposals:
            body.append(f"{p['proposal_id']} ({p['producer']}, {p['outcome']}) -> {p['category_slug']}")
            for item in p["evidence"] if isinstance(p["evidence"], list) else [p["evidence"]]:
                if isinstance(item, dict):
                    body.append(f"    {item.get('source', '?')}: {item.get('url', '?')}")
                    if item.get("summary"):
                        body.append(f"      {str(item['summary'])[:400]}")
                else:
                    body.append(f"    unreadable: {item!r}")
        lines += _capped(body)
        lines += ["```", "", "</details>"]
    return "\n".join(lines) + "\n"
