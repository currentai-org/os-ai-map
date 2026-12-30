"""Tests for the repo/warehouse parity gate.

No network. The warehouse half is faked, because what needs testing is the comparison: which
disagreements the gate calls a failure, and which it lets through as a shared abstention.

`local_scores` does read the real `sources/`, on purpose. Its job is to replay what
`check_rubric` would conclude, and a fixture would let the two drift - which is the exact
failure mode this gate exists to catch, one level up.
"""

import build.check_parity as parity
from build.check_parity import as_pair, local_scores
from build.validate import load_sources


def row(product, category, score=None, klass=None, deferred=False, rule=None):
    return {
        "product_slug": product,
        "category_slug": category,
        "openness_score": score,
        "openness_class": klass,
        "is_deferred": deferred,
        "winning_rule_index": rule,
        "dimension_values": "",
        "scoring_note": None,
    }


def run(monkeypatch, published, category=None, verbose=False):
    """Drive main() with a faked warehouse. Returns its exit status."""
    monkeypatch.setattr(parity, "warehouse_scores", lambda _c: published)

    class Args:
        pass

    args = Args()
    args.category = category
    args.verbose = verbose
    monkeypatch.setattr(parity.argparse.ArgumentParser, "parse_args", lambda self: args)
    return parity.main()


def test_local_scores_matches_check_rubrics_split():
    """392 products the ladders decide, 80 the categories defer. The same 472 the warehouse
    publishes, so a change to either number should show up as a failure here first. Was 384
    before Luciole (base_pretrained) and OpenRAG (orchestration_agents) were added, both
    computed rather than deferred, and 386/86 until the verification sweep read megatron-lm
    and recorded the core-gated:ungated its deferral was waiting on. Then 387/85 -> 391/81
    when the sweep reached `inference_code`: reading vllm, apple-core-ml-runtime,
    google-cloud-tpu-inference and qualcomm-ai-engine-direct recorded the `source` and
    `core-gated` values their deferrals had been waiting on, and check_recipe failed until
    the four stale deferrals were removed. Then 391/81 -> 392/80 when compound licenses
    started resolving on all their parts: `smoltalk`'s deferral existed because the ladder
    could not see the `+per-component` half of its license and computed a 5 against a
    recorded 4, and reading the whole value makes it reproduce. Then 392/80 -> 395/77 when
    `core_gated` started reading `self-host`: syfthub, thunderbolt and otari were all deferred
    with the same text, that core-gated is not recorded in a form the ladder can read, and all
    three had recorded it under `self-host`. Then 395/77 -> 400/72 when the keyless clauses
    that were a dimension's only record were promoted to keys: cosmopedia, openthoughts-114k,
    synth, tulu-3-sft-mixture and wildchat-1m all recorded `dataset card present`, and four of
    them `ungated`, as clauses with no colon, which the parser discards. Their five deferral
    texts named that defect and prescribed the fix. No score moved - all five already recorded
    the 5/open the ladder now computes. Then 400/72 -> 405/67 when a license tier stopped
    being resolved ahead of the formula: apify, chatbot-arena, patronus-evaluation-platform,
    artificial-analysis-intelligence-index and confer all record a `source` value the
    software ladder settles on its own, and were abstained on a license no rung deciding
    them was going to read. All five reproduce their recorded 2/source_available. Then
    405/67 -> 410/62 when five vendor licenses joined the `competition_restricted` tier:
    max, dify, open-webui, lobe-chat and autogpt all record `source:public`, which reaches
    the rung that tests the tier, so mapping the license was the only thing left. autogpt
    needed its license recorded by name first - it said `DUAL`, which names no license. That
    rung produces 2/source_available, which is what all five already recorded, so again no
    score moved. Then 410/62 -> 416/56 when the orchestration_agents evidence sweep read the
    repo and pricing page behind ten deferrals: codex-cli, claude-code, cursor, haystack,
    langgraph and hexabot gained the `source` or `core-gated` key their deferral was waiting
    on and every one reproduced its recorded score, so six deferrals came off. Then 416/56 ->
    420/52 when the other four of those ten were ruled on rather than re-read: langchain,
    llama-index, pydantic-ai and zed each rested a 4/open_core on a `commercial:` clause naming
    a paid product sold beside an unwithheld core, which `core_gated` does not ask about, and
    all four moved to the 5/open_source the ladder computes. This is the one recent step where
    published scores MOVED rather than deferrals merely coming off. langgraph did not move: its
    gate is a closed Elastic-2.0 package behind a license key, not a product beside the core.

    Then 420/52 -> 425/47 when the evidence sweep reached inference_code,
    dataset_processing_tools and finetuning_code. Five deferrals came off: sglang,
    text-generation-inference and axolotl recorded `core-gated:ungated` and reproduced their
    5/open_source, while sambanova-cloud and anyscale-fine-tuning recorded `source:closed` and
    reproduced their 1/closed on rung 0 alone. anyscale-fine-tuning is the one worth
    remembering - it already recorded a `source` key, spelled `not-public`, which is outside
    the dimension's enum and carries no value_alias, so the deferral was vocabulary drift
    rather than a missing read. openpipe moved 4/open_core -> 5/open_source on the langchain
    reading: its hosted ART backend is an optional service beside a full-featured open core.
    Three deferrals stayed and had their reasons rewritten as conflicts: aws-neuron
    (`source:partial`, computing 2 against a recorded 1), unsloth (`core-gated:gated` from a
    pricing page selling multi-GPU the free tier does not have, computing 4 against a recorded
    5) and nemo-data-designer (Apache-2.0 and public per NVIDIA's own docs, so the recorded
    1/closed is unreachable at either value of core-gated).

    Then 425/47 -> 432/40 when the sweep reached `evaluation_code` and all seven of its
    deferrals came off, every one reproducing its recorded score. Five are research or public
    artifacts with no vendor at all - bigcodebench, osworld, simpleaudit, open-llm-leaderboard
    and the publicly-funded compar-ia - so `core-gated:ungated` there is an absence of anything
    to sell rather than a judgment about what is sold. The other two settle on `source` alone:
    epoch-ai-benchmarks records `partial`, its org publishing a client library and component
    repos while the engine behind the dashboard and the FrontierMath problems stay unpublished,
    and scale-evaluation records `closed`, its VPC option being a customer-cloud deployment of a
    proprietary product rather than published source.

    Then 432/40 -> 437/35 when the sweep reached `ui_api` and all five of its deferrals came
    off, every one reproducing its recorded score. deepseek-chat, doubao and meta-ai record
    `source:closed` and settle on rung 0 alone - Meta's own AI Terms grant "rights of access
    and use" to a service Meta runs and nothing more. nextchat records `source:public` and
    `core-gated:gated`: its Enterprise Edition sells a private deployment with an admin panel,
    permission control and an internal knowledge base, none of which is in the MIT repo, whose
    own features list says all data stays local in the browser. continue records
    `core-gated:ungated` - the whole monorepo is Apache-2.0 with no ee/ directory, and its
    "Enterprise License Key" turns out to be published Apache-2.0 code carrying only a
    customerId, an expiry and a control-plane apiUrl, unlocking no client feature.

    Then 437/35 -> 438/34 when the sweep reached `telemetry_observability`, where only one of
    four deferrals came off. langfuse closed at the 4 it already had: its root LICENSE carves
    ee/, web/src/ee/ and worker/src/ee/ out of MIT and under an Enterprise License, ee/src
    ships a license check, and web/src/ee/features holds multi-tenant SSO, the audit-log
    viewer, the admin API and billing. The other three each turned out to be blocked on
    something other than the missing key and stayed deferred as conflicts: agentops (app/
    ships the whole self-hostable platform, so nothing is gated, but app/LICENSE is Elastic
    2.0 rather than the recorded MIT, so the ladder reaches 5 or 2 and never 4), langtrace
    (abstains on the tier, its license recorded as the unmappable `app=AGPL-3.0`, and on the
    evidence ungated with a cloud tier the vendor charges nothing for, computing 5 against a
    recorded 4) and weave (the Apache-2.0 repo publishes an SDK and a trace-server library but
    no UI, no deployment manifest and not the HTTP service, which its own README places in
    W&B's closed core repo - `source:partial`, computing 2 against a recorded 4).

    Then 438/34 -> 442/30 when the sweep reached `agent_tools_protocols` and `ml_frameworks`.
    Four of those five deferrals came off, each reproducing its recorded 5/open_source on a
    `core-gated:ungated` that rests on there being no vendor at all rather than on a pricing
    page: agent2agent-protocol is an LF project whose six reference SDKs are separate public
    repos, yomo publishes its whole Rust runtime in src/ while Vivgrid sells a hosted platform
    that the README does not mention, feluda ships all nine of its operators under one GPL-3.0
    license for a civic-tech non-profit, and pysyft publishes eleven syft-* packages and runs
    on cloud storage the user already owns. model-context-protocol stayed, and its reason was
    rewritten: source and core-gated are now recorded, but its LICENSE splits three ways and
    the CC-BY-4.0 documentation branch maps to no tier, so the ladder abstains on the license
    rather than on the missing keys the old reason blamed.

    Then 446/26 -> 448/24 when a card read closed mt-bench and livebench in
    `benchmark_eval_data`. Neither needed a license: both already recorded one the ladder
    reads, and what the top rung was missing was a documentation key, which it asks for
    deliberately so a product recording nothing cannot reach 5 by default. Both document
    themselves in the repository rather than on a Hub card - FastChat's llm_judge README for
    mt-bench, a datasheets-for-datasets questionnaire for livebench - and recording that
    reproduces the 5/open each already carried.

    Before that, 442/30 -> 446/26 when the four guardrail-model deferrals in `safeguards` came off.
    All four were recorded 4/open_weights against a ladder computing 3, and all four dropped
    to 3 rather than the ladder bending. qwen3guard, granite-guardian and gpt-oss-safeguard
    were one case argued once - Apache-2.0 weights, `data:not-released`, no recipe published -
    and the 4-rung needs the post-training data AND the fine-tuning pipeline, so the recorded
    4 was crediting a recipe the products' own cards say does not exist. wildguard looked
    different and was settled by reading the project rather than by judgment: its `data:open`
    is real, the WildGuardMix corpus is public, but `allenai/wildguard` ships nine files with
    no trainer and no training config, its companion Safety-Eval repo is an evaluation suite,
    and the card sends readers to the paper appendix for training details. That is
    `code:partial`, the 4-rung still fails, and open data on its own does not carry it.

    Then 448/24 -> 453/19 when the five conflicts the sweep had left open were ruled on
    rather than re-read, on 2026-08-12. Two were factual errors in the record: agentops
    carried the root MIT that covers only its SDK while app/LICENSE is Elastic 2.0, and
    langtrace spelled its license `app=AGPL-3.0`, a scope prefix matching no tier example
    and so blocking every rung that tests one. One was a read recorded but not acted on:
    weave's `source` said `public` while the read established `partial`. The other two
    already computed a score the record disagreed with, and the record moved: unsloth
    4/open_core on its recorded `core-gated:gated`, aws-neuron 2/source_available on its
    recorded `source:partial`. Four of the five moved a published score, in both
    directions. nemo-data-designer stayed deferred - both rungs it can reach test
    core-gated, nobody has read what the NeMo Platform withholds from the published
    library, and a value was not invented to close it.

    Then 453/19 -> 460/12 when the owner ruled on the ten deferrals of the first resolution
    batch, on 2026-08-12. Seven closed. Five were transcription and four of those moved no
    score - gaia's unstated license, humanitys-last-exam's MIT out of a compound key,
    compar-ia-datasets' gate as a token, openhands' enterprise directory as `core-gated:
    gated`. math moved 2 -> 1: recording the DMCA takedown as `access:closed` lands it on the
    rung for data that is not distributed rather than the gated rung the record assumed.
    swe-bench-verified moved 4 -> 5 and nemo-data-designer 1 -> 5, the first on the ruling
    that a repository license governs over a distribution point that states none, the second
    on a read that established the NeMo Platform withholds nothing from the published
    library. Three stayed deferred and each on a rubric gap rather than a missing fact:
    livecodebench and openhermes-2-5 record 3 on unstated licenses the ladder gives no rung,
    and multipl-e records the repository's BSD-3-with-ML-restriction, which this ladder has
    no tier for.

    Then 460/12 -> 465/7 when the second resolution batch ran, on 2026-08-12. Five closed and
    none of them moved a published score. Three were evidence reads whose deferral texts had
    gone stale: jina-reader, maple-ai and privatemode were all recorded as computing a score
    that disagreed with the record, and none of them computed anything by the time they were
    read - #201 and #203 had turned all three into ordinary unanswered dimensions. jina-reader
    and maple-ai gained `core-gated:ungated` on repo and pricing reads, and privatemode gained
    `source:partial`, its recorded `TCB-public` being outside the dimension's enum. The other
    two were rulings. llamafirewall transcribed `source` and `license` off its `framework` and
    `self-host` keys, on the rule that a product is scored on the artifact it ships rather than
    on what it can load - the bundled guard models are separate products here with their own
    scores. raspberry-pi-ai-hat-plus kept its 4 through a new `accessory_host` dimension in the
    hardware ladder, because an accessory tracks the platform it completes. arduino-uno-q is the
    sixth and the only published score that moved, 3/documented -> the 5/open_hardware the ladder
    computes: its design files are openly licensed under CC-BY-SA 4.0, which is the same
    `schematics: open` that puts beagley-ai at 5, and the proprietary SoC the old note cited is a
    reason no rung applies. A cap on proprietary silicon was considered and rejected because every
    board in the category runs on it, so the cap would flatten all 20 to 3 and leave the 4 and 5
    rungs unreachable. Of the six that remain, model-context-protocol and txt360-pipeline both had
    their licenses recorded properly and both still abstain, which is now the finding rather than
    a defect.

    Then 466/6 -> 467/5 on 2026-08-12, when model-context-protocol closed. It did NOT close on
    the rubric ruling it looked like it was waiting for. `permissive_non_osi` did gain a rung
    that day - 3/source_available, on the reasoning that attribution asks less than a
    no-compete clause but a non-OSI license still cannot enter the open bucket under MOF or
    OSAID - and MCP does not reach it. Its CC-BY-4.0 covers documentation other than the
    specifications and had been recorded inside the `license` compound, where
    most-restrictive-wins let a license over the project's PROSE decide the score of the
    artifact you run, pulling a 5 down to a 3. `autogen` records the identical facts under a
    separate `docs:` key the ladder does not read and has always scored 5. MCP now matches it
    and reproduces at 5/open_source, so the published score did not move. The rung stays,
    unexercised and pinned by tests/test_openness_buckets.py, because the ruling it encodes is
    about a license class rather than about one product."""
    computed, deferred = local_scores(None)
    # 467/5 -> 517/5 on 2026-08-18, when compilers and storage were promoted from the tail
    # registry: 50 products in, and no net change to the deferral count. Both promotions turned
    # up one product the shared `osi` tier plainly covered and could not name - liger-kernel on
    # BSD-2-Clause, pgvector on the PostgreSQL License - and both closed the same day when the
    # owner ruled the two names onto the tier. Each was the first product on the map to record
    # its license, so the ruling moved no existing score; the measurement is in software.yaml
    # beside the names.
    #
    # 5 -> 9 -> 5 on 2026-09-11, both moves the same day. The embeddings_retrieval promotion
    # brought 35 products in and added FOUR to the deferral count, which every promotion before
    # this one had avoided. That was deliberate rather than a regression: the earlier promotions
    # closed their unnamed licenses the same day by ruling the names onto a tier, and
    # docs/workflows/promote-category.md step 7 says a promotion may not do that, because
    # extending a shared tier reaches every inheriting category and is a maintainer's call. So the
    # four sat deferred with the reading that would apply recorded beside each. The maintainer then
    # ruled the three names - OpenMDW-1.1 onto permissive_non_osi, Llama-3.2-Community-License onto
    # use_bounded, CC-BY-NC-4.0 onto commercial_forbidden - and all four closed, returning the
    # count to 5. Not one recorded score moved: every product they reach had been hand-placed at
    # exactly the value its tier computes. The measurement is in pretrained.yaml beside the names.
    #
    # 5 -> 4 on 2026-09-12, when `form_factor` landed and `edge_hardware`'s only deferral closed
    # (#219). rockchip-rk3588 was not blocked on a license or on a missing fact: it is an
    # application-processor SoC, and every rung the hardware ladder had turned on `schematics`,
    # which a bare chipset has no answer to. The ladder now asks a chipset whether its datasheets
    # are public and whether anybody can buy one, and never asks it about design files at all,
    # and the product reproduces the 3/documented it already recorded. The remaining four are all license-tier gaps, three of them waiting on
    # the same `unstated` ruling.
    #
    # Held at 4 through the ml_orchestration promotion. `slurm` records GPL-2.0, which this tier
    # did not name, and it briefly deferred; the owner ruled the name into the shared osi tier in
    # the same change rather than leave a product scored by hand, so the deferral opened and
    # closed without the count moving. The measurement behind the ruling is in software.yaml.
    #
    # 4 -> 7 with the document_conversion promotion (#430). All three additions are the same class
    # as the four before them - a license the shared tier does not name, not a missing fact - and
    # all three are recorded with the mechanism the ladder abstains on rather than a description of
    # the product. `chandra` and `surya` ship Apache-2.0 code with model weights under a Datalab
    # modified OpenRAIL-M that the software tier does not list, though it already lists the sibling
    # license on `marker` from the same vendor. `nanonets-ocr` declares no license at all, which is
    # the open question `livecodebench` and `txt360-pipeline` already sit on one ladder over.
    # Recording an increase rather than hiding one: each closes on a tier ruling, not on more work.
    #
    # 7 -> 21 with the language_specific_datasets promotion (#686), 97 products in. All fourteen
    # are license-tier gaps of the kinds above, recorded rather than hand-closed: nine downloadable
    # datasets that state no license (the `unstated` question openhermes-2-5 already sits on), one
    # suite with an unlicensed member, one CC-BY-ND set, and three custom licenses - Microsoft
    # Research, Esethu and the community-governed Kaitiakitanga License. The same change ruled four
    # clear-cut names onto the shared dataset tiers (cc-by-nc-4.0, cc-by-nc-sa-3.0, cc-by-2.5,
    # cc-by) with the owner's sign-off; each of the fourteen closes on a ruling, not on more work.
    #
    # 21 -> 6 on 2026-09-25, when those rulings came. Unstated but published data caps at 2 (an
    # `unstated` rung), a suite takes its most restrictive member, no-derivatives data is 2, and
    # Esethu's bounded commercial use is 3 (`use_bounded`); the Microsoft Research License joined
    # `noncommercial`. That closed thirteen of the fourteen plus `livecodebench` and
    # `openhermes-2-5`, which sat on the same `unstated` question. The Kaitiakitanga License stays
    # deferred until its text is read.
    #
    # 6 -> 5 on 2026-09-26, when it was read: access is by permission and commercial use needs
    # Te Hiku Media's explicit, case-by-case grant, which is commercial use reserved to the
    # licensor. It joined `noncommercial`, and `te-hiku-media-reo-maori-corpus` reproduces its 2.
    #
    # 5 -> 11 with the datacenter_accelerators first tranche (still preliminary). Six of its
    # twelve products cannot reach the hardware ladder's chipset rung: Ironwood and Trainium3 are
    # rent-only, Corsair goes only to select customers, and SambaNova, Qualcomm and IBM publish
    # briefs rather than datasheets. Each closes on a shared hardware.yaml ruling (is rentable or
    # approved-buyer silicon `buyable`?) or on a datasheet being published, not on more work here.
    #
    # 11 -> 14 with the assurance_evidence first tranche (2026-09-26), deliberately, under
    # promote-category step 7: ezkl (`none-declared`, no license grant), deepprove
    # (`Lagrange-License`, evaluation-only) and content-seal (a `CC-BY-NC-4.0` member, which the
    # software ladder does not name) wait on the maintainer's license rulings. Each is hand-placed
    # at 2/source_available, and each closes when its name reaches a software tier.
    #
    # 14 -> 17 on 2026-09-27 with the robotics_embodied first tranche. All three are license names
    # the shared tiers do not carry, recorded rather than hand-closed, each closing on a ruling:
    # `maniskill` (CC-BY-NC-4.0 assets beside Apache-2.0 code), `carla` (an unversioned CC-BY on
    # its assets) and `pybullet` (zlib, OSI-approved but not listed in the osi tier). `gr00t` was
    # briefly a fourth, deferred on a non-commercial license that covers only superseded N1.6 and
    # N1.5 checkpoints; read on its current N1.7 release it computes, and it is not counted here.
    #
    # 17 -> 19 with the classic_ml_cv first-tranche promotion, sixteen products in. Both additions
    # are license-tier gaps on the pretrained ladder, recorded rather than hand-closed per
    # promote-category step 7: `tabpfn`, whose distributed checkpoints carry Prior Labs'
    # non-commercial TABPFN-2.5/2.6/3/3.5 licenses, and `rf-detr`, whose XL and 2XL detection
    # weights carry Roboflow's Platform Model License 1.0. Each closes on a maintainer's tier
    # ruling, not on more work.
    #
    # 19 -> 21 with the multimodal_models promotion. Both additions are license-tier gaps of the same
    # class: `moondream` (Moondream Model License 1.0, a hosted-service limitation) and
    # `nemotron-omni` (the NVIDIA Open Model Agreement, a document separate from the Open Model
    # License the tier names). Each closes on a shared-tier ruling, not on more work.
    #
    # 21 -> 31 with the media_generation promotion, 30 products in. Seven additions are
    # license-tier gaps recorded rather than hand-closed, each with the reading that would apply:
    # FLUX's non-commercial terms, revenue-bounded community licenses (Stability AI Community on
    # stable-diffusion and stable-audio, LTX-2 Community), two territorial exclusions no tier
    # addresses (Tencent Hunyuan on hunyuan-video, MiniMax H3), and liveportrait's MIT weights
    # bundling a non-commercial third-party detector. The other three - wan, qwen-image and
    # hunyuan-3d - are the closed frontier on an open line held by the #720 ruling: the current
    # release is API-only, openness.score is left null, and they close on the maintainer's ruling
    # on availability versus openness. None of the ten closes on more work.
    #
    # 31 -> 32 the same day, when multimodal_models was corrected to the #720 ruling. `qwen-omni`
    # had been scored on Qwen3-Omni as the newest release with downloadable weights; the current
    # release, Qwen3.5-Omni, is API-only, so it is the closed frontier on an open line: both
    # releases recorded, openness.score left null, closing on the maintainer's ruling on
    # availability versus openness rather than on more work.
    #
    # 32 -> 33 with the model_hubs second tranche. `pytorch-hub` is ezkl's case again: the
    # pytorch/hub repository carries no LICENSE file at all (`none-declared`), so it is hand-placed
    # at 2/source_available and closes on the #739 ruling on whether a public repository with no
    # grant maps to `proprietary`, not on more work.
    #
    # 33 -> 36 with the media_generation second tranche, six products in. Three are license-tier
    # gaps recorded rather than hand-closed: `stable-video-diffusion` (the Stability AI Community
    # License that stable-diffusion and stable-audio already wait on), `latentsync` (CreativeML
    # OpenRAIL++-M, which the permissive tier does not name) and `open-sora` (Apache-2.0 weights
    # whose checkpoint repository bundles FLUX.1 [dev] and a Tencent Hunyuan VAE, the liveportrait
    # compound). triposr, mmaudio and diffsynth-studio compute. None of the three closes on more work.
    #
    # 36 -> 37 with the multimodal_models second tranche. `lfm-vl` ships every LFM2.5-VL size under
    # the LFM Open License v1.0, an Apache-based license with a USD 10M annual-revenue threshold that
    # no shared tier names. It is hand-placed at the use_bounded reading, 3/open_weights, and closes
    # on a shared-tier ruling, not on more work.
    #
    # 37 -> 38 with the robotics_embodied second tranche, five products in. `habitat` ships MIT
    # code, but Habitat-Lab distributes its Matterport3D- and Gibson-based task datasets and trained
    # models under CC BY-NC-SA 3.0 US, a name the software tiers do not carry: the maniskill
    # question, recorded rather than hand-closed, and closing on the same ruling.
    #
    # 38 -> 39 with the datacenter_accelerators second tranche. `moore-threads-mtt-s5000` is not a
    # license gap: the hardware chipset rung needs `datasheets: public`, and Moore Threads gives
    # the card's own figures only in its annual report, so it reads `brief`, as SambaNova's SN40L
    # does. It closes on a published datasheet or on a ruling on how thin vendor documentation is
    # read, not on a tier. `huawei-ascend-950`, promoted beside it, computes on that rung.
    #
    # 39 -> 44 with the classic_ml_cv second tranche, thirty-four products in. All five additions
    # are license names the shared tiers do not carry, recorded rather than hand-closed per
    # promote-category step 7, each closing on a maintainer's tier ruling: `gensim` (LGPL-2.1,
    # OSI-approved, not listed in the software osi tier), `dlib` (BSL-1.0 Boost, OSI-approved and
    # distinct from the BSL-1.1 the tier names), `insightface` (MIT code, non-commercial model
    # packs), `dino` (the DINOv3 License) and `segment-anything` (the SAM License on SAM 3 and 3.1).
    # `pycaret` was expected to be a sixth on FSL-1.1-MIT, but that license covers only its 4.0
    # pre-releases; read on the current stable release, MIT 3.3.2, it computes and is not counted.
    #
    # 44 -> 46 with the speech_audio second tranche, seventeen products in. Both additions are
    # license-tier gaps on the model ladder, recorded rather than hand-closed per promote-category
    # step 7: `xtts` (the Coqui Public Model License 1.0.0, non-commercial) and `higgs-audio` (the
    # Boson Higgs TTS 3 Research and Non-Commercial License on its current TTS model, beside
    # Apache-2.0 speech-to-text checkpoints, which also waits on the same TTS-versus-ASR-member
    # ruling as voxtral). Each is hand-placed at 2/restricted and closes on a maintainer's ruling,
    # not on more work.
    #
    # 46 -> 47 the same day, when review of the round-2 integration (#749) asked for `voxtral` to be
    # promoted as a deferred head product like higgs-audio rather than held in the registry. Its
    # licenses are all named (Apache-2.0 on the ASR line, CC-BY-NC-4.0 on the Voxtral TTS member), so
    # this is not a tier gap: it is hand-placed at 2/restricted and closes on the maintainer's ruling
    # on whether a TTS member belongs to the governing release, not on more work.
    #
    # 47 -> 19 on 2026-09-27, when the #739 license rulings landed and 28 deferrals closed. The
    # software ladder gained `noncommercial` and `unstated` tiers (content-seal, maniskill,
    # insightface; ezkl, pytorch-hub, txt360-pipeline) and named zlib, LGPL-2.1, BSL-1.0 and an
    # unversioned CC-BY (pybullet, gensim, dlib, carla). The model and pretrained ladders gained
    # `unstated` (nanonets-ocr), placed the revenue-bound and territorial community licenses in
    # `use_bounded` (stable-diffusion, stable-audio, stable-video-diffusion, ltx, hunyuan-video,
    # minimax-hailuo, lfm-vl, moondream), the vendor non-commercial licenses in
    # `commercial_forbidden` (tabpfn, rf-detr, flux), and OpenRAIL++-M and the NVIDIA Open Model
    # Agreement in `permissive_non_osi` (nemotron-omni). deepprove closed on the ruling that its
    # package metadata governs. The bundled-part rule closed liveportrait, latentsync and open-sora,
    # whose non-commercial parts are required or downloaded by default, and habitat, whose NC task
    # data is optional. What stays: wan, qwen-image, hunyuan-3d and qwen-omni (availability versus
    # openness), voxtral and higgs-audio (the TTS-member question), xtts, chandra, surya, dino,
    # segment-anything and multipl-e (licenses no ruling has placed), and the seven hardware rows.
    #
    # 19 -> 5 on 2026-09-28, when the #753 rulings landed and 14 deferrals closed. The model ladder
    # placed the Coqui Public Model License and the Boson Higgs TTS 3 license in
    # `commercial_forbidden` (xtts, higgs-audio), and the model and pretrained ladders placed Meta's
    # DINOv3 and SAM licenses in `permissive_non_osi` (dino, segment-anything). chandra and surya
    # re-recorded their weights license under the name the Hub text carries,
    # AI-Pubs-Open-RAIL-M-Modified, already in software `competition_restricted`. The dataset
    # ladder's `use_bounded` widened to a purpose bound (multipl-e, 4 -> 3). The TTS-member question
    # was ruled per product: voxtral's TTS is a separate line (2 -> 3) and Higgs TTS 3 governs
    # higgs-audio. wan, qwen-image, hunyuan-3d and qwen-omni are scored 1/closed on their current
    # release, with availability left to #727. hardware.yaml's `retail` gained `rentable`, read as
    # buyable (google-tpu-ironwood, aws-trainium3). What stays is five datacenter_accelerators rows,
    # each on a fact rather than a ruling: d-matrix-corsair goes only to select customers, and
    # sambanova-sn40l, qualcomm-cloud-ai-100, ibm-spyre and moore-threads-mtt-s5000 publish briefs.
    # 5 -> 6 on 2026-10-08, when data_hubs published with atlas-data: the maintainer directed a
    # 5/open_source on its privacy policy's open-source statement, and with no license name or
    # repository published the ladder cannot compute it, so data_hubs defers it and the axis is
    # held in sources/verification_queue.yaml. It comes off when code is published or the score
    # falls to what the ladder computes.
    # 6 -> 16 -> 6 on 2026-11-12: the long-tail promotion pass (#1018) added ten products whose weights
    # license no tier named, and R-2026-11-12-f tiered all nine licenses in the same PR, so every one of
    # them computes and the count returns to atlas-data plus the five datacenter_accelerators rows.
    # 6 -> 7 on 2026-11-13: R-2026-11-13-d removed `CommonCrawl-ToU` from the dataset ladder's
    # open_data examples, so redpajama-data-v2, whose data carries only Common Crawl's terms, maps to
    # no tier and training_synthetic_datasets defers it while its openness is held.
    # 7 -> 8 on 2026-11-20, when agent_memory published: memu's LICENSE.txt is the Apache 2.0 text
    # with section 2's grant rewritten in MIT wording, a modified license no tier names, so
    # agent_memory defers it until a maintainer rules whether a reworded Apache text is `osi`.
    # 8 -> 12 on 2026-11-20, when agent_authorization published with four licenses no tier names:
    # grantex's Orchestrum Personal Use License, the OpenID Foundation copyright license on
    # authzen-authorization-api, and the IETF Trust Legal Provisions on the two IETF drafts. Each is
    # deferred in that category's recipe until a maintainer tiers the license.
    # 12 -> 11 on 2026-12-21, when datacenter_accelerators published: qualcomm-cloud-ai-100's vendor
    # fact landed (a hardware architecture page in Qualcomm's Cloud AI SDK documentation, and the
    # Ultra card in a partner server in Qualcomm's device catalog), so it computes on the chipset
    # rung. Four hardware rows
    # stay, each on a vendor fact rather than a ruling.
    # 11 -> 12 on 2026-12-30: croissant's specification is under CC BY-ND 4.0, which no software tier names,
    # so assurance_evidence defers it until a maintainer rules on no-derivatives text.
    assert len(deferred) == 12
    # 517/5 -> 522/5 on 2026-08-30, when the first five products were promoted out of the
    # agent_tools_protocols tail registry: 5 products in, and no net change to the deferral
    # count. Two licenses the tiers plainly covered and could not name were ruled on that day -
    # MinerU-Open-Source-License and AI-Pubs-Open-RAIL-M-Modified onto `competition_restricted`,
    # and Crawl4AI-Attribution-License onto `permissive_non_osi`, which no product had ever
    # reached. Each was the first product on the map to record its license, so no existing score
    # moved; the measurements are in software.yaml beside the names.
    # 548/5 -> 571/5 on 2026-09-01, the Round 1 calibration tranche: 23 products in across
    # five categories, no net change to the deferral count, and no new license ruling needed -
    # every add recorded a spelling its ladder already tiers (mle-bench's Kaggle corpus lands
    # on the enumerated `per-component` spelling of deferred_to_components).
    # 571/5 -> 589/5 on 2026-09-02, the compilers round-2 promotion: 18 products in, no net
    # change to the deferral count. Two license names the shared software ladder plainly
    # covered and could not name were ruled onto it that day - Apache-2.0-WITH-LLVM-exception
    # (cuda-tile) onto `osi`, NXAI-Community-License (mlstm-kernels) onto
    # `competition_restricted` - each the first product on the map to record its license, so
    # no existing score moved.
    #
    # 589/5 -> 608/5 the same day, the storage and telemetry_observability legs of the same
    # round-2 promotion: 12 storage products in (butterfree rejected on the category boundary)
    # and 7 telemetry_observability products in, no net change to the deferral count. Every
    # add recorded a license spelling the shared software ladder already tiers.
    # Census now lives in tests/goldens/corpus.json; see build/goldens.py.
    assert len(computed) + len(deferred) == len(load_sources(parity.ROOT)["scores"])
    assert not set(computed) & set(deferred)
    # Every one of them reproduces today, so none should abstain.
    assert [key for key, value in computed.items() if value is None] == []


def test_agreement_passes(monkeypatch):
    computed, deferred = local_scores("base_pretrained")
    published = {
        key: row(key[0], key[1], value[0], value[1], rule=0) for key, value in computed.items()
    }
    published.update({key: row(key[0], key[1], deferred=True) for key in deferred})
    assert run(monkeypatch, published, "base_pretrained") == 0


def test_a_different_score_fails(monkeypatch, capsys):
    computed, _ = local_scores("base_pretrained")
    published = {
        key: row(key[0], key[1], value[0], value[1], rule=0) for key, value in computed.items()
    }
    victim = sorted(published)[0]
    published[victim]["openness_score"] = 1
    published[victim]["openness_class"] = "closed"
    assert run(monkeypatch, published, "base_pretrained") == 1
    assert "1 diverge" in capsys.readouterr().out


def test_a_missing_row_fails(monkeypatch, capsys):
    """The shape that hid 36 deferrals when the roster came from the evidence store: a
    product the repo knows about and the warehouse never published at all.

    Also the narrow half of the taxonomy-lag rule: this category IS published, so one absent
    product is drift and must not be waved through as a category awaiting a recompute.
    """
    computed, _ = local_scores("base_pretrained")
    published = {
        key: row(key[0], key[1], value[0], value[1], rule=0) for key, value in computed.items()
    }
    del published[sorted(published)[0]]
    assert run(monkeypatch, published, "base_pretrained") == 1
    out = capsys.readouterr().out
    assert "no row in the warehouse at all" in out
    assert "1 diverge" in out
    assert "0 behind the taxonomy" in out


# ---------------------------------------------------------------------------
# Taxonomy lag (#647). A category that exists on one side only is the warehouse not having
# been re-materialized since a taxonomy change, not the two implementations disagreeing.
#
# These patch `category_changed_days_ago` rather than leaning on the real git dates of a real
# category file, because a test that reads the calendar passes until the category is three
# weeks old and then fails for a reason that has nothing to do with the code. The dating
# function gets its own test against git below.


def test_a_category_the_warehouse_has_not_computed_is_lag_not_drift(monkeypatch, capsys):
    """The #430 split: five new categories, 113 products, no warehouse rows for any of them."""
    monkeypatch.setattr(parity, "category_changed_days_ago", lambda slug, kind: 3)
    monkeypatch.setattr(parity, "history_is_shallow", lambda: False)
    computed, deferred = local_scores("embeddings_retrieval")
    assert computed or deferred, "pick a category with a resolvable ladder"
    assert run(monkeypatch, {}, "embeddings_retrieval") == 0
    out = capsys.readouterr().out
    assert "0 diverge" in out
    assert "behind the taxonomy" in out
    assert "embeddings_retrieval: created in the repo 3d ago" in out
    assert "await a recompute" in out


def test_a_lag_past_the_window_fails(monkeypatch, capsys):
    """The window buys a maintainer time to run the recompute. It does not let the published
    map serve a taxonomy the repo no longer has for a month."""
    monkeypatch.setattr(parity, "category_changed_days_ago", lambda slug, kind: 30)
    monkeypatch.setattr(parity, "history_is_shallow", lambda: False)
    assert run(monkeypatch, {}, "embeddings_retrieval") == 1
    out = capsys.readouterr().out
    assert "unpublished for more than 14 days" in out
    assert "embeddings_retrieval (created 30d ago)" in out


def test_rows_under_a_category_the_repo_deleted_are_lag(monkeypatch, capsys):
    """The other half of the split: 36 rows still filed under `agent_tools_protocols`, a
    category with no file in `sources/categories/` any more."""
    monkeypatch.setattr(parity, "category_changed_days_ago", lambda slug, kind: 2)
    monkeypatch.setattr(parity, "history_is_shallow", lambda: False)
    gone = "agent_tools_protocols"
    assert not (parity.ROOT / "sources" / "categories" / f"{gone}.yaml").exists()
    published = {
        ("garak", gone): row("garak", gone, 5, "open_source", rule=0),
        ("mineru", gone): row("mineru", gone, 5, "open_source", rule=0),
    }
    assert run(monkeypatch, published, gone) == 0
    out = capsys.readouterr().out
    assert f"{gone}: deleted in the repo 2d ago" in out
    assert "2 product(s) not reflected in the warehouse" in out


def test_an_undatable_lag_on_a_shallow_clone_does_not_fail_the_gate(monkeypatch, capsys):
    """A shallow clone cannot date a category file. Failing on a property of the checkout
    tells nobody anything about the warehouse."""
    monkeypatch.setattr(parity, "category_changed_days_ago", lambda slug, kind: None)
    monkeypatch.setattr(parity, "history_is_shallow", lambda: True)
    assert run(monkeypatch, {}, "embeddings_retrieval") == 0
    assert "undatable, shallow clone" in capsys.readouterr().out


def test_an_undatable_lag_on_a_complete_history_fails(monkeypatch, capsys):
    """The hole the shallow-clone leniency left open: a warehouse category slug this repo has
    no record of ever having had is classified as a deleted-category lag, cannot be dated,
    and was therefore exempt FOREVER rather than for a window.

    On a complete history an undatable category is not lag. No commit explains it, so the
    warehouse is serving a category the repo never had, and that is drift.
    """
    monkeypatch.setattr(parity, "category_changed_days_ago", lambda slug, kind: None)
    monkeypatch.setattr(parity, "history_is_shallow", lambda: False)
    gone = "a-category-this-repo-never-had"
    published = {("widget", gone): row("widget", gone, 5, "open_source", rule=0)}
    assert run(monkeypatch, published, gone) == 1
    out = capsys.readouterr().out
    assert "explained by no commit" in out
    assert "read it as drift rather than lag" in out


def test_history_is_shallow_answers_from_git():
    """The probe itself, against the real checkout. A failing probe reads as shallow, which is
    the lenient direction - a gate that hard fails because it could not run git reports its own
    environment rather than the warehouse."""
    assert isinstance(parity.history_is_shallow(), bool)


def test_an_empty_warehouse_fails_on_a_whole_corpus_run(monkeypatch, capsys):
    """Without this, a table that returns nothing reads as every category lagging, and the
    gate passes on the one result that most obviously is not agreement.

    Scoped to an unfiltered run: under `--category`, no rows is exactly what a category the
    warehouse has not computed yet looks like, and the tests above depend on that.
    """
    assert run(monkeypatch, {}, None) == 1
    assert "returned no rows at all" in capsys.readouterr().out


def test_category_changed_days_ago_reads_git():
    """The dating function against the real history, so the monkeypatching above is not the
    only thing the lag window is ever tested through."""
    age = parity.category_changed_days_ago("base_pretrained", "A")
    assert age is not None and age > 0
    assert parity.category_changed_days_ago("no-such-category-ever", "A") is None


# Both tests below need a category that actually defers something, and the category they
# named is chosen by the corpus rather than by them. They ran against `safeguards` and
# `ui_api` until 2026-08-12, when the second resolution batch took both to zero deferrals -
# at which point one raised IndexError and the other passed while asserting "0 abstain on
# both sides", which is the silent-narrowing failure this repo has already been bitten by
# three times. They then ran against `edge_hardware` until 2026-09-12, when #219 landed
# `form_factor` and closed its only deferral, taking that category to zero the same way.
# Re-pointed rather than loosened, as the note here already said to do.
#
# `benchmark_eval_data` was the choice until 2026-09-28, when the #753 rulings closed
# multipl-e, its last deferral. `datacenter_accelerators` is the choice now, and the only
# category left that defers anything: four rows since 2026-12-21, each blocked on a fact the vendor
# has not published (a datasheet, or open availability) rather than on a ruling, so none closes by a
# rubric edit. Four deferrals also means `sorted(deferred)[0]` still picks a victim
# deterministically without the list being a single item. Re-point them rather than loosening
# them if that stops being true.
def test_scoring_a_deferred_product_fails(monkeypatch, capsys):
    """The safeguards bug: a ladder ending in `otherwise` scoring what the repo declined."""
    computed, deferred = local_scores("datacenter_accelerators")
    assert deferred, "pick a category that still defers something"
    published = {
        key: row(key[0], key[1], value[0], value[1], rule=0) for key, value in computed.items()
    }
    published.update({key: row(key[0], key[1], deferred=True) for key in deferred})
    victim = sorted(deferred)[0]
    published[victim] = row(victim[0], victim[1], 3, "open_weights", deferred=False, rule=6)
    assert run(monkeypatch, published, "datacenter_accelerators") == 1
    assert "repo defers it, the warehouse does not know" in capsys.readouterr().out


def test_a_shared_abstention_is_not_a_divergence(monkeypatch, capsys):
    """Both sides declining is a curation work list, not a parity failure."""
    _, deferred = local_scores("datacenter_accelerators")
    assert deferred, "pick a category that still defers something"
    published = {key: row(key[0], key[1], deferred=True) for key in deferred}
    assert run(monkeypatch, published, "datacenter_accelerators") == 1  # the scored products are missing
    out = capsys.readouterr().out
    assert f"{len(deferred)} abstain on both sides" in out


def test_as_pair_normalizes_the_score_type():
    assert as_pair(row("x", "y", 4, "open_core")) == (4, "open_core")
    assert as_pair(row("x", "y")) is None
