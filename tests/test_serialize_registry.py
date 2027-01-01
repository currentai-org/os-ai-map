"""Tests for the registry serializer.

The registry is the identity layer — what exists — so these tests concentrate on
the two things that would silently corrupt downstream joins: identifier parsing
and reference integrity.
"""

from build import data_format
from build.serialize_registry import (
    ROOT,
    TABLES,
    artifact_id,
    build_registry,
    category_layers,
    data_only_rows,
    end_of_life_row,
)
from build.validate import load_sources


def _sources(products=None, organizations=None, categories=None, taxonomy=None):
    return {
        "products": products or {},
        "organizations": organizations or {},
        "categories": categories or {},
        "taxonomy": taxonomy or {"arcs": []},
    }


def test_artifact_id_reduces_urls_to_api_identifiers():
    # github ids keep their declared casing -- registry.product_artifacts is joined against
    # signal tables on raw equality, so `artifact_id` must not rewrite it. Comparisons that
    # need case-insensitivity go through `identity.fold_for_proposal`, not this function.
    assert artifact_id("github", "https://github.com/allenai/OLMo") == "allenai/OLMo"
    assert artifact_id("github", "https://github.com/allenai/OLMo/") == "allenai/OLMo"
    assert (
        artifact_id("huggingface_dataset", "https://huggingface.co/datasets/allenai/c4")
        == "allenai/c4"
    )
    assert (
        artifact_id("huggingface_model", "https://huggingface.co/allenai/Olmo-3-1025-7B")
        == "allenai/Olmo-3-1025-7B"
    )
    assert artifact_id("pypi", "https://pypi.org/project/accelerate/") == "accelerate"


def test_artifact_id_rejects_org_level_github_urls():
    """An org page names no repo, so it cannot be measured as one."""
    assert artifact_id("github", "https://github.com/arduino") is None
    assert artifact_id("github", "https://github.com/lmstudio-ai") is None


def test_huggingface_model_pattern_does_not_swallow_datasets():
    assert artifact_id("huggingface_model", "https://huggingface.co/datasets/allenai/c4") is None


def test_category_layer_is_derived_from_the_arc():
    taxonomy = {
        "arcs": [
            {"name": "Model components", "layer": "model_components",
             "groups": [{"name": "Models", "slug": "models", "categories": ["base"]}]},
            {"name": "Infrastructure", "layer": "infrastructure",
             "groups": [{"name": "Platform", "slug": "platform", "categories": ["deployment"]}]},
        ]
    }
    layers = category_layers(taxonomy)
    assert layers["base"] == ("Model components", "model_components", "Models", "models")
    assert layers["deployment"] == ("Infrastructure", "infrastructure", "Platform", "platform")


def test_category_layer_accepts_lifecycle_entries():
    taxonomy = {
        "arcs": [
            {
                "name": "Infrastructure",
                "layer": "infrastructure",
                "groups": [{"name": "Platform", "slug": "platform",
                            "categories": [{"name": "storage", "status": "preliminary"}]}],
            }
        ]
    }
    assert category_layers(taxonomy)["storage"] == (
        "Infrastructure", "infrastructure", "Platform", "platform")


def test_membership_is_inverted_into_join_tables():
    sources = _sources(
        products={"olmo": {"display_name": "OLMo", "type": "model"}},
        organizations={"ai2": {"display_name": "Ai2", "type": "nonprofit", "products": ["olmo"]}},
        categories={"base": {"display_name": "Base", "weights": {}, "products": ["olmo"]}},
        taxonomy={"arcs": [{"name": "Model components", "layer": "model_components", "groups": [{"name": "Group", "slug": "group", "categories": ["base"]}]}]},
    )
    tables, errors, warnings = build_registry(sources)
    assert errors == []
    assert warnings == []
    assert tables["product_categories"] == [{"product_slug": "olmo", "category_slug": "base"}]
    assert tables["product_organizations"] == [{"product_slug": "olmo", "org_slug": "ai2"}]


def test_dangling_references_are_errors():
    sources = _sources(
        products={},
        organizations={"ai2": {"products": ["ghost"]}},
        categories={"base": {"weights": {}, "products": ["ghost"]}},
        taxonomy={"arcs": [{"name": "A", "layer": "a", "groups": [{"name": "Group", "slug": "group", "categories": ["base"]}]}]},
    )
    _, errors, _ = build_registry(sources)
    assert any("unknown product 'ghost'" in e for e in errors)


def test_orphan_products_are_errors():
    sources = _sources(
        products={"lonely": {"display_name": "Lonely", "type": "software"}},
    )
    _, errors, _ = build_registry(sources)
    assert any("'lonely' is in no category" in e for e in errors)
    assert any("'lonely' has no organization" in e for e in errors)


def test_a_product_with_no_category_has_no_category_row_where_that_is_allowed():
    sources = _sources(
        products={"loose": {"display_name": "Loose", "type": "software"}},
        organizations={"ai2": {"products": ["loose"]}},
    )
    tables, errors, _ = build_registry(sources | {"category_optional": True})
    assert errors == []
    assert [row["slug"] for row in tables["products"]] == ["loose"]
    assert tables["product_categories"] == []


def test_category_outside_every_arc_is_an_error():
    sources = _sources(categories={"floating": {"weights": {}, "products": []}})
    _, errors, _ = build_registry(sources)
    assert any("'floating' sits in no arc" in e for e in errors)


def test_unaddressable_artifact_is_a_warning_not_an_error():
    """Coverage is lost but no join breaks, and the fix is a curation decision."""
    sources = _sources(
        products={"lm-studio": {"type": "software", "github": [{"url": "https://github.com/lmstudio-ai"}]}},
        organizations={"lms": {"products": ["lm-studio"]}},
        categories={"ui": {"weights": {}, "products": ["lm-studio"]}},
        taxonomy={"arcs": [{"name": "Product / UX", "layer": "product_ux", "groups": [{"name": "Group", "slug": "group", "categories": ["ui"]}]}]},
    )
    tables, errors, warnings = build_registry(sources)
    assert errors == []
    assert any("names no repo" in w for w in warnings)
    assert tables["product_artifacts"] == []


def test_shared_display_name_is_a_warning_naming_both_products_and_categories():
    """Slugs are unique because they are filenames, so nothing caught two products
    wearing one label. They render as two identical entries and a reader cannot tell
    whether the map is double counting. The warning has to name the categories,
    because base-vs-finetuned is the pair that is usually one product entered twice
    while two categories on the same layer is usually two real surfaces."""
    sources = _sources(
        products={
            "nemotron-3": {"type": "model", "display_name": "Nemotron 3"},
            "nemotron-3-nvidia": {"type": "model", "display_name": "Nemotron 3"},
        },
        organizations={"nvidia": {"products": ["nemotron-3", "nemotron-3-nvidia"]}},
        categories={
            "base_pretrained": {"weights": {}, "products": ["nemotron-3"]},
            "finetuned_chat": {"weights": {}, "products": ["nemotron-3-nvidia"]},
        },
        taxonomy={
            "arcs": [
                {
                    "name": "Model",
                    "layer": "model",
                    "groups": [{"name": "Group", "slug": "group", "categories": ["base_pretrained", "finetuned_chat"]}],
                }
            ]
        },
    )
    _, errors, warnings = build_registry(sources)
    assert errors == [], "a collision must not fail the build; the fix is a curation call"
    hits = [w for w in warnings if "display_name" in w]
    assert len(hits) == 1, hits
    assert "'Nemotron 3'" in hits[0]
    for token in ("nemotron-3", "nemotron-3-nvidia", "base_pretrained", "finetuned_chat"):
        assert token in hits[0], f"{token!r} missing from {hits[0]!r}"


def test_distinct_display_names_produce_no_collision_warning():
    _, _, warnings = build_registry(_sources())
    assert [w for w in warnings if "display_name" in w] == []


def test_every_declared_table_is_populated_or_present():
    tables, _, _ = build_registry(_sources())
    assert set(tables) == set(TABLES)


def test_tail_products_serialize_without_becoming_head_products():
    sources = _sources(
        categories={"storage": {"display_name": "Storage", "weights": {}, "products": []}},
        taxonomy={
            "arcs": [
                {
                    "name": "Infrastructure",
                    "layer": "infrastructure",
                    "groups": [{"name": "Group", "slug": "group", "categories": [{"name": "storage", "status": "preliminary"}]}],
                }
            ]
        },
    )
    sources["registry"] = {
        "storage": {
            "category": "storage",
            "products": [
                {
                    "slug": "lancedb",
                    "display_name": "LanceDB",
                    "type": "software",
                    "org": "lancedb",
                    "github": "lancedb/lancedb",
                }
            ],
        }
    }
    tables, errors, _ = build_registry(sources)
    assert errors == []
    assert tables["products"] == []
    assert tables["tail_products"] == [
        {
            "slug": "lancedb",
            "display_name": "LanceDB",
            "product_type": "software",
            "org_slug": "lancedb",
            "category_slug": "storage",
            "artifact_kind": "github",
            "artifact_id": "lancedb/lancedb",
            "artifact_url": "https://github.com/lancedb/lancedb",
        }
    ]
    assert tables["categories"][0]["status"] == "preliminary"


def test_tail_row_with_only_crates_serializes_with_the_crate_id():
    """#365 let a crates-only tail row validate; it must not then vanish from tail_products."""
    sources = _sources(
        categories={"storage": {"display_name": "Storage", "weights": {}, "products": []}},
        taxonomy={
            "arcs": [
                {
                    "name": "Infrastructure",
                    "layer": "infrastructure",
                    "groups": [{"name": "Group", "slug": "group", "categories": [{"name": "storage", "status": "preliminary"}]}],
                }
            ]
        },
    )
    sources["registry"] = {
        "storage": {
            "category": "storage",
            "products": [
                {
                    "slug": "some-crate",
                    "display_name": "Some Crate",
                    "type": "software",
                    "org": "acme",
                    "crates": "some-crate",
                }
            ],
        }
    }
    tables, errors, _ = build_registry(sources)
    assert errors == []
    assert tables["tail_products"] == [
        {
            "slug": "some-crate",
            "display_name": "Some Crate",
            "product_type": "software",
            "org_slug": "acme",
            "category_slug": "storage",
            "artifact_kind": "crates",
            "artifact_id": "some-crate",
            "artifact_url": "https://crates.io/crates/some-crate",
        }
    ]


def test_not_primary_channel_rides_along_on_the_artifact_row():
    """The reason declared on the URL wrapper reaches `registry.product_artifacts` as a column.
    The two warehouse models that band package downloads were written against it and resolved
    NULL until this existed (#562). The artifact is emitted exactly as any other -- the exemption
    is carried beside it, never instead of it -- and an artifact with no declaration carries an
    empty string rather than a missing key, so the column is rectangular."""
    sources = _sources(
        products={
            "widgetco": {
                "display_name": "WidgetCo",
                "type": "software",
                "github": [{"url": "https://github.com/widgetco/widgetco"}],
                "npm": [
                    {
                        "url": "https://www.npmjs.com/package/@widgetco/widget",
                        "not_primary_channel": "An embeddable widget, not the self-hosted platform.",
                    }
                ],
            }
        },
        organizations={"widgetco": {"products": ["widgetco"]}},
        categories={"ui": {"products": ["widgetco"]}},
        taxonomy={"arcs": [{"name": "Applications", "layer": "applications", "groups": [{"name": "Group", "slug": "group", "categories": ["ui"]}]}]},
    )
    tables, errors, _ = build_registry(sources)
    assert errors == []
    rows = {r["artifact_kind"]: r for r in tables["product_artifacts"]}
    assert set(rows) == {"github", "npm"}
    assert rows["npm"]["artifact_id"] == "@widgetco/widget"
    assert rows["npm"]["not_primary_channel"] == "An embeddable widget, not the self-hosted platform."
    assert rows["github"]["not_primary_channel"] == ""
    assert "not_primary_channel" in TABLES["product_artifacts"]


AFROBENCH_MEMBERS = (
    "Sunbird/salt",
    "masakhane/AfriADR",
    "masakhane/InjongoIntent",
    "masakhane/afrimgsm",
    "masakhane/afrimmlu",
    "masakhane/afriqa-gold-passages",
    "masakhane/afrisenti",
    "masakhane/afrixnli",
    "masakhane/mafand",
    "masakhane/masakhaner-x",
    "masakhane/masakhanews",
    "masakhane/masakhapos",
    "masakhane/ntrex_african",
    "masakhane/uhura-arc-easy",
)


SPEECH_MODEL_PACKAGES = {
    "kokoro": "kokoro",
    "chatterbox": "chatterbox-tts",
    "qwen-asr": "qwen-asr",
    "qwen-tts": "qwen-tts",
    "f5-tts": "f5-tts",
    "voxcpm": "voxcpm",
    "moshi": "moshi",
    # The second speech_audio tranche: the same decision, one more model.
    "omnivoice": "omnivoice",
}

VISION_MODEL_PACKAGES = {
    "depth-anything": "depth-anything-3",
    "segment-anything": "sam3",
}


# R-2026-10-08-p: a record banding on reported traction declares its GitHub repository not
# primary for adoption, so the stars route stops applying.
TRACTION_REPOSITORIES = [
    ("axelera-metis-aipu", "axelera-ai-hub/voyager-sdk"), ("beagley-ai", "beagleboard/beagley-ai"),
    ("claude-code", "anthropics/claude-code"), ("codex-cli", "openai/codex"),
    ("compar-ia", "betagouv/ComparIA"), ("confer", "ConferLabs/confer-proxy"),
    ("confer", "ConferLabs/confer-image"), ("coop", "roostorg/coop"),
    ("executorch", "pytorch/executorch"), ("google-coral-dev-board", "google-coral/libedgetpu"),
    ("hailo-10h", "hailo-ai/hailo_model_zoo_genai"), ("hailo-8", "hailo-ai/hailort"),
    ("inspect-ai", "UKGovernmentBEIS/inspect_ai"), ("kata-containers", "kata-containers/kata-containers"),
    ("khadas-edge2", "khadas/fenix"), ("lumo", "ProtonLumo/ios-lumo"), ("lumo", "ProtonLumo/android-lumo"),
    ("memryx-mx3", "memryx/MxAccl"), ("nvidia-jetson-agx-orin", "OE4T/meta-tegra"),
    ("nvidia-jetson-orin-nano-super-developer-kit", "OE4T/meta-tegra"),
    ("nvidia-jetson-orin-nx", "OE4T/meta-tegra"), ("opencompass", "open-compass/opencompass"),
    ("openfn", "OpenFn/lightning"), ("openhands", "OpenHands/OpenHands"), ("openpcc", "openpcc/openpcc"),
    ("openrlhf", "OpenRLHF/OpenRLHF"), ("orange-pi-5", "orangepi-xunlong/orangepi-build"),
    ("osprey", "roostorg/osprey"), ("osworld", "xlang-ai/OSWorld"),
    ("privatemode", "edgelesssys/privatemode-public"), ("radxa-rock-5b", "radxa-repo/bsp"),
    ("rockchip-rk3588", "airockchip/rknn-toolkit2"), ("sipeed-maixcam", "sipeed/MaixPy"),
    ("ti-am67a", "TexasInstruments/edgeai-tidl-tools"), ("webcontainers", "stackblitz/webcontainer-core"),
    ("zed", "zed-industries/zed"), ("helm", "stanford-crfm/helm"), ("swe-bench", "SWE-bench/SWE-bench"),
    # Added 2026-10-09 by the llama-cpp relabel from usage_volume to reported_traction.
    ("llama-cpp", "ggml-org/llama.cpp"),
    # Added 2026-10-13 by the Alpha stack promotions: hasher-matcher-actioner's repository is the
    # ThreatExchange monorepo, public-ai-inference-utility's is its portal and gateway, and
    # bubblewrap installs through distribution packages; all three band on reported traction.
    ("hasher-matcher-actioner", "facebook/ThreatExchange"),
    ("public-ai-inference-utility", "forpublicai/platform.publicai.co"),
    ("bubblewrap", "containers/bubblewrap"),
    # Added 2026-12-04 by the tinfoil add-product: the chat app, model router and CVM image repos of a
    # hosted service that bands on reported traction, the same shape as confer and privatemode.
    ("tinfoil", "tinfoilsh/tinfoil-chat"), ("tinfoil", "tinfoilsh/confidential-model-router"),
    ("tinfoil", "tinfoilsh/cvmimage"),
    # Added 2026-12-13 by #1207: lumo declares its desktop client, which its openness source cites,
    # and bands on reported traction like its mobile clients.
    ("lumo", "ProtonLumo/lumo-desktop"),
]
# R-2026-10-08-r: the measured package is not how the product is used.
RULED_PACKAGES = {
    ("exa-search-api", "pypi", "exa-py"), ("firecrawl", "pypi", "firecrawl-py"),
    ("langsmith", "pypi", "langsmith"), ("helm", "pypi", "crfm-helm"), ("swe-bench", "pypi", "swebench"),
    ("swe-agent", "pypi", "sweagent"), ("zentropi-cope", "huggingface_model", "zentropi-ai/cope-a-9b"),
    ("langflow", "pypi", "langflow"), ("n8n", "npm", "n8n"),
    # tinfoil's API SDKs count developer integrations and miss the chat app, its consumer channel.
    ("tinfoil", "pypi", "tinfoil"), ("tinfoil", "npm", "tinfoil"),
    # cua-driver's npm SDK is a hard dependency of OpenClaw, whose plugin for it is off by default,
    # so most installs are OpenClaw's: the transitive-dependency case, as with langsmith.
    ("cua-driver", "npm", "@trycua/cua-driver"),
    # MiniCPM-OCR's companion Jev scores OCR output, other publishers' included, and does no OCR.
    ("minicpm-ocr", "huggingface_model", "openbmb/MiniCPM-OCR-Jev"),
}
# The Pi promotion: the coding agent's first npm name, published for four releases before the
# project moved to @mariozechner/pi-coding-agent, is declared for the record and kept out of the
# sum, because nothing installs it now. Kimi Code CLI's promotion does the same for the archived
# Python kimi-cli, a separate predecessor whose downloads install the old tool, not this one.
RETIRED_NAMES = {("pi-coding-agent", "npm", "@mariozechner/coding-agent"),
                 ("kimi-code-cli", "pypi", "kimi-cli")}
# SkyRL's promotion: skyrl-tx and skyrl-train are the package names the backend and trainer shipped
# under before the repository merged them into skyrl, and skyrl-gym is the environment library the
# training extras depend on, so counting it would count those installs twice.
MERGED_PACKAGES = {("skyrl", "pypi", "skyrl-tx"), ("skyrl", "pypi", "skyrl-train"),
                   ("skyrl", "pypi", "skyrl-gym")}
# Muse Glimmer's promotion: a speculative-decoding drafter is an auxiliary checkpoint that cannot
# provide the model's capability on its own, so it is not a distribution of the product. Muse Glimmer
# 1.5 ships three, one for each weight format.
DRAFTER_REPOS = {("muse-glimmer", "huggingface_model", "meta-models/Muse-Glimmer-30B-assistant"),
                 ("muse-glimmer", "huggingface_model", "meta-models/Muse-Glimmer-1.5-30B-assistant"),
                 ("muse-glimmer", "huggingface_model", "meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant"),
                 ("muse-glimmer", "huggingface_model", "meta-models/Muse-Glimmer-1.5-30B-INT4-assistant")}
# R-2026-10-20-a: muse-spark bands on reported traction. Muse Spark Open's Hub weights are one SKU of
# a line whose primary channel, the hosted model in Meta's apps and API, publishes no count.
OPEN_SKU_REPOS = {("muse-spark", "huggingface_model", "meta-models/Muse-Spark-Open-816B-A42B"),
                  ("muse-spark", "huggingface_model", "meta-models/Muse-Spark-Open-816B-A42B-NVFP4")}


def test_the_declared_non_primary_artifacts_are_the_ones_that_were_ruled_on():
    """`hexabot`'s npm widget, `yomo`'s crate, and AfroBench's member datasets, and nothing else.
    A further one would be a curation decision, not a serializer change, and this is where it
    would show up.

    AfroBench (#689) is the third such decision: the suite redistributes fourteen Masakhane and
    Sunbird datasets that people also download on their own, so their downloads are not runs of
    the suite and it bands on its own repository's stars instead.

    qdrant and milvus (#658) are the fourth and fifth: each declares its Python client, which
    counts client installs rather than deployments of the server.

    langtrace (#695) is the sixth: its Python SDK counts instrumented applications rather than
    deployments of the platform.

    carla (the robotics_embodied promotion) is the seventh: the `carla` package is the Python
    client for a separately run CARLA server, so its installs count scripts, not simulators.

    The speech_audio promotion adds seven, all one decision: an open speech model's inference
    package (kokoro, chatterbox-tts, qwen-asr, qwen-tts, f5-tts, voxcpm, moshi) loads its weights
    from the Hub repositories the product declares, so its installs are already inside those
    repositories' downloads and the model bands on the Hub, the unit its ladder declares. The
    second speech_audio tranche adds omnivoice on the same decision.

    zkml (the assurance_evidence second tranche) is the next: its only crates.io release is a
    one-file binary placeholder that does not contain the prover, which is installed by building
    the repository, so crate downloads count nobody who runs it and it bands on stars.

    The classic_ml_cv second tranche adds two more of the speech models' decision: `depth-anything-3`
    and `sam3` install the inference code for Depth Anything 3 and SAM 3, which fetch the checkpoints
    the products declare on the Hub, so both model lines band on the Hub."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    tables, _errors, _warnings = build_registry(load_sources(root))
    declared = {
        (r["product_slug"], r["artifact_kind"], r["artifact_id"])
        for r in tables["product_artifacts"]
        if r["not_primary_channel"]
    }
    assert declared == {
        ("hexabot", "npm", "@hexabot-ai/widget"),
        ("yomo", "crates", "yomo"),
        ("qdrant", "pypi", "qdrant-client"),
        ("milvus", "pypi", "pymilvus"),
        ("langtrace", "pypi", "langtrace-python-sdk"),
        ("carla", "pypi", "carla"),
        ("zkml", "crates", "zkml"),
        # R-2026-12-20-f: a 1.x release line the README no longer installs.
        ("areal", "pypi", "areal"),
        # openmausbot's npm package runs the same app, a minority install path beside the desktop
        # installers it mainly ships through, the same shape as swe-agent's PyPI release.
        ("openmausbot", "npm", "openmausbot"),
        # chandra's inference package loads the Hub weights it declares, the speech models' decision.
        ("chandra", "pypi", "chandra-ocr"),
        # mmaudio's Hub repository holds only .pth files, so the Hub reports zero and measures the
        # file format. It bands on GitHub release downloads of a file every install fetches.
        ("mmaudio", "huggingface_model", "hkchengrex/MMAudio"),
    } | {("afrobench", "huggingface_dataset", repo) for repo in AFROBENCH_MEMBERS} | {
        (slug, "pypi", package) for slug, package in SPEECH_MODEL_PACKAGES.items()
    } | {(slug, "pypi", package) for slug, package in VISION_MODEL_PACKAGES.items()} | {
        (slug, "github", repo) for slug, repo in TRACTION_REPOSITORIES
    } | RULED_PACKAGES | RETIRED_NAMES | MERGED_PACKAGES | DRAFTER_REPOS | OPEN_SKU_REPOS


def test_real_sources_serialize_without_structural_errors():
    from pathlib import Path

    from build.validate import load_sources

    root = Path(__file__).resolve().parents[1]
    tables, errors, _ = build_registry(load_sources(root))
    assert errors == [], f"registry has structural errors: {errors[:5]}"
    assert len(tables["products"]) == len(tables["product_categories"])
    assert len(tables["products"]) == len(tables["product_organizations"])


def test_arxiv_ids_normalize_from_every_form():
    """URL, bare id, arxiv: prefix and version suffix all reduce to the bare id,
    so the DOI is derivable as 10.48550/arXiv.<id> without further parsing."""
    assert artifact_id("arxiv", "https://arxiv.org/abs/2110.14168") == "2110.14168"
    assert artifact_id("arxiv", "https://arxiv.org/pdf/2009.03300v3") == "2009.03300"
    assert artifact_id("arxiv", "https://arxiv.org/pdf/2009.03300v3.pdf") == "2009.03300"
    assert artifact_id("arxiv", "arxiv:1803.05457") == "1803.05457"
    assert artifact_id("arxiv", "2311.12022") == "2311.12022"


def test_arxiv_rejects_non_identifiers():
    assert artifact_id("arxiv", "https://arxiv.org/abs/not-an-id") is None
    assert artifact_id("arxiv", "") is None


def test_arxiv_artifacts_serialize_like_any_other_kind():
    sources = _sources(
        products={
            "gsm8k": {
                "display_name": "GSM8K",
                "type": "dataset",
                "arxiv": [{"url": "https://arxiv.org/abs/2110.14168"}],
            }
        },
        organizations={"openai": {"products": ["gsm8k"]}},
        categories={"bench": {"weights": {}, "products": ["gsm8k"]}},
        taxonomy={"arcs": [{"name": "Model components", "layer": "model_components", "groups": [{"name": "Group", "slug": "group", "categories": ["bench"]}]}]},
    )
    tables, errors, _ = build_registry(sources)
    assert errors == []
    assert tables["product_artifacts"] == [
        {
            "product_slug": "gsm8k",
            "product_type": "dataset",
            "artifact_kind": "arxiv",
            "artifact_id": "2110.14168",
            "artifact_url": "https://arxiv.org/abs/2110.14168",
            "not_primary_channel": "",
        }
    ]


def test_resolution_ledger_table_has_one_row_per_ruling():
    tables, errors, _ = build_registry(_sources())
    rows = tables["resolution_ledger"]
    assert not errors
    keys = [(r["artifact_kind"], r["artifact_id"], r["relation"], r["resolves_to"]) for r in rows]
    assert len(keys) == len(set(keys))
    assert all(r["relation"] in ("product_equivalence", "product_membership") for r in rows)


def test_organizations_github_is_the_first_declared_url_not_a_sorted_one():
    """`organizations.github` is flattened to a single value -- the FIRST declared account
    URL, matching every other single-valued column in this table. The full roster (and every
    other platform) lives in org_handles, not here."""
    sources = _sources(
        organizations={
            "zeta-labs": {
                "products": [],
                "github": [
                    {"url": "https://github.com/zeta-two"},
                    {"url": "https://github.com/zeta-one"},
                ],
            }
        },
    )
    tables, _, _ = build_registry(sources)
    row = next(r for r in tables["organizations"] if r["slug"] == "zeta-labs")
    assert row["github"] == "https://github.com/zeta-two", "must be the first DECLARED url"


def test_organizations_github_is_empty_string_with_no_account():
    tables, _, _ = build_registry(_sources(organizations={"acme": {"products": []}}))
    row = next(r for r in tables["organizations"] if r["slug"] == "acme")
    assert row["github"] == ""


# --- org_handles ---------------------------------------------------------------------

def test_org_handles_table_explodes_every_platform_and_sorts():
    sources = _sources(organizations={"meta": {"products": []}, "acme": {"products": []}})
    sources["org_handles"] = {
        "handles": [
            {"org": "acme", "platform": "homepage_domain", "handle": "acme.example"},
            {"org": "meta", "platform": "github", "handle": "meta-llama"},
            {"org": "acme", "platform": "github", "handle": "acme-labs"},
            {"org": "meta", "platform": "huggingface", "handle": "meta-hf"},
        ]
    }
    tables, errors, _ = build_registry(sources)
    assert errors == []
    assert tables["org_handles"] == [
        {"platform": "github", "handle": "acme-labs", "org_slug": "acme"},
        {"platform": "github", "handle": "meta-llama", "org_slug": "meta"},
        {"platform": "homepage_domain", "handle": "acme.example", "org_slug": "acme"},
        {"platform": "huggingface", "handle": "meta-hf", "org_slug": "meta"},
    ]


def test_org_handles_naming_unknown_org_is_an_error_not_a_silent_drop():
    sources = _sources(organizations={"meta": {"products": []}})
    sources["org_handles"] = {
        "handles": [{"org": "no-such-org", "platform": "github", "handle": "whatever"}]
    }
    tables, errors, _ = build_registry(sources)
    assert any("unknown organization" in e and "no-such-org" in e for e in errors)
    assert tables["org_handles"] == []


def test_org_handles_table_empty_when_the_file_is_absent():
    """`_sources()` carries no `org_handles` key at all -- the same missing-key tolerance
    every other optional source (`registry`, `model_families`) already has."""
    tables, errors, _ = build_registry(_sources())
    assert errors == []
    assert tables["org_handles"] == []


# --- model_families -------------------------------------------------------------------

def test_model_families_table_shape_and_sort_order():
    sources = _sources(
        products={
            "llama": {"type": "model", "display_name": "Llama"},
            "grok": {"type": "model", "display_name": "Grok"},
        },
    )
    sources["model_families"] = {
        "families": [
            {"pattern": "llama-*", "product": "llama", "decided_in": "#2", "note": "b" * 20},
            {"pattern": "grok-*", "product": "grok", "decided_in": "#1", "note": "a" * 20},
        ]
    }
    tables, errors, _ = build_registry(sources)
    assert not [e for e in errors if "model_families" in e]
    assert [r["pattern"] for r in tables["model_families"]] == ["grok-*", "llama-*"]
    assert tables["model_families"][0] == {
        "pattern": "grok-*",
        "product_slug": "grok",
        "note": "a" * 20,
        "decided_in": "#1",
    }


def test_model_families_unknown_product_is_an_error_not_a_silent_drop():
    sources = _sources()
    sources["model_families"] = {
        "families": [
            {"pattern": "ghost-*", "product": "ghost", "decided_in": "#1", "note": "x" * 20},
        ]
    }
    tables, errors, _ = build_registry(sources)
    assert any("unknown product 'ghost'" in e for e in errors)
    assert tables["model_families"] == []


def test_model_families_table_empty_when_the_file_is_absent():
    tables, errors, _ = build_registry(_sources())
    assert errors == []
    assert tables["model_families"] == []


def test_product_aliases_table_matches_the_payload_alias_map():
    sources = load_sources(ROOT)
    tables, _, _ = build_registry(sources)
    from build.serialize import _aliases

    from build.validate import published_products

    published = published_products(sources.get("taxonomy") or {}, sources["categories"])
    payload_aliases = _aliases(
        sources["products"], sources["organizations"], published=published, org_slugs=set()
    )["products"]
    assert {(r["alias"], r["product_slug"]) for r in tables["product_aliases"]} == set(
        payload_aliases.items()
    )


def test_categories_export_carries_the_group_columns():
    """`group_name` and `group_slug` land beside `arc_name` and `layer`.

    All four are derived from where the category sits rather than stored on it, so they
    travel together or the export can describe a category's arc without its group.
    """
    sources = _sources(
        products={"olmo": {"display_name": "OLMo", "type": "model"}},
        organizations={"ai2": {"display_name": "Ai2", "type": "nonprofit", "products": ["olmo"]}},
        categories={"base": {"display_name": "Base", "weights": {}, "products": ["olmo"]}},
        taxonomy={"arcs": [{
            "name": "Model components", "layer": "model_components",
            "groups": [{"name": "Models", "slug": "models", "categories": ["base"]}],
        }]},
    )
    tables, errors, _ = build_registry(sources)
    assert errors == []
    row = next(r for r in tables["categories"] if r["slug"] == "base")
    assert (row["arc_name"], row["layer"]) == ("Model components", "model_components")
    assert (row["group_name"], row["group_slug"]) == ("Models", "models")


def test_every_product_with_an_artifact_reaches_the_export():
    """A product whose only artifact is a web page must not read as having none.

    The exceptions are the products `data_format` lets through without an artifact, and the
    ones whose links are all GitHub accounts, which `build_registry` warns about by name.
    """
    data, unreadable = data_format.load(ROOT)
    assert unreadable == []
    tables, errors, warnings = build_registry(load_sources(ROOT), data)
    assert errors == []
    exported = {r["product_slug"] for t in ("product_artifacts", "product_pages") for r in tables[t]}
    missing = set(data["products"]) - exported - data_format.NO_ARTIFACT
    assert {s for s in missing if not any(f"'{s}': github url names no repo" in w for w in warnings)} == set()


def test_each_main_product_joins_an_artifact_it_shares():
    data, _ = data_format.load(ROOT)
    tables, _, _ = build_registry(load_sources(ROOT), data)
    listed: dict[tuple, set] = {}
    for row in tables["product_artifacts"]:
        listed.setdefault((row["artifact_kind"], row["artifact_id"]), set()).add(row["product_slug"])
    for row in tables["product_pages"]:
        listed.setdefault((row["artifact_type"], row["url"]), set()).add(row["product_slug"])
    mains = tables["artifact_main_products"]
    keys = [(r["artifact_kind"], r["artifact_id"]) for r in mains]
    assert mains and len(keys) == len(set(keys))
    for row, key in zip(mains, keys):
        assert row["product_slug"] in listed[key] and len(listed[key]) > 1, key


def _data(products=None, categories=None):
    types = data_format.read_yaml(ROOT / "data" / "artifact_types.yaml")
    return {"artifact_types": types, "products": products or {}, "categories": categories or {}}


def test_product_pages_keep_the_full_address_and_only_web_pages():
    rows, errors = data_only_rows(_data(products={
        "one": {"artifacts": [{"type": "homepage", "url": "https://example.com/One/"},
                              {"type": "repo", "url": "https://github.com/a/b"}]},
        "two": {"artifacts": [{"type": "model", "url": "https://example.com/two"},
                              {"type": "model", "url": "https://huggingface.co/a/b"}]},
    }))
    assert errors == []
    assert rows["product_pages"] == [
        {"product_slug": "one", "artifact_type": "homepage", "url": "https://example.com/One/"},
        {"product_slug": "two", "artifact_type": "model", "url": "https://example.com/two"},
    ]


def test_a_shared_artifact_gets_one_row_naming_its_main_product():
    entry = {"type": "repo", "url": "https://github.com/a/b", "main_product": "two"}
    rows, _ = data_only_rows(_data(products={"one": {"artifacts": [entry]},
                                             "two": {"artifacts": [entry]}}))
    assert rows["artifact_main_products"] == [
        {"artifact_kind": "github", "artifact_id": "a/b",
         "artifact_url": "https://github.com/a/b", "product_slug": "two"}]


def test_preferred_signals_keep_their_order():
    rows, _ = data_only_rows(_data(categories={
        "a": {"preferred_signals": {"adoption": ["pypi_downloads_30d", "github_stars"]}}, "b": {}}))
    assert [(r["category_slug"], r["axis"], r["position"], r["signal"])
            for r in rows["category_preferred_signals"]] == [
        ("a", "adoption", 1, "pypi_downloads_30d"), ("a", "adoption", 2, "github_stars")]


def test_an_ending_with_no_exact_day_has_no_end_date():
    row = end_of_life_row("gone", {
        "on_or_before": "2026-09-11", "source": "https://example.com", "shows": "x",
        "ended": {"confirmed": "2026-09-28", "source": "https://example.com/end"}})
    assert (row["end_date"], row["on_or_before"], row["ended_confirmed"]) == (
        "", "2026-09-11", "2026-09-28")
    assert set(row) == set(TABLES["product_end_of_life"])


def test_organization_aliases_and_category_order():
    tables, _, _ = build_registry(_sources(
        organizations={"ai2": {"display_name": "Ai2", "aliases": ["old-ai2"]}},
        taxonomy={"arcs": [{"name": "A", "layer": "infrastructure", "groups": [
            {"name": "G", "slug": "g", "categories": [
                "zeta", {"name": "alpha", "status": "preliminary"}]}]}]}))
    assert tables["organization_aliases"] == [{"alias": "old-ai2", "org_slug": "ai2"}]
    assert tables["category_order"] == [{"category_slug": "zeta", "display_order": 1},
                                        {"category_slug": "alpha", "display_order": 2}]
