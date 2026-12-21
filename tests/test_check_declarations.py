"""The declaration/evidence gap check: what it finds, and what it must not find."""
from pathlib import Path

from build.check_declarations import (
    RESERVED_OWNERS,
    divergent_citations,
    undeclared_citations,
)

ROOT = Path(__file__).resolve().parents[1]


def _write(tmp_path: Path, product: str, score: str) -> Path:
    (tmp_path / "sources" / "products").mkdir(parents=True)
    (tmp_path / "sources" / "scores").mkdir(parents=True)
    (tmp_path / "sources" / "products" / "p.yaml").write_text(product)
    (tmp_path / "sources" / "scores" / "p.yaml").write_text(score)
    return tmp_path


CITES = """product: p
openness:
  sources:
  - url: https://github.com/acme/thing
    establishes: [source]
"""


def test_flags_a_cited_repo_the_product_does_not_declare(tmp_path):
    root = _write(tmp_path, "name: p\ntype: software\n", CITES)
    assert undeclared_citations(root) == [("p", "acme/thing", "openness")]


def test_declaring_the_repo_clears_the_finding(tmp_path):
    root = _write(tmp_path, "name: p\ntype: software\ngithub:\n- url: https://github.com/acme/thing\n", CITES)
    assert undeclared_citations(root) == []


def test_a_citation_that_establishes_nothing_is_not_a_finding(tmp_path):
    """`establishes` is what makes a citation a claim about source. Without it there is
    nothing to reconcile against a declaration - a repo may be cited for a benchmark
    number or a blog post, which is why `codegemma` citing huggingface/blog is not a gap."""
    score = CITES.replace("    establishes: [source]\n", "")
    root = _write(tmp_path, "name: p\ntype: software\n", score)
    assert undeclared_citations(root) == []


def test_github_site_paths_are_not_repositories(tmp_path):
    """`github.com/features/copilot` matches owner/repo but is a product page. Declaring it
    would invent an artifact, so the owner segment is checked against RESERVED_OWNERS."""
    score = CITES.replace("acme/thing", "features/copilot")
    root = _write(tmp_path, "name: p\ntype: software\n", score)
    assert undeclared_citations(root) == []
    assert "features" in RESERVED_OWNERS


def test_declaring_a_different_repo_is_still_a_finding(tmp_path):
    """The false negative this module was reviewed for. Testing `github` presence alone calls
    a product clean when it declares repo A and cites repo B, which is precisely the
    artifact/evidence divergence the check exists to catch. Identities are compared."""
    root = _write(
        tmp_path,
        "name: p\ntype: software\ngithub:\n- url: https://github.com/acme/other\n",
        CITES,
    )
    assert undeclared_citations(root) == []
    assert divergent_citations(root) == [("p", "acme/thing", "openness")]


def test_case_and_git_suffix_do_not_make_a_divergence(tmp_path):
    """A declaration and a citation differing only in case or a .git suffix are one repo."""
    root = _write(
        tmp_path,
        "name: p\ntype: software\ngithub:\n- url: https://github.com/ACME/Thing.git\n",
        CITES,
    )
    assert divergent_citations(root) == []


def test_a_raw_file_url_names_its_repository(tmp_path):
    """A README or LICENSE cited by its raw.githubusercontent.com URL names the same repository
    as its github.com page. Matching only the page let apify's finding vanish when its Crawlee
    evidence was re-cited by raw URL, which hid the gap without resolving it."""
    score = CITES.replace(
        "https://github.com/acme/thing", "https://raw.githubusercontent.com/acme/thing/main/README.md"
    )
    root = _write(tmp_path, "name: p\ntype: software\n", score)
    assert undeclared_citations(root) == [("p", "acme/thing", "openness")]
    declared = _write(
        tmp_path / "declared", "name: p\ntype: software\ngithub:\n- url: https://github.com/acme/thing\n", score
    )
    assert undeclared_citations(declared) == []


def test_one_repository_cited_twice_is_one_finding(tmp_path):
    """The page and a raw file of one repository on one axis are one gap, so keeping a
    github.com citation beside a raw one does not double the count."""
    score = CITES + """  - url: https://raw.githubusercontent.com/acme/thing/main/LICENSE
    establishes: [source]
"""
    root = _write(tmp_path, "name: p\ntype: software\n", score)
    assert undeclared_citations(root) == [("p", "acme/thing", "openness")]


def test_the_real_corpus_divergences_are_renames():
    """Seven products cite the path a repository was renamed FROM. Each was checked against
    the GitHub API on 2026-08-30 and redirects to the declared repository, so none is a wrong
    artifact - the remedy is refreshing the citation or recording the move under
    artifact_exceptions.github_moved, not declaring a second repo.

    Two more surfaced when raw file URLs began to count (#773): `e2b-sandbox` and
    `sandbox-runtime`. Both were confirmed as moves against the GitHub API on 2026-10-03
    (e2b-dev/infra to e2b-dev/runtime, anthropic-experimental/sandbox-runtime to
    anthropics/sandbox-runtime), and the declarations now name the new paths. What still
    diverges is their older citations of the old paths, which redirect.

    `librechat` joined the same day for the same reason: danny-avila/LibreChat moved to
    LibreChat-AI/LibreChat, the declaration followed, and its citations name the old path.

    `llama-factory` left the set on 2026-11-12. Its last citation of the old
    hiyouga/LLaMA-Factory page was replaced by raw files of the declared hiyouga/LlamaFactory
    repository, so the divergence was resolved by refreshing the citation, as above.

    `torchtune` left the set on 2026-11-16, when the finetuning_code refresh re-read its
    openness sources against the declared repository's raw files.

    `hindsight` joined on 2026-12-21: Vectorize took the name Hindsight AI and moved
    vectorize-io/hindsight to hindsightai/hindsight, which the GitHub API confirmed as the same
    repository that day. The declaration followed; its citations name the old path, which
    redirects, until the product's axes are next re-read.
    """
    assert {f[0] for f in divergent_citations(ROOT)} == {
        "e2b-sandbox", "fastmcp", "giskard", "hindsight", "librechat", "nemo-guardrails",
        "opencode", "sandbox-runtime", "verl",
    }


def test_the_real_corpus_holds_at_its_known_count():
    """Report-only today, so this pins the remaining set rather than asserting it is empty.

    Every finding is a product whose adoption route would change if the repository were
    declared, which is the decision this check cannot make for anyone. Lower it as they are
    resolved; when it reaches zero the check becomes a build.validate error.

    Counting raw file URLs (#773) raised it from 8 citations to 25 across 23 products, because
    kaggle-models and vals-ai each cite two repositories. Most of the new ones are a closed
    hosted service citing its own client SDK, docs or runner repository to show that the
    service's code is NOT there. That is evidence against open source, not a missing
    declaration. Only agent2agent-protocol and model-context-protocol cited their own source.

    Lowered to 22 on 2026-10-03. text-generation-inference declared the repository it cites; its
    adoption level is unchanged, because the archived repository's stars band at the same level its
    recorded reported traction does. Both protocols declared their specification repository
    together with the reference SDK packages their adoption is read from, as ag-ui does.

    Raised to 25 on 2026-10-07 by the data_hubs research tranche: kaggle-datasets (kagglehub and
    the Kaggle CLI, two citations) and uci-ml-repository (ucimlrepo) each cite a client of a closed
    hosted catalog to show that the catalog's code is not there, the kaggle-models shape. Declaring a client would read its
    downloads as the catalog's adoption.

    Lowered to 10 on 2026-10-08 by a maintainer ruling on that shape: a closed hosted service's
    client SDK or docs repository does not establish the service's `source`, so those citations
    keep their place as provenance and drop `source` from `establishes`. That cleared 15 findings
    across 13 products (cursor, datadog-llm-observability, exa-search-api, huggingface-hub-platform,
    kaggle-datasets, kaggle-models, lamini, modelscope, ollama-library, ragaai-catalyst,
    replit-agent-code-execution-api, tavily-search-api, uci-ml-repository). What remains is a
    different shape: a component or adjacent project cited for a partial or closed reading
    (google-cloud-run's gVisor, predibase's LoRAX), or a harness that is part of the product
    (vals-ai), each wanting its own decision.

    Raised to 11 on 2026-10-08 by the data_hubs publication: the-cancer-imaging-archive cites
    CBIIT/NBIA-TCIA, the BSD-3-Clause DICOM archive it is retiring, to show that only part of the
    service's code is published (source: partial). Declaring it would read a component's stars as
    the archive's adoption.

    Raised to 12 on 2026-10-08 by R-2026-10-08-zc: amazon-q-developer cites
    aws/amazon-q-developer-cli, the MIT client of a closed AWS service, as the open part that makes
    it source-available. The same shape: declaring the client would read its stars as the service's
    adoption.

    Raised to 13 on 2026-11-16 by the evaluation_code refresh: artificial-analysis-intelligence-index
    already cited ArtificialAnalysis/Stirrup, its open agent harness, to show what of the index is
    published; the github.com page returns 403 to the fetcher, so the citation moved to the
    repository's raw files, which this check counts. The same shape: declaring the harness would read
    its stars as the index's adoption.

    Lowered to 12 on 2026-12-12: qualcomm-ai-engine-direct's qai-appbuilder page shows the BSD
    3-Clause wrapper, not the SDK, so it no longer establishes the SDK's `source`; the QAIRT
    zip's file listing does. The wrapper page stays as provenance, the kaggle-models shape.

    Lowered to 11 on 2026-12-13 by the source moves under R-2026-12-13-c to -h. amazon-q-developer,
    patronus-evaluation-platform and predibase moved to closed, and the repositories they cited (a
    superseded CLI, a client SDK, and LoRAX, a separately released project) no longer establish
    `source`. huggingface-hub-platform and pipedream moved to partial and now cite the part of the
    service each publishes, huggingface/dataset-viewer and PipedreamHQ/pipedream. Both follow
    the-cancer-imaging-archive: declaring either would read a component's stars as the service's
    adoption.
    """
    findings = undeclared_citations(ROOT)
    assert len(findings) == 11, [f[0] for f in findings]
    assert {f[0] for f in findings} == {
        "apify", "artificial-analysis-intelligence-index", "aws-neuron",
        "chatbot-arena", "cloudflare-sandboxes", "google-cloud-run",
        "huggingface-hub-platform", "pipedream",
        "the-cancer-imaging-archive", "vals-ai",
    }
