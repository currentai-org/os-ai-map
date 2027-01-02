# Changelog

All notable changes to this repository are recorded here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
What a MAJOR, MINOR, or PATCH bump means for a data-and-schema repo is spelled out in
`skills/publish-release/SKILL.md`; the `publish-release` skill cuts each release.

Record a change under `## [Unreleased]`, in the same PR that makes it, only when it is
**notable and user-facing** — a new or removed product, category, or data source; a schema or
scoring change; a new skill or workflow. Routine maintenance stays out: bot regenerations,
dependency bumps, internal refactors, and day-to-day evidence refreshes that do not move a
published score. Put each entry under the matching heading (Added, Changed, Deprecated,
Removed, Fixed, Security), one line, newest first, in plain past tense, with the PR linked.

## [Unreleased]

### Added

- A daily load of the map's snapshot into database tables of its own, for the public API, which isn't open
  yet ([#1461](https://github.com/currentai-org/os-ai-map/pull/1461)).
- Eight tables in the export to the warehouse, for facts it left out: official pages, the main product of
  each shared artifact, end-of-life dates, old organization slugs, category order, and each category's
  stage, gaps and preferred signals
  ([#1423](https://github.com/currentai-org/os-ai-map/pull/1423)).
- An official page as the artifact of 197 products that had none, and one main product for each of the 44
  artifacts that several products share ([#1407](https://github.com/currentai-org/os-ai-map/pull/1407),
  [#1410](https://github.com/currentai-org/os-ai-map/pull/1410)).
- The site's database no longer waits for a merge to be published
  ([#1396](https://github.com/currentai-org/os-ai-map/pull/1396)).
- A format for one file per product, organization, category and score override, with a shared list
  of artifact types in `data/artifact_types.yaml`
  ([#1393](https://github.com/currentai-org/os-ai-map/pull/1393)).

### Changed

- OpenDataLoader PDF's openness from 4 to 5, now that its paid accessibility features belong to a separate project.
- Openness of three products, after a fresh reading of their licenses and releases: Dify from 2 to 4, now that its
  license is plain Apache-2.0, OpenLIT from 5 to 4, now that some features need its paid edition, and LiveBench
  from 5 to 1, now that version 2.0 keeps its scored tasks private. VerifyWise keeps its 2 under a new license.
- NCHLT named-entity corpora moves from 1 to 2 on adoption, now that its six single-language datasets count too
  ([#1463](https://github.com/currentai-org/os-ai-map/pull/1463)).
- Four products move up on adoption after a fresh count: MCP Bundles and RewardBench from 3 to 4, Chandra from 2 to 3,
  and FlashQLA from 1 to 2. Chandra now counts downloads of its model weights instead of its PyPI package
  ([#1448](https://github.com/currentai-org/os-ai-map/pull/1448)).
- Seven adoption scores now count downloads they had left out. Llama and SmolTalk move from 3 to 4 and AIFS from
  1 to 2 with their other models or datasets, and LlamaFirewall from 2 to 1 with its own package instead of stars.
  PyRIT, WhyLabs and Terminal-Bench keep their level. With SmolTalk at 4, Training & synthetic datasets moves from
  stage 4 to 5
  ([#1441](https://github.com/currentai-org/os-ai-map/pull/1441)).
- Five dataset families now count downloads of all their main datasets instead of one. On adoption, Dolma 3 and
  Nemotron-CC move from 3 to 4, Dolci and The Stack v2 from 2 to 3, and Compar:IA Datasets from 1 to 2
  ([#1440](https://github.com/currentai-org/os-ai-map/pull/1440)).
- Twelve model families now count downloads of all their main models instead of one or a few. On adoption, Pythia
  moves from 1 to 4, Hermes from 1 to 3, Mistral Small, OLMoE Instruct and Qwen3Guard from 2 to 3, and RWKV, Falcon 3,
  Evo 2, Prithvi-EO, TerraMind, Granite Guardian and Bielik from 1 to 2 ([#1438](https://github.com/currentai-org/os-ai-map/pull/1438)).
- Adoption notes on 73 products no longer say that no download count exists, or that stars are the only
  signal, where GitHub or Docker Hub reports a running total. No score moved
  ([#1439](https://github.com/currentai-org/os-ai-map/pull/1439)).
- RagaAI Catalyst's capability score, re-read against the checklist of monitoring and evaluation features, from
  4 to 2 ([#1431](https://github.com/currentai-org/os-ai-map/pull/1431)).
- Ten products scored on GitHub stars now count downloads of their own package. DeepTeam, garak and Guardrails AI
  move from 2 to 3 on adoption and BigCodeBench from 2 to 1; the other six keep their level ([#1430](https://github.com/currentai-org/os-ai-map/pull/1430)).
- Capability scores of six tools in Telemetry & observability, re-read against a checklist of seven
  monitoring and seven evaluation features: LangSmith from 4 to 5, New Relic AI Monitoring, OpenLIT and
  Helicone from 4 to 3, Langtrace from 3 to 2, and AgentOps from 3 to 1
  ([#1426](https://github.com/currentai-org/os-ai-map/pull/1426)).
- Score corrections after a sample of re-checks: Croissant's openness from 5 to 2 and Jojajovai's from 2 to 5,
  OpenPAI's capability from 4 to 5, and the adoption of Chai and scGPT from 2 to 1, which now count
  package downloads instead of GitHub stars. The weekly re-dating skips a star-based score whose note denies
  a package that exists ([#1429](https://github.com/currentai-org/os-ai-map/pull/1429)).
- The scoring rubrics that categories share moved from `sources/rubrics/` to
  `methods/gap_map_v1/rubrics/`, with the same content
  ([#1406](https://github.com/currentai-org/os-ai-map/pull/1406)).
- A new product now needs at least one artifact, which can be its homepage. Two products are listed as
  exceptions ([#1407](https://github.com/currentai-org/os-ai-map/pull/1407),
  [#1410](https://github.com/currentai-org/os-ai-map/pull/1410)).
- Products, organizations and categories are now edited in `data/`, one file each. Their files in
  `sources/` are generated copies with the same content, and a pull request that edits one fails.
  A product may now be in no category, which leaves it off the public map
  ([#1404](https://github.com/currentai-org/os-ai-map/pull/1404)).

### Removed

- OpenAI Internal Evals and Anthropic Internal Coding Evals from Benchmark / eval datasets, because neither
  test set is published anywhere ([#1398](https://github.com/currentai-org/os-ai-map/pull/1398)).

## [0.7.0] - 2026-12-26

### Added

- Codewhale in Orchestration & agents, Burn in Core ML frameworks & libraries, smolvm in Deployment, and DeepSeekMath
  and Agent-Venus in Fine-tuned / chat models, promoted from candidate rows
  ([#1361](https://github.com/currentai-org/os-ai-map/pull/1361)).
- Candidate rows for Ling (Fine-tuned / chat models), Dardo and Kalino (both Orchestration & agents)
  ([#1364](https://github.com/currentai-org/os-ai-map/pull/1364)).
- Gemini 4 in Fine-tuned / chat models as its own record, scored 1/closed on openness and 5 on
  adoption and capability. Gemini Pro and Gemini Flash keep their records while their API products
  are live ([#1349](https://github.com/currentai-org/os-ai-map/pull/1349)).
- Agent memory & context stores was published as a category, with 25 researched products: open
  memory layers such as Mem0, Graphiti and Cognee, and four closed services. Claude-Mem and
  ClickHouse Loom joined it later. It stands at stage 3, with an adoption gap
  ([#1109](https://github.com/currentai-org/os-ai-map/pull/1109),
  [#1236](https://github.com/currentai-org/os-ai-map/pull/1236),
  [#1322](https://github.com/currentai-org/os-ai-map/pull/1322)).
- Agent identity & authorization was published as a category, with 28 researched products including
  Tenuo, Cordum, MCP Auth, the AuthZEN and ID-JAG standards and four closed services. It stands at
  stage 3, with an adoption gap ([#1110](https://github.com/currentai-org/os-ai-map/pull/1110)).
- Datacenter AI accelerators was published as a category. It stands at stage 0, because no
  datacenter accelerator publishes its design, so it has no fully open option
  ([#1322](https://github.com/currentai-org/os-ai-map/pull/1322)).
- Nine computer-use products: Open Interpreter in Orchestration & agents, and AutoGLM-Phone, EvoCUA,
  GUI-Owl, MAI-UI, OpenCUA, Phi-Ground, ShowUI and ShowUI-Pi in Multimodal models. Windows-MCP,
  agent-desktop and Cua Driver, which hand a computer's controls to another agent, joined Agent
  tools & connectors ([#1318](https://github.com/currentai-org/os-ai-map/pull/1318),
  [#1341](https://github.com/currentai-org/os-ai-map/pull/1341)).
- Fourteen products promoted from candidate rows: 3FS and QMD (storage), llama-swap, AirLLM and
  colibri (inference code), MiniCPM-OCR (document conversion), NOCA and OpenMausBot (orchestration &
  agents), Nanbeige (chat models), Needle and XLM-RoBERTa (pretrained models), Odysseus and apfel
  (UI & API) and Agent Substrate (deployment)
  ([#1156](https://github.com/currentai-org/os-ai-map/pull/1156),
  [#1236](https://github.com/currentai-org/os-ai-map/pull/1236),
  [#1293](https://github.com/currentai-org/os-ai-map/pull/1293),
  [#1336](https://github.com/currentai-org/os-ai-map/pull/1336),
  [#1343](https://github.com/currentai-org/os-ai-map/pull/1343)).
- Tinfoil in UI & API, scored 2/source_available on openness
  ([#1139](https://github.com/currentai-org/os-ai-map/pull/1139)).
- Wikidata in Training & synthetic datasets, scored 5/open on openness
  ([#1044](https://github.com/currentai-org/os-ai-map/pull/1044)).
- A persistent adoption disagreement queue, `sources/snapshots/adoption_disagreements.yaml`. The
  weekly reconciliation records each disagreement there, with when it was first and last seen, its
  consecutive weeks and its status, and marks it resolved rather than deleting it. It re-bands nothing
  ([#1265](https://github.com/currentai-org/os-ai-map/pull/1265)).
- Wan (hosted) and Tencent HY 3D in Image, video, 3D & music generation, split from `wan` and
  `hunyuan-3d`, which now cover only the downloadable Wan 2.1/2.2 and Hunyuan3D models and are re-scored
  on them (openness 1 -> 3 for both, wan capability 4 -> 2, held, after 5 -> 4
  in [#1253](https://github.com/currentai-org/os-ai-map/pull/1253)); the hosted releases are scored on
  the new products (R-2026-12-17-t) ([#1264](https://github.com/currentai-org/os-ai-map/pull/1264)).
- IndicCOPA, IndicQA, IndicSentiment and IndicXParaphrase in Language-specific evaluation sets, each
  linked to IndicXTREME by `lineage.part_of` (R-2026-11-18-e). The category's capability gap no longer
  fires, because IndicQA, open and at band 4, is now its best fully open product
  ([#1101](https://github.com/currentai-org/os-ai-map/pull/1101)).
- The Pedagogy Benchmark, Fab AI Foundation's teacher-exam questions on pedagogical knowledge with a
  human-reviewed Krio and Tanzanian Kiswahili subset, in Benchmark / eval datasets; and tail rows for the
  AfriLang AI Index and Lanfrica (Data hubs & catalogs) and Karya's ELR-1000 (Language-specific datasets)
  ([#1233](https://github.com/currentai-org/os-ai-map/pull/1233)).
- An ended state for a product whose service stopped and that no genuine successor replaced: its
  `end_of_life` keeps a documented termination date or bounds it (`after`, `on_or_before`), and an
  `ended` declaration records when and from what source the ending was confirmed. The product stays
  in the payload under a new `ended` key and in the dataset's `products` table, and is left out of
  category stage and gaps, the new `n_active` count and routine re-verification; a passed date alone
  still changes nothing. Patronus Evaluation Platform and Mosaic AI Model Training are recorded this
  way, and no category's stage or gaps move (R-2026-12-14-a)
  ([#1213](https://github.com/currentai-org/os-ai-map/pull/1213)). In the notebook its row is
  labeled retired, and the openness chips, category verdict and openness-by-type bars leave it out
  ([#1216](https://github.com/currentai-org/os-ai-map/pull/1216)).
- A GitHub repository record cited for `source` re-confirms from the record's own fields (public,
  enabled, not archived, not a fork, and every fact its `shows` states) instead of a `shows` match
  its daily-changing body never carries, when its `shows` paraphrases only record fields and another
  source with content also establishes `source`. It never confirms the repository is the whole
  product; every other record is read as before, and the platform producer reads the new `github`
  check as changed until a later revision ports it
  ([#1196](https://github.com/currentai-org/os-ai-map/pull/1196)).
- A machine lane for capability dates: the weekly re-verification re-dates a `feature_matrix` or
  `training_value` band when every cited source confirms and its peer is current, in dependency
  order, and never writes a score, band, relation or comparison; benchmark bands, comparisons and
  every axis the lane leaves stay with the agent lane, which `build.reverify --capability-worklist`
  lists, and score changes with a person (R-2026-12-13-a)
  ([#1192](https://github.com/currentai-org/os-ai-map/pull/1192)).
- Rows for six evaluation sets AfroBench runs and their publishers also release on their own: AfriMMLU,
  AfriXNLI and AfriMGSM (IrokoBench), InjongoIntent, Uhura-ARC-Easy and NaijaRC, each linked to AfroBench,
  which counts once with them toward the stage (R-2026-11-18-d)
  ([#1105](https://github.com/currentai-org/os-ai-map/pull/1105)).
- `build.fetch_source` fetches the GitHub URLs a cloud session's proxy blocks through the
  fetch-sources workflow, so the agent leg of re-verification can confirm github.com and
  api.github.com sources. It also stops retrying that proxy's 403, which no retry changes.
- A second proposals kind, `new-candidate`: a daily platform producer picks first-seen, licensed
  repositories and models from the discovery feed that the map does not hold, an LLM suggests a
  category (R-2026-11-21-c), and the bridge resolves each one again before it appends a registry
  row to a `tail-batch` pull request
  ([#1150](https://github.com/currentai-org/os-ai-map/pull/1150)).
- A twice-weekly check that every observation-history model holds its upstream's latest sweep, and a
  release-tool refusal of any model in the history dataset that does not keep rows by sweep date
  (R-2026-11-28-d, -g).
- The proposals bridge: a daily workflow that reads platform proposals, re-derives each change with
  the repository's own tooling, and keeps one labeled pull request per kind, starting with openness
  re-dates (R-2026-11-21-f).
- Kalahi, LINDSEA, SEA-IFEval and SEA-MTBench in Language-specific evaluation sets, the first suite
  members with rows of their own, each linked to SEA-HELM by `lineage.part_of` (R-2026-11-18-a)
  ([#1094](https://github.com/currentai-org/os-ai-map/pull/1094)).
- `capability.depth.per_language` in the payload and a `capability_languages` table in the site's
  Neon load: every target language's band behind an evaluation set's depth band, with unmeasured
  languages listed as null, and a payload gate that the bands reproduce the published band
  ([#1090](https://github.com/currentai-org/os-ai-map/pull/1090)).
- IN22 and IndicIFEval in Language-specific evaluation sets, and the Multilingual Indic RAG Suite and
  Mangosteen in Language-specific datasets, found through AI Singapore's ATLAS catalog (R-2026-11-17-a)
  ([#1089](https://github.com/currentai-org/os-ai-map/pull/1089)).
- `openness.components_parts` in the payload and a `components_parts` JSONB column in the site's
  `openness` table: the recorded components as a list a reader never has to split, so a `;` inside
  a detail no longer cuts an attribute in two
  ([#1043](https://github.com/currentai-org/os-ai-map/pull/1043)).

### Changed

- pi0's record now says its weights carry Google's Gemma terms, because they are built on PaliGemma. Its
  code stays Apache-2.0, and its openness stays 3/open_weights
  ([#1360](https://github.com/currentai-org/os-ai-map/pull/1360)).
- Danish Dynaword's capability moved from 2 to 3
  ([#1351](https://github.com/currentai-org/os-ai-map/pull/1351)).
- Muse Glimmer's capability moved from 3 to 4 on version 1.5, and Claude Sonnet's from 4 to 5 on
  Sonnet 5.6 ([#1348](https://github.com/currentai-org/os-ai-map/pull/1348)).
- The MCP SDKs were re-read together against the top capability band. The C#, PHP, Python, Swift
  and TypeScript SDKs, mcp-go and FastMCP moved from 4 to 5, and the Java SDK received its first capability
  score, 4 ([#1345](https://github.com/currentai-org/os-ai-map/pull/1345)).
- Llama Guard and MiniCPM-V moved to their current releases, and Llama Guard's adoption rose from 2
  to 3 because all six of its checkpoints are now counted
  ([#1338](https://github.com/currentai-org/os-ai-map/pull/1338)).
- Holo's openness moved from 3/open_weights to 2/restricted because Holo4, its new governing
  release, ships its 27B model under a non-commercial license
  ([#1330](https://github.com/currentai-org/os-ai-map/pull/1330)).
- Inference code has a written capability ladder based on serving reach: which models, load, model
  size and hardware a product can serve. On it, Fireworks, Together and Sonar moved from 4 to 5;
  ds4, LightLLM, MLX-LM, MLX-VLM and Text Generation Inference from 3 to 4; Cerebras, Groq,
  LocalAI and TensorRT-LLM from 5 to 4; Core ML, Hugging Face Inference Providers, Qualcomm AI
  Engine Direct, Triton and ZML from 4 to 3; and Docker Model Runner and RamaLama from 3 to 2
  ([#1306](https://github.com/currentai-org/os-ai-map/pull/1306)).
- AReaL's adoption moved from 1 to 2 on GitHub stars, and Mathpix (4) and PhysioNet (3) received
  their first adoption levels from the user totals they publish
  ([#1300](https://github.com/currentai-org/os-ai-map/pull/1300),
  [#1302](https://github.com/currentai-org/os-ai-map/pull/1302)).
- SurfSense's openness moved from 2 to 5/open_source after it relicensed its remaining restricted
  code under Apache-2.0, and Thunderbolt's from 5 to 2/source_available because its admin component
  carries no license ([#1298](https://github.com/currentai-org/os-ai-map/pull/1298)).
- WURA's capability moved from 3 to 2 because its text is under ten billion tokens, and NCHLT, which
  is placed level with it, moved with it
  ([#1288](https://github.com/currentai-org/os-ai-map/pull/1288)).
- Adoption levels re-read against current figures: Harvard Dataverse from 4 to 5, Exa from 3 to 4,
  Chandra from 1 to 2, Marker from 3 to 2 and LitGPT from 2 to 1; Serper received its first level, 4
  ([#1272](https://github.com/currentai-org/os-ai-map/pull/1272),
  [#1273](https://github.com/currentai-org/os-ai-map/pull/1273),
  [#1276](https://github.com/currentai-org/os-ai-map/pull/1276),
  [#1283](https://github.com/currentai-org/os-ai-map/pull/1283),
  [#1284](https://github.com/currentai-org/os-ai-map/pull/1284)).
- Mistral OCR, Reducto and Amazon Textract moved from 4 to 5 on capability, because each now
  extracts the fields a user asks for ([#1276](https://github.com/currentai-org/os-ai-map/pull/1276)).
- Voyage's embedding models were split: the hosted line stays as `voyage-embeddings` and moved from
  3 to 1/closed on openness, and the downloadable model is the new `voyage-nano`, at 3/open_weights
  ([#1263](https://github.com/currentai-org/os-ai-map/pull/1263)).
- FLUX's openness moved from 2 to 3/open_weights, read on FLUX 3 Image Klein
  ([#1255](https://github.com/currentai-org/os-ai-map/pull/1255)).
- TRELLIS's openness moved from 5 to 2/restricted, because exporting a textured mesh needs a
  non-commercial renderer. This moved Image, video, 3D & music generation from stage 4 to stage 3,
  and its gaps from resiliency to adoption and openness. The Tulu 3 SFT mixture moved from 5 to
  4/open because part of it is non-commercial
  ([#1250](https://github.com/currentai-org/os-ai-map/pull/1250)).
- Image, video and speech capability was re-read on current leaderboards and shared benchmarks.
  ElevenLabs moved from 4 to 5. MiniMax Hailuo moved from 5 to 3, Qwen-Image from 4 to 3, and CosyVoice, F5-TTS, IndexTTS,
  Kokoro, LTX, Pocket TTS, Stable Audio, Veo, VoxCPM, Z-Image and Zonos from 3 to 2
  ([#1215](https://github.com/currentai-org/os-ai-map/pull/1215),
  [#1229](https://github.com/currentai-org/os-ai-map/pull/1229),
  [#1241](https://github.com/currentai-org/os-ai-map/pull/1241),
  [#1254](https://github.com/currentai-org/os-ai-map/pull/1254),
  [#1257](https://github.com/currentai-org/os-ai-map/pull/1257)).
- NVIDIA Run:ai's openness moved from 1/closed to 5/open_source on its public repository, and it
  received its first adoption level, 1
  ([#1181](https://github.com/currentai-org/os-ai-map/pull/1181)).
- Nine scientific AI models moved one step on capability: AlphaGenome (2 to 3) and Clay (3 to 4) up,
  and Geneformer, Pangu-Weather, Prithvi-EO, Prithvi WxC, scGPT, Surya and TerraMind down
  ([#1077](https://github.com/currentai-org/os-ai-map/pull/1077),
  [#1080](https://github.com/currentai-org/os-ai-map/pull/1080)).
- Hindsight followed its maker's rename from Vectorize to Hindsight AI: the product declares
  hindsightai/hindsight, where its repository moved, and the org `vectorize` became `hindsight-ai`
  (Hindsight AI, hindsight.ai), with `vectorize` kept as an alias and the vectorize-io and vectorize.io
  handles kept beside the new ones ([#1315](https://github.com/currentai-org/os-ai-map/pull/1315)).
- A capability axis outside the depth ladder can now be recorded as unresolved: a null score with
  `status: unresolved`, a reason code and a capability hold, shown as "unresolved" with its reason
  rather than n/a, with an adoption-only overall score, no tier, never mature, and out of its
  category's stage. LivePortrait, LatentSync, MMAudio, HunyuanVideo-Foley, PixArt, Open-Sora, Stable
  Video Diffusion, CogVideo, ACE-Step and DiffRhythm (capability 1 -> unresolved), Voyage 4 Nano and
  Tencent HY 3D publish that way, their last recorded bands and evidence kept in their holds; no
  category's stage, gaps or tiers move (R-2026-12-17-w)
  ([#1266](https://github.com/currentai-org/os-ai-map/pull/1266)).
- DarijaMMLU's openness moved from 5/open to 2/restricted: 14,575 of its 22,027 questions are Darija
  translations of ArabicMMLU, whose CC BY-NC license covers translations, so the card's MIT grant reaches
  only the questions translated from MMLU. TripoSG stays 3/open_weights with its Tencent Hunyuan
  FlashVDM Community License as its own license part. The bundled-part rule now says a part downloaded
  by default does not govern where equivalent, permissibly licensed functionality is available and the
  product's own documented path accepts it, so the non-commercial RMBG-1.4 background remover TripoSG's
  script loads is recorded under context. The FlashVDM and RMBG-1.4 licenses join the model ladder's
  `use_bounded` and `commercial_forbidden` tiers
  ([#1261](https://github.com/currentai-org/os-ai-map/pull/1261)).
- The maintainer's second round of 2026-12-17 decisions, recorded as rulings R-2026-12-17-t to -v:
  identity.md now says a hosted service of an equivalent downloadable model is a distribution
  channel, not a second product, and a newer hosted-only release does not automatically govern a
  separately assessed downloadable product; media_generation's capability rung 1 takes the approved
  wording; a removed verification date stays in its hold as historical evidence; and a maintainer
  runbook documents the branch protection `main` and the bot branches need
  ([#1262](https://github.com/currentai-org/os-ai-map/pull/1262)).
- In Image, video, 3D & music generation, the thirteen models on capability rung 1 for having no board
  entry were reassessed on other comparable evidence. SANA, YuE and TripoSG move from 1 to 2. The other ten
  keep 1 as their last recorded value, with the axis held until evidence settles it
  ([#1260](https://github.com/currentai-org/os-ai-map/pull/1260)).
- Capability `basis` now names the instrument that sets each band for the anchors and mixed
  cases measured on systems. `vllm` is `feature_matrix`: it anchors `inference_code` on breadth,
  and AMD's MLPerf results corroborate it without setting it. `sglang` is `benchmark`, placed at
  vLLM by a same-hardware head-to-head. `openhands` keeps `benchmark` on SWE-bench Verified, the
  measure its category places coding agents on, and `tensorrt-llm`, `megatron-lm` and
  `wildguard` keep their basis with a `basis_detail` that says what sets the band. Mistral
  Studio's capability axis is held because its peer comparison can no longer be re-read. No
  score moved ([#1251](https://github.com/currentai-org/os-ai-map/pull/1251)).
- The maintainer's 2026-12-17 methodology decisions, recorded as six rulings in the log and stated
  in their references: how capability evidence is weighed and
  when a system-level or vendor-reported measurement is a benchmark (`capability.md`); a date whose
  evidence lapses moves into its hold (`evidence-and-freshness.md`); attributable counts, and
  artifact inventory, coverage and calculation kept apart (`adoption.md`); every substantive
  component's license is assessed, and optional variants do not set the tier (`openness.md`); the
  product boundary is set before any axis is read (`identity.md`); media_generation's capability
  rung 1 now describes capability rather than an absent board entry, and its thirteen rung-1 models
  await reassessment; and the AD-5 table separates automated enforcement from manual checks
  ([#1246](https://github.com/currentai-org/os-ai-map/pull/1246)).
- Adoption re-read on every channel each record sums: `x402` moved from 3 to 4 (PyPI plus npm)
  and `whisper` from 4 to 5 (PyPI plus all twelve of its Hub checkpoints, now declared), both dated
  from the reading. `zephyr` declares zephyr-7b-alpha and zephyr-7b-gemma beside its two models and
  no longer cites its training datasets; the four models stay at level 2, held for a scheduled run
  over all four, its supervised fine-tuning checkpoints left out as training stages; its openness
  records the Gemma-licensed variant as an optional component, with the score unchanged. `uma` no longer declares `fairchem-core`, which also serves FAIR Chemistry's other
  models, so it reads the gated facebook/UMA repository, an observed lower bound, and moved from 2
  to 1, held for a reliable instrument
  ([#1244](https://github.com/currentai-org/os-ai-map/pull/1244)).
- Seven capability records now name the instrument that set their band rather than the strongest
  evidence they cite: `milvus`, `qdrant` and `pinecone` are `feature_matrix`, placed on the storage
  rungs, and `datatrove`, `dclm`, `nemo-curator` and `dolma-toolkit` are `training_value`, judged
  through the models trained on the corpora they built. No score moved
  ([#1248](https://github.com/currentai-org/os-ai-map/pull/1248)).
- Capability `basis` now names the instrument that set the band, not the strongest evidence
  cited, and `benchmark` means an empirical result measured on a workload, whoever reported it:
  a vendor's own published benchmark qualifies, a spec-sheet figure does not, and independence is
  assessed separately. Six records were relabeled to match; no score moved. The methodology
  now points to the capability reference for what each basis means
  ([#1245](https://github.com/currentai-org/os-ai-map/pull/1245)).
- The weekly adoption reconciliation no longer dates a band match below the top band whose route
  sums only some of the download channels the record sums, or a channel the snapshot never
  observed, and names every match it did not date, with the reason, in the run summary and the
  re-dating PR (R-2026-10-16-a). An axis whose record sums a channel of another kind than its
  route's takes the read-based path at any band, so a curator who re-reads every channel dates it,
  and seven holds that waited for a scheduled run on such an axis now say so. The 2026-12-11
  adoption dates of `whisper` and `x402`, earned on one of the channels each record sums, were
  dropped and the axes held for a re-band
  ([#1221](https://github.com/currentai-org/os-ai-map/pull/1221)).
- Eleven software records moved on the maintainer's `source` rulings (R-2026-12-13-d to -h), each
  re-read against its own sources. To 1/closed: `webcontainers`, `patronus-evaluation-platform`,
  `context7`, `logfire`, `claude-agent-sdk` (a wrapper around the closed Claude Code agent),
  `amazon-q-developer` (its superseded open CLI no longer counts) and `predibase` (no platform
  source is published, and separately released projects do not count). To 2/source_available:
  `pipedream`, `lm-studio`, `huggingface-hub-platform` and `github-copilot-ide` (the MIT VS Code
  extension implements inline suggestions, next edit suggestions and chat). `github-copilot` stays
  1/closed, because its open Local agent harness is deprecated and the default harness runs on the
  closed Copilot CLI engine, and `lumo` stays 2/source_available on its desktop app's local tools.
  R-2026-10-08-w, R-2026-10-08-zc and R-2026-10-09-n are replaced, and no category's stage or gaps
  moved ([#1207](https://github.com/currentai-org/os-ai-map/pull/1207)).
- OpenConnector moved from 5/open_source to 2/source_available: its current release, v1.11.0, ships
  under the OpenConnector License, a modified Apache-2.0 that requires a commercial license from OOMOL
  to offer it as a hosted connector service, and the software ladder now places that license in
  `competition_restricted`; releases through v1.9.4 stay Apache-2.0 (R-2026-12-13-b)
  ([#1204](https://github.com/currentai-org/os-ai-map/pull/1204)).
- The software ladder's `partial` and `closed` source values now turn on whether published source
  implements the product (R-2026-12-13-c). Client SDKs, API wrappers and deployment tooling alone
  leave a product `closed`, and a closed product installed in a customer's own cloud stays `closed`.
  No score changed. `reducto`'s record now describes its credentialed on-premises deployment, and a
  corpus regression check lists, for the maintainer's decision, the records that would move, the two
  that conflict with earlier rulings and three open questions
  ([#1205](https://github.com/currentai-org/os-ai-map/pull/1205)).
- AfroBench's capability moved from 1 to unresolved (between 1 and 3): its coverage record now
  includes the MAFAND-MT, AfriQA and further Belebele splits its task configurations run, and
  MAFAND-MT's professional translation is recorded for its diacritics task, leaving five of 64
  languages unmeasured ([#1102](https://github.com/currentai-org/os-ai-map/pull/1102)).
- A model host is a product in `inference_code` when it is an independently identifiable inference
  service with its own public endpoint, documentation and terms; serving several models is now
  supporting evidence rather than a requirement, and "public" is defined (R-2026-11-18-c, replacing
  R-2026-11-17-c). No product moves.
- An evaluation set covers a language when it publishes an official split and a supported evaluation
  configuration for it, whether or not its default run includes it (R-2026-11-18-b).
- ColBERT and the MS MARCO cross-encoders moved from 5/open_source to 4/open_weights, because
  their only training corpus, MS MARCO, is released for non-commercial research use only
  (R-2026-11-13-b) ([#1051](https://github.com/currentai-org/os-ai-map/pull/1051)).
- The pretrained openness ladder now requires a corpus's own terms to permit open reuse for full
  data openness, with a new `released-restricted` value for a released corpus that is
  non-commercial as a whole (R-2026-11-13-b). Lucie-7B moves from 5/open_source to
  4/open_weights ([#1049](https://github.com/currentai-org/os-ai-map/pull/1049)).

### Fixed

- 35 holds now say when their axis was last confirmed, at what score and from which sources. Those
  dates had been removed without a record of them ([#1365](https://github.com/currentai-org/os-ai-map/pull/1365)).
- The new-candidate bridge counted a candidate as already on the map when its only match was a paper
  another product cites, so MERT-v2 was dropped for citing the YuE2 paper. A paper-only match now
  waits for a person, and MERT joined the speech_audio registry
  ([#1313](https://github.com/currentai-org/os-ai-map/pull/1313)).
- The re-verification summary counted claim checks as sources: a source cited for three claims
  counted three times, so #1197 read "32 source(s)" for 32 checks on 17 sources. It now says
  claim checks and gives the number of distinct sources beside them
  ([#1200](https://github.com/currentai-org/os-ai-map/pull/1200)).
- SEA-HELM's capability rose from 2 to 3: its coverage record now includes the Khmer, Lao, Burmese and
  other tests the suite has published since its v1.2 release, which back its FLORES items
  ([#1091](https://github.com/currentai-org/os-ai-map/pull/1091)).
- The seven v0.1.0 slugs retired by #114 without a redirect (`claude-sonnet-4`,
  `claude-sonnet-4-6`, `claude-haiku-4-5`, `gemini-2-5-pro`, `gemini-3-pro`,
  `gemini-3-1-pro-preview`, `grok-4-20-heavy`) are now aliases on `claude-sonnet`, `claude-haiku`,
  `gemini-pro` and `grok`, so every retired slug in the dataset's `product_history` resolves to a
  current product ([#1071](https://github.com/currentai-org/os-ai-map/pull/1071)).

### Security

- The fetch-sources workflow stopped printing its URLs in the step header, and a URL Python
  cannot parse, or a redirect to one, failed on its own instead of crashing the whole batch
  ([#1190](https://github.com/currentai-org/os-ai-map/pull/1190)).
- The fetch-sources workflow refused a URL with a user name or password before the host and
  logged counts rather than records; a session refused any runner digest that came without the
  body it was taken from, and `GITHUB_TOKEN` went to a GitHub host only when both URL parsers
  agreed on it ([#1188](https://github.com/currentai-org/os-ai-map/pull/1188)).

## [0.6.0] - 2026-11-12

### Added

- A preliminary `open_accelerator_designs` category, proposed for review, with an 11-row seed of
  open NPU, systolic-array and GPGPU designs and the generators that emit them (Vortex, Gemmini,
  NVDLA, Coral NPU, hls4ml, FINN and others). Nothing in it is scored yet
  ([#1035](https://github.com/currentai-org/os-ai-map/pull/1035)).
- Five products from the AIFoundry topic list: tinygrad (ml_frameworks), Shelley
  (orchestration_agents), and Docker Model Runner, RamaLama and LiteRT (inference_code)
  ([#1034](https://github.com/currentai-org/os-ai-map/pull/1034)).
- ERNIE 5.5 Flash Base (`ernie-flash`), Baidu's open-weights base model, in base_pretrained, kept
  apart from the closed ERNIE flagship
  ([#1028](https://github.com/currentai-org/os-ai-map/pull/1028)).
- Each tagged release is published as a Hugging Face dataset: products, organizations, categories,
  every citation behind a score, and per-release product and category history, as Parquet with a
  dataset card (`build/export_hf.py`, `.github/workflows/huggingface.yml`;
  [#1027](https://github.com/currentai-org/os-ai-map/pull/1027)).
- 110 products promoted from candidate rows to fully scored head products across 23 published
  categories ([#1018](https://github.com/currentai-org/os-ai-map/pull/1018)).
- KMMLU in language_specific_eval_sets
  ([#1008](https://github.com/currentai-org/os-ai-map/pull/1008)).
- `capability.own_components`: cited, schema-validated claims that a suite's second-slug components
  are its own items, scoped by language, task or split, with INCLUDE's Arabic and Turkish withdrawn
  and its mixed pools marked (R-2026-11-03-c, -i). The depth calibration reads them from the records
  and reproduces its earlier results exactly; no score changes
  ([#978](https://github.com/currentai-org/os-ai-map/pull/978)).
- Per-language coverage and lineage records for the 18 remaining evaluation sets, and the
  full-roster depth calibration in `docs/sweeps/2026-11-03-depth-calibration-full-roster.md`: 17 of
  22 sets resolve, 4 compute to band 5 (under the one-third review trigger), and the lineage
  sensitivity runs agree for every set. `build/depth_calibration.py` reproduces it from `sources/`,
  and `tests/test_depth_calibration.py` pins its figures. No score changes
  ([#975](https://github.com/currentai-org/os-ai-map/pull/975)).
- Cited lineage records in `sources/lineage.yaml` for the 39 coverage components of the four
  calibration sets (FLORES+, ThaiExam, SEA-HELM, AfroBench), from the lineage audit of
  R-2026-11-02-i, -j and -u. Batayan's translation task is recorded as derived from FLORES-200,
  which its paper states. No score changes; the sensitivity check is in
  `docs/sweeps/2026-11-02-lineage-audit.md`
  ([#972](https://github.com/currentai-org/os-ai-map/pull/972)).
- Evidence status for per-language coverage: `build/evidence_status.py` labels each entry
  provisional, estimated or unresolved, and a `precision` block on a coverage entry records a
  statistical estimate under an approved method. No method is approved yet, so no entry is
  estimated and no score changes (R-2026-11-02-e, -f, -t;
  [#971](https://github.com/currentai-org/os-ai-map/pull/971)).
- A component lineage registry (`sources/lineage.yaml`, schema `docs/schemas/lineage.schema.json`)
  and `build/lineage.py`, which derives whether two evaluation components are independent,
  dependent or unverified for a language; `build.validate` checks its structure and warns on
  coverage components with no entry. The registry starts empty and no score changes
  (R-2026-11-02-j, -u; [#970](https://github.com/currentai-org/os-ai-map/pull/970)).
- An optional per-language coverage record on a dataset's capability axis
  (`capability.language_coverage`), one entry per language, task, dataset component and split:
  count and unit, provenance, whether the split is the benchmark's official evaluation split, an
  optional qualifying portion for `mixed` items, optional human validation, `subset_of` so a
  subset is not counted twice, `source_language` for a code the source states differently, and a
  documented zero (`count: 0`, no provenance) for a language the source says has no items, cited
  through `capability.sources`. Pivot languages are declared in
  `capability.pivot_languages`. Codes must be ones the product's `languages` lists. The four
  calibration sets (FLORES+, ThaiExam, SEA-HELM, AfroBench) carry it; nothing scores on it, and
  the notebook payload leaves it out (R-2026-10-30-h, R-2026-11-01-a to -h,
  [#952](https://github.com/currentai-org/os-ai-map/pull/952),
  [#956](https://github.com/currentai-org/os-ai-map/pull/956),
  [#958](https://github.com/currentai-org/os-ai-map/pull/958)).
- `lineage.part_of`, a many-to-many link from a dataset to the suites it belongs to, and the
  stage rule it feeds: a suite and its members count once toward a category's stage, through the
  group's highest-scoring fully open row, and every row keeps its own scores (R-2026-10-30-e). No
  product sets it yet, so no stage moved
  ([#949](https://github.com/currentai-org/os-ai-map/pull/949)).
- Nemotron ASR (speech_audio) and GLM-OCR (document_conversion) as products of their own
  ([#944](https://github.com/currentai-org/os-ai-map/pull/944)).
- Syft Space, the data owner's node of OpenMined's federated retrieval, in federated_learning;
  SyftHub now describes the OpenMined/syfthub platform, and its capability moved from 2 to 3
  ([#940](https://github.com/currentai-org/os-ai-map/pull/940)).
- Sixteen products from the follow-ups to Mozilla's State of Open Source AI: five coding agents
  (orchestration_agents), OpenTinker, SkyRL and prime-rl (finetuning_code), A2UI and the Universal
  Commerce Protocol (agent_protocols), Muse Glimmer (finetuned_chat) and five safeguards
  ([#921](https://github.com/currentai-org/os-ai-map/pull/921),
  [#924](https://github.com/currentai-org/os-ai-map/pull/924),
  [#925](https://github.com/currentai-org/os-ai-map/pull/925),
  [#927](https://github.com/currentai-org/os-ai-map/pull/927),
  [#928](https://github.com/currentai-org/os-ai-map/pull/928)).
- A report that judges cited GitHub and Hugging Face license sources from the weekly
  `artifact_state` rows instead of a page fetch (`build.license_rows`), with the URL rewrites
  declared in `signal_routing.yaml` and each row bound to the artifact the citation names. On the 18
  Oct rows, 40 products' licenses confirm from rows alone, 26 of them unreadable by `reverify`
  today. On a route where a product declares several artifacts only the governing release is judged,
  and license documents stay on the direct path. It writes no dates yet
  ([#917](https://github.com/currentai-org/os-ai-map/pull/917)).
- Thirteen products from the stack Alpha runs on, across finetuned_chat, inference_code, safeguards,
  search_retrieval and deployment ([#909](https://github.com/currentai-org/os-ai-map/pull/909)).
- Pi (`pi-coding-agent`) in orchestration_agents
  ([#889](https://github.com/currentai-org/os-ai-map/pull/889)).
- GPT-6 in finetuned_chat, at adoption 5 on ChatGPT's reported weekly reach. GPT-4o and o-series
  stay as their own products while their APIs are live, and their adoption now abstains
  ([#875](https://github.com/currentai-org/os-ai-map/pull/875),
  [#888](https://github.com/currentai-org/os-ai-map/pull/888)).
- Three preliminary categories, seeded with candidate rows and not yet scored: agent_memory,
  structured_generation and agent_authorization
  ([#861](https://github.com/currentai-org/os-ai-map/pull/861),
  [#864](https://github.com/currentai-org/os-ai-map/pull/864),
  [#881](https://github.com/currentai-org/os-ai-map/pull/881)).
- The data_hubs category (Data hubs & catalogs), published with fifteen head products, ATLAS,
  Figshare and The Cancer Imaging Archive among them; openml moved to it from the
  benchmark_eval_data registry ([#826](https://github.com/currentai-org/os-ai-map/pull/826),
  [#854](https://github.com/currentai-org/os-ai-map/pull/854),
  [#862](https://github.com/currentai-org/os-ai-map/pull/862)).
- Increments for the weekly asset-counter history (`build.snapshot_counters --increments`). A
  lifetime counter that falls between readings, because a release asset was deleted or replaced,
  gives a zero increment flagged `reset`, and the next window is measured from the lower reading
  ([#860](https://github.com/currentai-org/os-ai-map/pull/860)).
- The OpenAI Agents SDK, the Claude Agent SDK and Letta in orchestration_agents
  ([#855](https://github.com/currentai-org/os-ai-map/pull/855)).
- The maintainer's rulings log (`docs/rulings/`), the `build.review_queue` report of every open
  question and what it waits on, and the `ruling-session` and `audit-repo-accuracy` skills
  ([#812](https://github.com/currentai-org/os-ai-map/pull/812)).

### Changed

- base_pretrained capability re-read on the Artificial Analysis Intelligence Index v5.0.1:
  mistral-large moved from 3 to 4, and every other band held, with holds restated where v5.0.1 has
  no comparable reading ([#1024](https://github.com/currentai-org/os-ai-map/pull/1024),
  [#1030](https://github.com/currentai-org/os-ai-map/pull/1030),
  [#1032](https://github.com/currentai-org/os-ai-map/pull/1032),
  [#1033](https://github.com/currentai-org/os-ai-map/pull/1033)).
- Language-adjusted size caps in language_specific_datasets moved nine capability scores, and the
  size rulings for the eight multilingual products set aside moved Kencorpus from 2 to 1
  (R-2026-11-11-h to -j, R-2026-11-12-a to -d;
  [#1005](https://github.com/currentai-org/os-ai-map/pull/1005),
  [#1015](https://github.com/currentai-org/os-ai-map/pull/1015)).
- IndoNLU moved from language_specific_eval_sets to benchmark_eval_data, which does not score
  capability ([#1007](https://github.com/currentai-org/os-ai-map/pull/1007)).
- guardrails-ai's openness moved from 4/open_core to 5/open_source: its optional server does not
  gate the framework ([#988](https://github.com/currentai-org/os-ai-map/pull/988)).
- Daytona and Composio re-scored from 4/open_core to 1/closed: the engine of each current service is
  private ([#987](https://github.com/currentai-org/os-ai-map/pull/987)).
- Language-specific evaluation sets are published as their own category, scored by the depth ladder:
  22 sets moved from Language-specific datasets with computed, provisional bands, five of them
  unresolved with a null band and an adoption-only overall score, and `overall_basis` now marks
  every overall score. Language-specific datasets moved from stage 4 to 3 with the sets' departure
  (R-2026-11-07-b, R-2026-11-08-a, -b; [#950](https://github.com/currentai-org/os-ai-map/pull/950),
  [#979](https://github.com/currentai-org/os-ai-map/pull/979)).
- Machine-translated evaluation items that a cited source says people reviewed, every item, now
  count toward evaluation depth; their provenance stays `machine_translated`, a review of unstated
  scope (`review_scope: unstated`) leaves depth unknown, and generated items still do not count
  (R-2026-11-03-b, replacing R-2026-11-01-h, and -h)
  ([#975](https://github.com/currentai-org/os-ai-map/pull/975)).
- AfroBench's NollySenti coverage entries for Hausa, Igbo and Yoruba record `human_translated`
  provenance, from the NollySenti paper's statement that professional translators produced them;
  they were `unknown`. No band moves ([#974](https://github.com/currentai-org/os-ai-map/pull/974)).
- The `add-data-source` skill follows ADR-003: an OSO-owned input is a dependency contract in
  `warehouse/dependencies.yaml` with its reader landing in the same PR, a repo-owned file is a
  governed asset with a `role`, and both routes run the scope gates. It no longer points at the
  retired `warehouse/models/catalog/` fetchers
  ([#973](https://github.com/currentai-org/os-ai-map/pull/973)).
- SEA-HELM's coverage record adds its Lao (FLORES, 1,012 sentences) and Filipino (Batayan, 600)
  translation splits from the dataset's own configuration; every SEA-HELM target language now has
  evidence, and no score moved ([#966](https://github.com/currentai-org/os-ai-map/pull/966)).
- FLORES+, SEA-HELM and AfroBench declare the language codes their current sources use: FLORES+ moves
  to its card's codes (`arb`, `ekk`, `gug`, `cmn`, `fil`, `ktu`) and adds 14 languages; SEA-HELM lists
  Malay as `zsm` and Filipino as `fil`, and records Burmese translation at 600 sentences, its data files'
  count; AfroBench adds `nde` and `ven`, drops `nqo`, and declares English, French, Arabic and
  Portuguese as pivots (R-2026-11-02-a). No score moved
  (`docs/sweeps/2026-11-02-language-code-reconciliation.md`;
  [#965](https://github.com/currentai-org/os-ai-map/pull/965)).
- The software ladder recognizes `MAX-License`, Modular's renamed Community License, in
  `competition_restricted`, and max records it from the 2026-10-21 text; max stays 2/source_available
  ([#964](https://github.com/currentai-org/os-ai-map/pull/964)).
- muse-spark re-scored on Muse Spark Open's weights: openness 1/closed to 3/open_weights with Muse Spark
  Open as the governing release and Muse-Model-License as use_bounded; adoption stays 4, now recorded as
  reported traction with no numeric reach ([#930](https://github.com/currentai-org/os-ai-map/pull/930)).
- zephyr's openness record names its governing release, zephyr-7b-beta, and records the separately
  released zephyr-orpo-141b checkpoint (Apache-2.0) as context it does not cover; the license and
  the score are unchanged ([#917](https://github.com/currentai-org/os-ai-map/pull/917)).
- Adoption re-banded for five products on the 28 Sep and 12 Oct reconciliations and the family
  declarations behind them: colpali 4 to 3, openclip 5 to 4 and siglip 5 to 4, each now declaring
  its whole checkpoint family, modernvbert 3 to 1 and tensorlake-sandbox 1 to 2; ag-ui keeps 5 on
  its PyPI and npm packages
  ([#904](https://github.com/currentai-org/os-ai-map/pull/904)).
- qwen now covers Qwen's base checkpoints, governing on Qwen3.5 Base, and qwen-instruct the
  post-trained line: qwen moved from adoption 5 and capability 5 to 4 and 4, and qwen-instruct from
  adoption 4 and capability 3 to 5 and 4
  ([#890](https://github.com/currentai-org/os-ai-map/pull/890),
  [#892](https://github.com/currentai-org/os-ai-map/pull/892),
  [#901](https://github.com/currentai-org/os-ai-map/pull/901)).
- Every new institution records its country, or the reason none is recorded, and the countries of
  nineteen institutions created since the first batch were filled in
  ([#899](https://github.com/currentai-org/os-ai-map/pull/899),
  [#900](https://github.com/currentai-org/os-ai-map/pull/900)).
- llama-cpp's adoption is recorded as reported traction rather than a usage volume no count
  supported, held at 4 pending a measurement
  ([#876](https://github.com/currentai-org/os-ai-map/pull/876)).
- The 8 Oct adoption rulings applied: among them, 34 products whose GitHub repository is not their
  primary channel band on reported traction rather than stars
  ([#870](https://github.com/currentai-org/os-ai-map/pull/870)).
- Storage capability re-banded on first-party documentation of distributed and hosted-model
  features: vearch and openlake 3 to 4, pinecone 4 to 5, deep-lake 4 to 3
  ([#869](https://github.com/currentai-org/os-ai-map/pull/869)).
- Openness re-read for seventeen held axes under the 8 Oct rulings: flashinfer, sglang and
  tensorrt-llm moved from 5/open_source to 4/open_core on NVIDIA's proprietary build dependencies;
  paradedb, quilt and opik to 4/open_core; openpcc to 2/source_available; vibethinker to
  2/restricted; amazon-q-developer from 1/closed to 2/source_available
  ([#866](https://github.com/currentai-org/os-ai-map/pull/866)).
- Chat-model capability read on each tier's current flagship: grok, gemini-flash, gemini-pro and
  doubao-seed moved from 5 to 4, leaving the Leading tier, and rwkv from 4 to 2
  ([#865](https://github.com/currentai-org/os-ai-map/pull/865)).
- Weaviate's openness re-scored from 5/open_source to 4/open_core after its LICENSE split the
  repository, putting an Enterprise Edition in the `wl` directory under a separate commercial
  license enabled by a license key ([#841](https://github.com/currentai-org/os-ai-map/pull/841)).
- Adoption re-banded for 51 products whose band disagreed with the same measured band on both
  the 28 Sep and 5 Oct reconciliations (41 down, 10 up, most of the down-bands on PyPI after its
  24 Aug counting change), moving finetuning_code and storage from stage 4 to 3
  ([#834](https://github.com/currentai-org/os-ai-map/pull/834)).

### Removed

- `azure-ai-model-inference`, retired as an alias of `azure-ai-foundry-models`
  ([#866](https://github.com/currentai-org/os-ai-map/pull/866)).

### Fixed

- The asset-counter history's QwenLM/Qwen3.8 reading moved from qwen to qwen-instruct, where #890
  re-scoped the repository, and `build.snapshot_counters --check` now fails a counter row left
  under a product that no longer declares its artifact while another product does
  ([#893](https://github.com/currentai-org/os-ai-map/pull/893)).
## [0.5.0] - 2026-10-03

### Added

- Identity attributes `country` (organizations, ISO 3166-1 alpha-2), `steward` and `languages`
  (products; ISO 639-3, datasets only), checked against frozen code-list snapshots and carried
  into the payload and the registry `products` table, with `build/apply_attributes.py` to apply
  curation ledgers; the existing free-text countries are normalized to codes
  ([#684](https://github.com/currentai-org/os-ai-map/issues/684)).
- agent-manager joins orchestration_agents as a scored product: a terminal UI that runs the user's own
  coding-agent CLIs side by side ([#810](https://github.com/currentai-org/os-ai-map/pull/810)).
- A report-only adoption release gate. `build/check_reconciliation.py` reads the weekly reconciliation
  and lists what a release would be blocked on, without blocking anything yet
  ([#809](https://github.com/currentai-org/os-ai-map/pull/809)).
- TactiQ OS as an unscored registry row ([#771](https://github.com/currentai-org/os-ai-map/pull/771)).
- A weekly history of GitHub release-asset downloads and Docker Hub pulls in
  `sources/snapshots/asset_counters.csv`, kept by a daily workflow until the platform keeps counter
  history itself ([#766](https://github.com/currentai-org/os-ai-map/pull/766)).
- Homebrew installs as their own adoption instrument, `install_volume`, banded one order of magnitude
  below downloads, with a `homebrew` artifact kind. No product declares one yet
  ([#762](https://github.com/currentai-org/os-ai-map/pull/762)).
- Four held products promoted to head products: reachy-mini, perception-lm, p2pfl and nebula-dfl
  ([#756](https://github.com/currentai-org/os-ai-map/pull/756)).
- Second promotion tranche for eight of the new categories, 72 head products: classic_ml_cv 34,
  speech_audio 18, media_generation 6, robotics_embodied 5, multimodal_models 5,
  datacenter_accelerators 2, assurance_evidence 1 and model_hubs 1; openml moves to the
  benchmark_eval_data registry ([#749](https://github.com/currentai-org/os-ai-map/pull/749)).
- First promotion tranche for nine new categories, 174 head products: assurance_evidence,
  robotics_embodied, classic_ml_cv, speech_audio, multimodal_models, federated_learning,
  model_hubs and media_generation are published; datacenter_accelerators stays preliminary
  ([#738](https://github.com/currentai-org/os-ai-map/pull/738)).
- Ten preliminary categories seeded from live, audited sweeps with 459 registry rows: speech_audio,
  media_generation, multimodal_models, robotics_embodied, world_models (in a new Embodied & world
  models group), federated_learning, assurance_evidence, classic_ml_cv, model_hubs and
  datacenter_accelerators; responsible_ai_measurement was parked
  ([#720](https://github.com/currentai-org/os-ai-map/pull/720)).

### Changed

- qwen now governs on Qwen 3.8. The Qwen Community License and the Qwen3.8-Max License sit in the
  `use_bounded` tier of the pretrained and model ladders, and openness stays 3 / open_weights
  ([#820](https://github.com/currentai-org/os-ai-map/pull/820)).
- agent2agent-protocol and model-context-protocol declare their specification repositories and the
  reference SDK packages their adoption is read from. agent2agent-protocol's adoption moves 4 -> 5
  ([#819](https://github.com/currentai-org/os-ai-map/pull/819)).
- Declarations follow repository moves for llava, e2b-sandbox, sandbox-runtime, librechat, maple-ai
  and humming, which also moves to the vLLM org. text-generation-inference declares its repository,
  sandbox-runtime its npm package, and all-minilm drops the sentence-transformers library repository.
  No score moved ([#818](https://github.com/currentai-org/os-ai-map/pull/818)).
- Selenium records the Software Freedom Conservancy as its steward, and eleven openness notes stop
  arguing from governance ([#817](https://github.com/currentai-org/os-ai-map/pull/817)).
- Twenty-seven organization types are corrected, opencv to a foundation and puppeteer to a company
  among them, which moves 14 scored products between the corporate, independent and unattributed
  groups ([#816](https://github.com/currentai-org/os-ai-map/pull/816)).
- Payload contract 2: `organizations[].country` is an ISO 3166-1 alpha-2 code where it was free
  text, and `organizations` also lists the orgs named as a product's `steward`. Neon schema
  version 6 adds `products.steward` (a foreign key to `organizations`) and `products.languages`
  ([#811](https://github.com/currentai-org/os-ai-map/pull/811)).
- mosaic-ai-model-training declares end of life on 2026-09-11, the date Databricks' page was last
  updated, recorded as an upper bound ([#807](https://github.com/currentai-org/os-ai-map/pull/807)).
- Capability moves 2 -> 4 for thunderkittens and 3 -> 4 for arm-compute-library and liger-kernel,
  each on an outside framework declaring it as a dependency
  ([#806](https://github.com/currentai-org/os-ai-map/pull/806)).
- The freshness sweep re-read every product confirmed more than 45 days earlier, across 24 PRs.
  Scores moved for jina-reader and laminar (open_source to open_core), docling and paddleocr
  (4 -> 5), anyscale-fine-tuning (2 -> 3), aegis-guard and mistral-large (4 -> 3) and gemma (5 -> 4)
  ([#764](https://github.com/currentai-org/os-ai-map/issues/764)).
- Merged the `ai2` organization into `allen-institute-for-ai`, which now lists all 23 of the
  institute's products and redirects the old slug
  ([#769](https://github.com/currentai-org/os-ai-map/pull/769)).
- mattersim's adoption moves 1 -> 2, banded on its PyPI package
  ([#758](https://github.com/currentai-org/os-ai-map/pull/758)).
- The #753 rulings placed the Coqui, Boson Higgs TTS 3, DINOv3 and SAM licenses, widened the dataset
  ladder's `use_bounded` to purpose bounds and counted rentable silicon as buyable. Fourteen
  deferrals close; voxtral moves 2 -> 3 and multipl-e 4 -> 3, and wan, qwen-image, hunyuan-3d and
  qwen-omni now score 1/closed on their current release
  ([#755](https://github.com/currentai-org/os-ai-map/pull/755)).
- mimo-pro now reads on MiMo-V2.6, and its capability moves 4 -> 5 on the Artificial Analysis
  Intelligence Index ([#751](https://github.com/currentai-org/os-ai-map/pull/751)).
- The software ladder gained `noncommercial` and `unstated` tiers and the model ladders `unstated`,
  all capped at 2; territorial and revenue-bound community licenses now sit at 3 and vendor
  non-commercial model licenses at 2. Twenty-eight deferrals close, and five scores move: deepprove
  up to 5, and nanonets-ocr, liveportrait, latentsync and open-sora down to 2
  ([#750](https://github.com/currentai-org/os-ai-map/pull/750)).

### Removed

- `governance` as a recorded `openness.components.context` key. Country, steward and dataset
  languages are identity attributes now, so the clause naming who governs a product is removed
  from the score files that carried it and from their `openness.raw`, which changes the payload's
  components text for those products. No score or class moved, and `check_components` now fails a
  record that brings the key back
  ([#684](https://github.com/currentai-org/os-ai-map/issues/684)).
- The warehouse tables `signal_github.repo_state` and `signal_huggingface.hub_state`.
  `signal_github.artifact_state` now carries release metadata, and the new
  `signal_packages.package_metadata` carries package metadata
  ([#760](https://github.com/currentai-org/os-ai-map/pull/760)).

### Fixed

- The site's Neon tables now load the regenerated payload. A push to `main` publishes OSO, and a
  dispatch that `regenerate.yml` sends once its commit lands reloads Neon, each in its own queue, so
  the site no longer serves the payload from before regeneration and a reload can no longer cancel
  an OSO publish
  ([#814](https://github.com/currentai-org/os-ai-map/pull/814), [#821](https://github.com/currentai-org/os-ai-map/pull/821)).

## [0.4.0] - 2026-09-26

### Added

- Two products: `agent-qa` in orchestration_agents, source available under FSL-1.1 (openness 2),
  and `wikipedia` in training_synthetic_datasets, open data under CC BY-SA (openness 5)
  ([#716](https://github.com/currentai-org/os-ai-map/pull/716), [#717](https://github.com/currentai-org/os-ai-map/pull/717)).
- `publish_runs.version` in the Neon schema, the dataset's semantic version, so the site's version
  badge reads it from the publish it serves (`SCHEMA_VERSION` 5)
  ([#703](https://github.com/currentai-org/os-ai-map/pull/703)).
- The Language-specific datasets category, published with 97 scored products: datasets built for
  underrepresented languages across speech, pretraining text, instruction data, parallel text and
  evaluation, three withheld corpora included
  ([#689](https://github.com/currentai-org/os-ai-map/pull/689)).
- A license leg on the contradiction sweep (`build/check_contradictions.py`): the repository
  license `signal_github` collects, against the license the openness score records. Built and
  withdrawn twice before, because the corpus records a license as a name plus a qualification and
  a comparison that misses the qualification reports records that were already right. It now
  reuses the rubric's own parsing and compares only where the recorded license covers the
  repository's code — an explicit `code` scope decides it, and otherwise the product's type does,
  since a model's or dataset's unqualified license is about the weights or the data. It abstains
  on any other qualification, on a compound with no single code-scoped part, and on a product with
  more than one repository row, and reports those abstentions grouped by rule so a quiet run can
  show it looked ([#640](https://github.com/currentai-org/os-ai-map/issues/640)).
- Four published categories from the two roster splits. `ml_orchestration` (29 products) took `ray`
  and the pipeline and scheduling tools out of the frameworks roster
  ([#429](https://github.com/currentai-org/os-ai-map/issues/429),
  [#596](https://github.com/currentai-org/os-ai-map/pull/596)). `agent_tools_protocols` then came
  apart into four rather than the three the issue proposed — `document_conversion` (20),
  `search_retrieval` (21), `agent_protocols` (20) and the remainder renamed
  `agent_tools_connectors` (21) — because the products separated that way once the peer sets were
  built ([#430](https://github.com/currentai-org/os-ai-map/issues/430),
  [#607](https://github.com/currentai-org/os-ai-map/pull/607),
  [#610](https://github.com/currentai-org/os-ai-map/pull/610),
  [#614](https://github.com/currentai-org/os-ai-map/pull/614),
  [#616](https://github.com/currentai-org/os-ai-map/pull/616),
  [#618](https://github.com/currentai-org/os-ai-map/pull/618)). The warehouse's scoring chain has
  not been rebuilt against the new taxonomy and `check_parity` reports the lag
  ([#647](https://github.com/currentai-org/os-ai-map/issues/647)).
- ADR-005, the inclusion principle for closed and platform products: they are on the map to mark the
  frontier, not to be catalogued, with a score of 4 or higher as an initial screen. It is guidance a
  curator applies rather than a predicate a build evaluates, and nothing in `build/` or `tests/`
  fails because a product sits below the line. The tail was surveyed against it — 81 above, 61
  below, 3 unmeasured of 145 ([#628](https://github.com/currentai-org/os-ai-map/pull/628)).
- A contradiction sweep, `build/check_contradictions.py`, and the weekly `contradiction-sweep`
  workflow. It asks whether anything already collected disagrees with a record, rather than whether
  a source still reads the way it did, so it is a warehouse read and fetches nothing. One leg today:
  a repository marked archived under a product that records no `end_of_life`. It raises and does not
  decide — `main` exits 0 with findings present — and `sources/contradictions_settled.yaml` records a
  ruling that an observation is not a defect, bound to the observed value so it expires when the
  observation changes ([#641](https://github.com/currentai-org/os-ai-map/pull/641)).
- Part 0 of `docs/reference/evidence-and-freshness.md`: a check exists to **refute** a score, and
  confirmation is what is left when refutation fails. It separates drift, which is about a fetch,
  from a contradiction, which is about a score, and separates the light corpus-wide pass from the
  heavy per-category refresh — only the second can confirm an axis
  ([#641](https://github.com/currentai-org/os-ai-map/pull/641)).
- A weekly `adoption-reconciliation` workflow, and adoption's `last_verified` now derives from the
  observation behind the scheduled run that re-measured it rather than from a person. 460 adoption
  axes gained a `derived_from` block naming the snapshot, the source run, the route and the measured
  level; a disagreement leaves the date where it was and raises the product on a tier-change queue
  instead. Only a SCHEDULED, successful materialization no older than two weekly cycles may date an
  axis ([#637](https://github.com/currentai-org/os-ai-map/pull/637)).
- `registry.product_score_notes`, publishing each axis's note to the warehouse — 2,289 rows, verified
  byte-identical to the notebook payload
  ([#623](https://github.com/currentai-org/os-ai-map/pull/623)).
- `components-listed` on the pretraining-data ladder: every component named and each resolving to a
  public source, while the mixture or sampling is withheld. Applied to the seven records whose cited
  evidence already states the discriminator
  ([#591](https://github.com/currentai-org/os-ai-map/pull/591)).
- `yylo-benchmark` to `evaluation_code`
  ([#582](https://github.com/currentai-org/os-ai-map/pull/582)).
- `yylo` (`yylo-dev/yylo`) to `orchestration_agents`, with the JUNO AI organization
  ([#561](https://github.com/currentai-org/os-ai-map/pull/561)).
- `not_primary_channel`, a per-artifact declaration on a product's artifact entries: the presence of
  the key exempts that artifact from the product's summed adoption figure and the value says why.
  Declared on `hexabot`'s npm widget and `yomo`'s crate, carried into
  `registry.product_artifacts` as a column the two deployed `signal_packages` models already read,
  and honoured by `build/adoption_measurements.py`, which now drops the artifact from the sum and
  falls through to stars where a product ships through no package at all. Both products band at
  level 2, where the 2026-08-14 minority-channel ruling put them; the `registry` static model gains
  a column and must be recreated on the platform rather than re-uploaded
  ([#562](https://github.com/currentai-org/os-ai-map/issues/562)).
- Automatic adoption of confidence-1.0 identity matches. A digest item whose name and graph agree
  is written to the resolution ledger without a human tick; anything below stays a checkbox. The
  weekly workflow opens a PR with the adopted entries and a person merges it, and auto-adopted
  entries are excluded from the identity eval so it cannot score the graph against its own output
  ([#552](https://github.com/currentai-org/os-ai-map/pull/552)).
- A `form_factor` dimension on the hardware openness ladder — board, module or chipset — recorded on
  all 20 `edge_hardware` products, with every rung that reads `schematics` now testing it first and a
  chipset rung that asks instead whether the datasheets are public and whether anybody can buy one.
  `rockchip-rk3588` is no longer deferred and reproduces the 3/documented it already recorded; no
  other score moved ([#219](https://github.com/currentai-org/os-ai-map/issues/219)).
- `embeddings_retrieval`, a published category of 35 products — models whose headline output is a
  vector or a relevance score rather than a chat completion. Extends the shared `pretrained`
  openness ladder, the first reuse of it outside `base_pretrained`; capability is anchored on
  MTEB/MMTEB with hand-authored rungs and six banding rules, and the roster includes the closed
  commercial API tier ([#540](https://github.com/currentai-org/os-ai-map/pull/540)).
- A rule in `docs/reference/openness.md`: where a product's openness and capability scores rest on
  different SKUs, the record must name which and why. `multi_sku_rule` resolves openness on
  distributed weights while capability reads the best tier a publisher ships, so a family with a
  small open checkpoint beside a hosted flagship measures two artifacts on two axes. Applied to
  `voyage-embeddings` and `esm-3`; the fix is disclosure rather than splitting the product
  ([#540](https://github.com/currentai-org/os-ai-map/pull/540)).
- `scientific_ai_models`, a published category of 34 products — models for scientific domains, from
  protein structure and single-cell biology through weather, materials and earth observation.
  Capability uses a `feature_matrix` instrument because the domain has no shared public benchmark
  ([#537](https://github.com/currentai-org/os-ai-map/pull/537)).
- `languagebench` (`fair-forward/evals-for-every-language`) to `evaluation_code`, with the
  `fair-forward` organization ([#531](https://github.com/currentai-org/os-ai-map/pull/531)).
- An `end_of_life` field on the product schema, and `perspective-api` declared ending. The map had
  two states for a product and neither was honest about a service with an announced shutdown date;
  the date and its source serialize onto the product row, and `check_payload` gates the shape.
  Nothing in the build compares the date to today, so an expired product is not yet treated
  differently — the post-expiry policy is deferred
  ([#524](https://github.com/currentai-org/os-ai-map/pull/524)).
- A comparison-cycle check in `check_capability`. The arithmetic check read each `relative_to` edge
  in isolation, so a cycle of edges could be individually valid and collectively unresolvable
  ([#516](https://github.com/currentai-org/os-ai-map/pull/516)).

### Changed

- Published datasets that state no license now cap at 2, not 3: there is no grant to rely on, but
  the files are out, and 1 is kept for what is closed or private. No-derivatives data scores 2 as a
  written exception for data, and Esethu's bounded commercial use scores 3. Fourteen dataset records
  move from 3/gated to 2/restricted and fifteen deferrals close. CC-BY-4.0 model weights join
  `permissive_non_osi`, and FSL-1.1 joins `competition_restricted`. On the dataset ladder, the
  rungs for data that is not published now outrank the license caps, so a withheld corpus stays at
  its lower rung whatever its license says ([#710](https://github.com/currentai-org/os-ai-map/pull/710), [#713](https://github.com/currentai-org/os-ai-map/pull/713)).
- The Kaitiakitanga License sits in the noncommercial tier: commercial use needs an explicit grant
  and access needs permission. `te-hiku-media-reo-maori-corpus`, the last deferred dataset row,
  scores 2 ([#715](https://github.com/currentai-org/os-ai-map/pull/715)).
- `mattersim` adoption is routed to its PyPI package, which ships the scored checkpoints. `scgpt`
  stays on its stars fallback, because its package installs the code while its checkpoints are
  downloaded from Google Drive ([#711](https://github.com/currentai-org/os-ai-map/pull/711), [#714](https://github.com/currentai-org/os-ai-map/pull/714)).
- The Neon publish runs only from `main`. A branch dispatch used to load Neon, which was safe while
  nothing read it; aipotluck.org now serves that schema live
  ([#703](https://github.com/currentai-org/os-ai-map/pull/703)).
- `langtrace` adoption now comes from Docker Hub pulls of its server image, averaged over the
  image's lifetime as a floor, instead of downloads of its Python SDK, which is declared
  `not_primary_channel`. It moved from 2 to 1, with no telemetry_observability stage move.
  `browserbase` moved to `reported_traction` on the vendor's own session and customer figures
  rather than Stagehand's downloads, with its level unchanged at 3
  ([#695](https://github.com/currentai-org/os-ai-map/issues/695)).
- `lakefs` openness moved from 5 (open source) to 2 (source available) after Treeverse relicensed
  lakeFS from Apache-2.0 to the Business Source License 1.1 with v1.87.0 on 22 September 2026. Its
  Additional Use Grant allows production use only of the unmodified release for internal purposes.
  No storage stage move ([#692](https://github.com/currentai-org/os-ai-map/issues/692)).
- `qdrant` and `milvus` adoption now comes from Docker Hub pulls of the server image, averaged over
  the image's lifetime as a floor, instead of downloads of their Python clients. Their pypi
  artifacts are declared `not_primary_channel`. qdrant moved from 5 to 3 and milvus from 4 to 3,
  with no storage stage move. `braintrust` moved to `reported_traction` with its level unchanged
  ([#658](https://github.com/currentai-org/os-ai-map/issues/658),
  [#690](https://github.com/currentai-org/os-ai-map/pull/690)).
- The shared dataset ladder names four more licenses: cc-by-nc-4.0 and cc-by-nc-sa-3.0 as
  noncommercial, cc-by-2.5 and cc-by as open data; no existing score moved
  ([#689](https://github.com/currentai-org/os-ai-map/pull/689)).
- `openness.components` gained a reserved `context` mapping for the keys a product's ladder does
  not read, such as `service`, `commercial` and `governance`. The 394 such clauses on 266 records
  moved into it, `raw` and every score unchanged, and `check_components` now fails a record whose
  top level holds an unread key or whose `context` holds a read one. Before this, an unread key
  dropped out of the score silently and `serialize_rubric` warned about it 389 times a run
  ([#188](https://github.com/currentai-org/os-ai-map/issues/188),
  [#683](https://github.com/currentai-org/os-ai-map/pull/683)).
- The Neon serving layer gains a `groups` table and a NOT NULL `categories.group_id`
  referencing it, so the `os-ai-map` schema carries the arc / group / category hierarchy the
  taxonomy declares. `SCHEMA_VERSION` is 4. The column is `group_id` because GROUP is reserved
  in Postgres. ([#621](https://github.com/currentai-org/os-ai-map/issues/621))

- A group tier between arc and category in `sources/taxonomy.yaml`: each arc now declares an
  ordered list of groups, each holding its categories. A category's group is derived from where
  it sits, as its arc and layer already are. The payload gains `group`/`group_slug` per category
  and a `group_order` list; `registry.categories` gains `group_name` and `group_slug`. Additive
  throughout, so `PAYLOAD_CONTRACT` stays at 1. ([#621](https://github.com/currentai-org/os-ai-map/issues/621))

- `check_parity` now separates taxonomy **lag** from drift. A divergence attributable to a whole
  category that exists on one side only — every product of a category the warehouse has no rows
  for, or every row under a category with no file in `sources/categories/` — is the scoring chain
  not having been re-materialized since a taxonomy change, which nothing in the repo can trigger.
  Those are reported and dated from the commit that created or deleted the category file rather
  than failed on, and fail like drift past fourteen days. Both tests are whole-category: one
  product missing from a category the warehouse does publish is still drift. The workflow now
  checks out full history, without which every lag reads as undatable and the bound never bites
  ([#647](https://github.com/currentai-org/os-ai-map/issues/647)).
- `docs/reference/` and `docs/architecture/` read as canonical reference rather than as a changelog.
  111 issue references were removed, along with the passages narrating why a rule changed
  ([#629](https://github.com/currentai-org/os-ai-map/pull/629)).
- A route abstains where its coverage is short rather than banding on a partial measurement
  ([#588](https://github.com/currentai-org/os-ai-map/pull/588)).
- An acceptable-use policy is conduct rather than a use bound on the model ladder, which settles the
  two ladders against each other ([#589](https://github.com/currentai-org/os-ai-map/pull/589)).
- `compilers` capability bands on surface and dependence rather than on pipeline depth. Separating
  CUTLASS from Composable Kernel would have scored CUDA's install base against ROCm's
  ([#592](https://github.com/currentai-org/os-ai-map/pull/592)).
- Adoption-only grading is documented as the intended behaviour rather than as a fallback
  ([#593](https://github.com/currentai-org/os-ai-map/pull/593)).
- `laminar` adoption 3 to 5, banded on its own measured downloads
  ([#572](https://github.com/currentai-org/os-ai-map/pull/572)).
- `mcp-inspector` adoption to 4, on the same basis
  ([#581](https://github.com/currentai-org/os-ai-map/pull/581)).
- `opencode` relabelled to `usage_volume`, with Cohere's SDK trap named
  ([#570](https://github.com/currentai-org/os-ai-map/pull/570)).
- The suggest-a-product form offers all 24 categories, re-derived rather than hardcoded
  ([#622](https://github.com/currentai-org/os-ai-map/pull/622)).
- The published prose is written for the reader rather than the score auditor. `docs/reference/product-copy.md`
  is now the guide for every hand-written string on the map, with eleven goldens and a 600-character note
  guard; every score note, source line and footnote in the corpus that used the rubric's own words, quoted a
  usage figure, or ran past the guard was rewritten to it, one commit per category, through a guarded editor
  that could move no score, date, URL or digest; a second pass per category brought the notes still over two
  sentences or 400 characters down to the argument for the rung, and took the reference to "this record",
  the second person and the over-long paragraph out of the product descriptions. A usage figure in a
  note now fails the suite unless the axis is on the product-fact allowlist, `prose_edit` refuses the
  rubric's words, a template opening and a new figure, and `UNDERSTATES` no longer reads the affirmative
  "is the primary distribution channel" as an admission, which drops four products from the pinned set. The dated "Verified" line is gone from all 763 product
  footnotes, `build/prose_worklist.py`, `build/prose_edit.py` and `build/check_prose_diff.py` are the tools
  for the next pass, `clean-corpus-prose` replaces the `clean-score-notes` skill, and the case law that lived
  as `#` comments in the rubric, registry and config files is under `docs/reference/` and `docs/sweeps/`
  ([#620](https://github.com/currentai-org/os-ai-map/pull/620)).
- `meta-ai` capability 3 to 4: reach was being read as capability, and reach is adoption. The
  hardware ladder's `firmware` vocabulary is now defined on necessity rather than size, after one
  board recorded `minimal` where nineteen recorded `required` for the same fact; `raspberry-pi-5`
  now reads `required` and no score moved with it, and `tensorlake-sandbox` held at 4
  ([#571](https://github.com/currentai-org/os-ai-map/pull/571)).
- The `pypi`, `npm` and `crates` adoption routes all read `currentai.signal_packages.downloads` with
  an `artifact_kind` filter. npm and crates previously pointed at no table, so a download count
  recorded on either is now falsifiable rather than merely re-checkable
  ([#568](https://github.com/currentai-org/os-ai-map/pull/568)).
- `observations.product_adoption_current` reads its package arm from
  `currentai.signal_packages.downloads` instead of `currentai.signal_pypi.package_downloads`, so the
  observation layer now sees npm and crates alongside PyPI. `channel` and `artifact_kind` are
  projected from the source row rather than hardcoded to `pypi`. The PyPI leg is unchanged — all 169
  rows carry the same values and the same `observed_at` — and 18 package rows over 16 products are
  new. Fourteen of those products gain a banded adoption measurement where the npm route previously
  resolved to no observation; `hexabot` and `yomo` stay on stars at level 2, because every package
  artifact they declare is `not_primary_channel`
  ([#562](https://github.com/currentai-org/os-ai-map/issues/562)).
- Capability abstained on the four scored evaluation datasets. `gaia`, `humanitys-last-exam` and
  `livebench` drop from 5 to null and `mt-bench` from 4 to null. Capability read as discriminative
  power decays as a benchmark is adopted and trained against, which makes it anti-correlated with
  adoption and puts the category on a treadmill; the twenty-eight records that already abstained
  had it right
  ([#548](https://github.com/currentai-org/os-ai-map/pull/548)).
- `compilers` reports an adoption gap where it previously reported none. A product at exactly 4 on
  both adoption and capability clears each cutoff while missing maturity, and where such a product
  is its category's best the category rendered with no gaps at all. 32 fully-open products across 13
  categories sit in that zone; `compilers` was the only category it silenced
  ([#549](https://github.com/currentai-org/os-ai-map/pull/549)).
- Every URL field the schemas constrain now requires a host, across the product, organization,
  score and registry schemas ([#554](https://github.com/currentai-org/os-ai-map/pull/554)).
- `last_verified` may be written by whatever confirmed the evidence, a person or a tool that re-read
  every establishing source, rather than by a person alone; a source is confirmed on the quoted
  fragments inside `shows` rather than the sentence around them; and machine re-dating is enforced
  to openness, so `--axes capability` now exits 2 instead of re-dating against the ruling
  ([#557](https://github.com/currentai-org/os-ai-map/pull/557),
  [#558](https://github.com/currentai-org/os-ai-map/pull/558),
  [#559](https://github.com/currentai-org/os-ai-map/pull/559)).
- `agenta` moved from `telemetry_observability` to `orchestration_agents`, capability 3 unchanged
  and re-anchored on `openhands` because its old anchor stayed behind. LlamaFactory renamed with an
  `aliases` field, and twelve arXiv citations repointed from `/abs` to `/pdf` behind a new
  `check_citations` gate ([#544](https://github.com/currentai-org/os-ai-map/pull/544)).
- Three license names ruled onto the shared `pretrained` tiers: `OpenMDW-1.1` to
  `permissive_non_osi`, `Llama-3.2-Community-License` to `use_bounded`, `CC-BY-NC-4.0` to
  `commercial_forbidden`. All four products that had been deferred for them now compute, and no
  recorded score moved — each had been hand-placed at exactly the value its tier produces
  ([#540](https://github.com/currentai-org/os-ai-map/pull/540)).
- `base_pretrained`'s openness ladder extracted into `sources/rubrics/pretrained.yaml` and inherited
  through `scoring_recipe: {extends: pretrained}`. Openness only: adoption and capability stay
  per-category, because neither instrument travels. The block moved verbatim and all 32
  `base_pretrained` scores reproduce ([#535](https://github.com/currentai-org/os-ai-map/pull/535)).
- Every workflow document and skill now leads its validation section with `build.preflight`, which
  runs each CI step locally and accounts for the three it cannot. It already existed and was
  undiscoverable, which is what `docs/operations/postmortem-2026-09-10-scientific-ai-models.md` was
  written about ([#539](https://github.com/currentai-org/os-ai-map/pull/539)).
- `perplexica` renamed to Vane, and `composable-kernel` re-declared, on the identity rulings of
  2026-09-08 ([#523](https://github.com/currentai-org/os-ai-map/pull/523)).

### Fixed

- `build/reverify.py` reported a licence that differed from the record only in case, such as the
  Hub's `apache-2.0` against a recorded `Apache-2.0`, as a refutation. It now folds case the way
  tier matching does ([#655](https://github.com/currentai-org/os-ai-map/issues/655),
  [#690](https://github.com/currentai-org/os-ai-map/pull/690)).
- Equivalence recall in the identity eval counted `pool` candidates, which no tier scores, in its
  denominator. That made the relation's recall floor unreachable rather than unmet: the gate armed
  for the first time when the ledger crossed `MIN_TRUTH` and failed at a value it had held all
  along. Measured over the candidates the corpus declares, recall reads 1.000. Resolving an
  undeclared artifact to an existing product is now reported separately and never graded
  ([#638](https://github.com/currentai-org/os-ai-map/pull/638),
  [#646](https://github.com/currentai-org/os-ai-map/pull/646)).
- The Details payload crossed marimo's 8&nbsp;MB per-cell cap and is now delivered across four
  carrier cells; the canary that asserted it was over the cap was asking the wrong question once the
  prose rewrite brought it back under, and the regenerating workflow now runs the payload tests it
  had never run ([#615](https://github.com/currentai-org/os-ai-map/pull/615),
  [#623](https://github.com/currentai-org/os-ai-map/pull/623)).
- The failure sentinel watches every workflow that runs unattended on `main`. It watched nine and
  four ran without it, including the weekly adoption reconciliation, which dates adoption axes and
  raises a tier-change queue; a silent failure there looks exactly like a week with nothing to
  report. The list
  must be literal, so a test now holds it answerable to the workflows
  ([#631](https://github.com/currentai-org/os-ai-map/issues/631),
  [#642](https://github.com/currentai-org/os-ai-map/pull/642)).
- `build/prose_edit.py` warns when a note says what the **record** used to say rather than what the
  product used to be. It warns and does not refuse: the distinction cannot be drawn by pattern, since
  the phrase in the one real instance is also an ordinary verb phrase
  ([#632](https://github.com/currentai-org/os-ai-map/issues/632),
  [#643](https://github.com/currentai-org/os-ai-map/pull/643)).
- The `PLATFORM MIRROR` banner is gated against the manifests, so a file claiming platform ownership
  and a manifest claiming repo ownership can no longer disagree silently
  ([#626](https://github.com/currentai-org/os-ai-map/pull/626)).
- A record disputing GitHub's licence classifier must cite the licence text it read
  ([#613](https://github.com/currentai-org/os-ai-map/pull/613)).
- Both Jina records scoped to the text line on every axis. `jina-embeddings` declared v4 and v5-omni
  in its scope while its artifacts, license compound and download sum excluded them; `jina-reranker`
  had the mirror-image defect and counted the multimodal `m0`. Neither score moved
  ([#540](https://github.com/currentai-org/os-ai-map/pull/540)).
- `edit-category` and `update-product` name the pytest gate, which neither did — a category or
  product edit can break a pinned test without failing any `build.*` check
  ([#534](https://github.com/currentai-org/os-ai-map/pull/534)).
- `reverify` addresses a source entry by position rather than by URL, so an axis citing one page
  twice under different `establishes` lists — legal, and 55 (product, axis) pairs do it — can no
  longer have a confirmation stamped onto the wrong citation. That defect is why the reverify
  workflow had a single run in its history and it failed
  ([#528](https://github.com/currentai-org/os-ai-map/pull/528)).

### Removed

- The third-of-a-category rung rule, from `docs/reference/capability.md`
  ([#611](https://github.com/currentai-org/os-ai-map/pull/611)).
- The `refresh-data` workflow and its weekly cron. Both fetchers it ran were deleted when ADR-003
  externalized the `catalog.*` tables, so every scheduled run since had failed
  ([#509](https://github.com/currentai-org/os-ai-map/issues/509)).

## [0.3.0] - 2026-09-05

Moved discovery off hand curation, and built the identity graph and Postgres serving layer
underneath it — **616 products across 18 categories**, from **348 organizations**.

### Added

- `mirror.code_unchanged_from` in `warehouse/dependencies.yaml`: a marker letting a mirror contract
  record a platform revision that was minted over byte-identical code (a cron cleared, a
  description added), which the coherence gate would otherwise forbid forever. Accepted only when
  the marker names the revision committed at the merge base, the revision strictly advances, the
  mirrored bytes are unchanged and `synced_at` does not regress; setting it alongside changed bytes
  is itself a violation, so the next genuine resync deletes the line (#489).
- A per-route handle-coverage metric in `build/identity_eval.py` — for each of `github`,
  `huggingface` and `homepage_domain`, how many of the orgs owning artifacts on that route declare
  the handle it needs — with a baseline ratchet in
  `tests/fixtures/identity_coverage_baseline.json` (github 211/299, huggingface 2/61,
  homepage_domain 6/27). Any scoring run exits 1 if a route's live ratio falls below its pinned
  ratio, so coverage can only go up; `--write-coverage-baseline` re-pins the file deliberately.
  Target floors wait on the Hugging Face handle review (#487, #491).
- `build/propose_org_handles.py`, which proposes `huggingface` org handles from the namespaces of
  already declared Hugging Face artifacts, grouped by org and checked for aggregator accounts and
  ownership conflicts, for review as a GitHub issue rather than seeded silently (#484).
- A weekly mirror-drift sentinel (`mirror-drift.yml`, Monday 08:30 UTC): every `mirror:` contract
  in `warehouse/dependencies.yaml` is compared against the platform's latest revision, and a red
  run is picked up by `report-failure.yml`, which opens or comments on the `sentinel` issue.
  Reports revision, hash, code, metadata-only and missing-model findings separately, and exits 2
  rather than passing whenever the platform cannot be read at all. A newer platform revision over
  byte-identical code is `metadata-only` and exits 0; a hash change at an unchanged revision
  number stays drift however well the code matches. Closes
  the gap where the repo's own gates stay green while the platform releases past a mirror; the
  first runs found eight of seventeen contracts behind. "Mirror resync" in
  `docs/operations/deploy-models.md` is the runbook (#486).
- `build/publish_neon.py` loads the gap map into Neon (Postgres) as the `os-ai-map` schema, so
  the site can read products, scores and freshness dates at request time instead of loading
  `build/notebook_data.json`. The tables are the target model from CLEVER FRANKE: products,
  the three axes, sources, lineage, categories, layers, stages, gaps, aliases and long tail.
  The model's primary keys,
  `NOT NULL`s, uniques and foreign keys are enforced by the database, so a load that would serve
  a dangling id fails instead. Five enums are enforced too, and an unmapped payload value fails
  the load rather than being coerced. It runs in
  `registry.yml` on every push to `main`, one step after the OSO publish, and needs the
  `NEON_DATABASE_URL` secret. The load is atomic: rows go into `os-ai-map_staging` and the
  cutover is two schema renames in one transaction, so a reader mid-request sees the whole old
  schema or the whole new one. Nothing is dropped in that transaction: the old schema is
  reclaimed at the start of the next run, and only after `pg_depend` shows nothing outside the
  publisher's own schemas depends on it, because `CASCADE` follows dependencies rather than
  schema membership. The gallery tables are not published at all — they are CMS-authored, and a
  schema rebuilt from source cannot hold rows it did not produce. A `publish_runs` row records the commit, the schema version, the
  build and release dates and the per-table row counts of each load. The table set, grain and
  types live in `build/neon_schema.py`, which is the one place to change them. After the load,
  `build/neon_status.py` connects again and writes the table and row counts a reader now sees,
  the constraint tally and the `publish_runs` row, to the run summary;
  `gh workflow run registry.yml --ref <branch>` runs the same load from a branch, with the OSO
  publish guarded on `push` to `main` so a dispatch never reaches it (#485).
- An explicit `reclaimed-as-dependency` transition in the externalization receipt, so a table that
  an in-scope governed asset starts reading again moves from externalized back into the governed
  dependency graph as a recorded event instead of an edited record. The disposition history is
  append-only (in-scope → externalized → reclaimed-as-dependency) and gated: the reclaim must name
  the prior entry, an in-repo reader that genuinely reads the table, and a dependency contract with
  a mirror block (#481).
- A weekly digest issue of low-confidence identity items (`identity-digest.yml`, Monday
  09:00 UTC): membership, equivalence, and org edges the identity graph could not auto-emit,
  capped at 25 a week, each with a pre-filled ledger entry ready to paste into
  `sources/resolution_ledger.yaml` once decided (#479).
- The digest renderer now reads the table's own `rank` and never re-sorts: items render in
  `currentai.identity.digest`'s rank order, grouped by relation for reading but each carrying
  its global rank, with a "Top 5 this week" summary at the top; `evidence` renders as linked
  bullets instead of bare method names, parked items collapse to a per-relation count, and the
  scorecard gets a fourth line breaking the ranked set down by relation (#490).
- Organization platform handles (`sources/org_handles.yaml`) and model release-name families
  (`sources/model_families.yaml`), published as `registry.org_handles` and
  `registry.model_families` — declared identity evidence for who owns which account and which
  release names bridge to which tier-level product (#474).
- Per-product `overall_score` and `tier` (`leading` for score ≥ 4.5, `strong` for
  4.0 ≤ score < 4.5, else `null`) fields, a `depth` category gap that fires at Stage 4, and a
  `descriptions.tiers` legend in the payload (#87, #318).
- `build/identity_eval.py`: replay eval that scores the `currentai.identity.*` edge tables
  against prior human decisions (the resolution ledger, declared artifacts, org rosters, and
  a known-negatives set), with precision floors on the four relations automation is planned
  for and recall floors on three of them — checked only once a relation has at least 20 truth
  items. `org` recall is a regression invariant instead (≥ 0.99, graded on live runs only),
  since its truth is restricted to the pairs a declared handle can bridge, and per-route
  handle coverage is the coverage metric in its place. Two rules are
  pinned as tests rather than metrics: a name-match edge never auto-emits (checked against
  `method` as an array, matching the deployed SQL) and a scoring-bearing membership edge
  never auto-emits regardless of confidence. Truth is built from DECLARED (head/tail)
  artifacts only, so `equivalence`, `org` and `artifact_identity` — sourced from every tier,
  head/tail/pool — split on their `candidate_tier` column: precision/recall are computed over
  the declared slice truth covers, and `n_emitted_at_threshold`/the review digest are
  computed over the pool slice automation would actually act on. Scheduled weekly as
  `identity-eval.yml`, which runs a fixture on every PR and
  `--from-warehouse` on schedule — `--allow-unprovisioned`, which the workflows no longer pass,
  skips cleanly (exit 0) only
  on a genuine missing-table error (matched against Trino's own live wording, verified against
  `currentai.identity.equivalence_edges` while undeployed: a live `--from-warehouse` run now
  exits 0 as intended) while the identity dataset is undeployed, exits 2 on any other failure
  (auth, timeout, a missing column, an unrecognized `candidate_tier`/`product_tier` value),
  and refuses to run at all once `warehouse/assets.yaml` marks the dataset deployed (#476).

### Changed

- Resynced five drifted mirrors against the platform's released revisions:
  `currentai.scores.openness_facts` (7 → 9),
  `currentai.scores.openness_computed` (15 → 17) and `currentai.signal_github.artifact_state`
  (2 → 3) now record the deployed revision (#488).
- Every surrogate `id` in the Neon serving layer is now derived from the row's natural key —
  the first 63 bits of `sha256("<table>:<key>")` — instead of from its position in a sorted
  list. Adding one product used to renumber every row after it, so an id that had reached a
  URL, a cache or a CMS reference pointed at a different product after the next publish. The
  id and foreign-key columns widen from `integer` to `bigint` to hold the hash, the publish
  fails naming both keys if two ever collide, and the ordinal the old ids carried moves into
  `layers.sort_order`, `categories.sort_order`, `long_tail_top.sort_order` and `stages.num`.
  `schema_version` is 3. The slug stays the canonical identity for links and for anything
  another system stores (#496).
- Reclassified `org` recall in the identity eval from a coverage floor to a regression invariant at
  ≥ 0.99, graded on live runs only. Recoverability is decided by the same handle route the graph
  emits on, so recall answers "does the resolver use the evidence we gave it" and never "have we
  given it enough" — the eval labels the row `recall invariant`, and per-route handle coverage is
  what measures reach. Org precision keeps its 0.97 floor (#482, #491).
- The identity digest no longer resurfaces a parked item on age, or reports an item's age. The digest
  table has no observation history behind it — `first_seen` dates the snapshot, not the discovery —
  so the parked line promises only that an item returns when its evidence gets stronger, the
  scorecard's oldest-unresolved-age line says the history does not exist yet, and `evidence` is the
  only resurfacing reason in the vocabulary (#491).
- Dropped `--allow-unprovisioned` from the `identity-eval` and `identity-digest` workflows now
  that the identity dataset is deployed and contracted. Both modules refuse the flag once a
  `currentai.identity.*` contract with a `mirror` block exists, so a missing table is a real
  failure again rather than a green skip (#480).
- Split the labour between stage and gap text: a stage says where a category stands, a gap says
  what it needs. They render together in the category drawer, and written in one mood they
  restated each other — `depth` fires if and only if the stage is 4, so both sentences carried
  the same fact (#87, #321).
- Took the record's own scoring history out of score notes - "RE-BANDED 2026-08-14", "Class
  corrected from open_core on 2026-07-30", "LEVEL CORRECTED 3 -> 2". The reasoning behind each
  correction stays, in the present tense; the chronology goes to git, which already holds it with
  the diff and digests that produced it. A note may no longer state a date at all, enforced by
  `test_no_note_states_a_date_unless_it_is_a_product_fact` against a reviewed allowlist of 26 axes
  whose dates are facts about the product rather than about the reading (#322, #323).
- Rewrote the stage and gap definitions the payload carries — the text rendered in the site
  legend and category drawer. Stage 4 and the `depth` gap no longer define each other, the
  `adoption` gap no longer defines itself by its own threshold, and the `disclosure` gap no longer
  ships a repo path to the public payload. `docs/reference/gap-analysis.md` and
  `docs/methodology.md` now quote these definitions verbatim, with thresholds and assignment rules
  kept alongside rather than restated, and a test enforces the match (#87, #320).
- Split the `maturity` category gap into `depth` (Stage 4) and its `capability`/`adoption`
  drivers, which now fire together wherever both apply, and redefined the `adoption` gap
  independent of capability (#87, #318).
- `registry.tail_products` now includes homepage-bearing tail rows, previously silently dropped
  even though they validated (+27 rows; every one is a tail product that already declares
  another artifact kind, none homepage-only) (#472).
- Consolidated GitHub/PyPI/npm/crates/arXiv/Hugging Face artifact-identity canonicalization,
  previously duplicated and drifted across three modules, into one (#472).
- Brought all seven deployed `currentai.identity.*` models under repo governance (ADR-003):
  read-only mirrors under `warehouse/models/identity/`, plus dependency contracts pinning each
  model id, released revision and file hash, so `build/identity_eval.py`'s and
  `build/identity_digest.py`'s inputs are versioned, hashed and reviewable. Mirrored the three
  pool feeds (`signal_hfhub.model_universe`, `signal_openrouter.models`,
  `signal_goodailist.repo_catalog`) the same way, since the dependency gate requires a mirror
  for every `currentai.*` input a governed reader reaches (#480).
- Recorded `currentai.signal_goodailist.repo_catalog`'s return to the dependency graph as a
  `reclaimed-as-dependency` event in `warehouse/audits/externalization.json`: the identity
  graph's `artifact_nodes` model reads it, so it is contracted again while the original
  externalization entry stays byte-identical as history (#481).

### Deprecated

- The per-product `maturity` and `mature` keys, dual-published for one release so consumers can
  migrate before removal. Replacements: `maturity` → `overall_score`; `mature` →
  `tier == "leading"` and `openness.bucket == "open"` (#87, #318).

### Removed

- The `maturity` gap type (#87, #318).

### Fixed

- `homepage` artifact identity now keys on the full canonical URL (host and path), not the bare
  domain — two products sharing one company's domain at different paths are no longer treated as
  a collision. A shared domain is corroborating evidence of ownership, never proof of identity;
  it never establishes equivalence between two candidates and never suppresses a second one.
  `registry.tail_products` homepage rows now carry that full URL in `artifact_id` (#477).
- `registry.product_artifacts`'s `crates` `artifact_id` now serializes the bare crate name
  instead of the full crates.io URL (one row: `yomo`) (#472).
- The resolution ledger now keys a `product_membership` ruling on the product it names
  (`resolves_to`), not on the artifact alone. One package can legitimately be `member_of` one
  product's measurement and `not_member_of` another's — the loader used to raise
  `DuplicateResolution` on that legitimate case. `registry.resolution_ledger`'s grain moves to
  one row per `(artifact_kind, artifact_id, relation, resolves_to)` to match (#478).


## [0.2.0] - 2026-08-16

Grew and re-verified the corpus end to end, on top of a new evidence-based scoring pipeline.

### Added

- **One new category** (Dataset Processing Tools) and **85 products** — a net gain of 14
  after consolidation — bringing the map to **472 products across 16 categories** and 257
  organizations.
- **Scoring ladders:** a shared openness ladder for software across ten categories, shared
  ladders for datasets and hardware, per-product-type variants, and a single license scale
  used everywhere (#126, #129, #131, #137, #139).
- **An adoption measure** with per-product-type bands, declared scales, and readings backed
  by real usage signals (#171, #175, #176, #224, #227).
- **Evidence-based scoring:** openness scores are now computed from recorded evidence
  instead of being hand-authored — a machine-readable scoring rubric, an evidence store,
  and computed scores brought back into the repo for review (#98, #101, #102, #103, #108).
- **Automated verification checks** for verification-date support, source attribution and
  digests, sampled refetch reproducibility, and score reproduction from the declared rubrics
  (#127, #128, #134, #136, #148).
- **Structured openness and license records,** converted across the whole corpus, with each
  license part recorded as its own piece of evidence (#185, #186, #191–#198, #216, #217).
- **A routing table** naming the authoritative source for each scoring dimension (#103),
  and freshness reporting behind a 30-day refresh window (#102, #162, #267).
- **Artifact tooling:** an arXiv artifact type, a tool that proposes candidate artifacts,
  and a check that declared artifacts resolve to what they claim (#100, #104, #165, #170).
- **Skills:** `refresh-category` and `refresh-all-categories` to drive the re-verification
  pass (#158).

### Changed

- **Re-verified all 472 products** against named, reopenable evidence, preferring primary
  sources where available — 385 product records and their scores updated — and edited all 15
  existing categories.
- **Made product descriptions neutral** rather than marketing copy, under one standard for
  the description and comments fields (#147, #222).
- **Consolidated closed-model point releases** into the tier the vendor sells and fixed each
  product's identifier so it stays stable; alternate names now live on the records they
  identify (#114, #121, #157).
- **Reorganized the docs** into five task-based workflows over a shared reference layer, with
  a check that keeps them consistent and a skill registry (#269, #271, #274).
- **Added a read-only copy** of the scoring and signal models that run on the OSO platform,
  so they can be read from this repo (#272).

### Removed

- **Retired or consolidated 71 product entries** — collapsing point releases into vendor
  tiers and dropping projects that were renamed or shut down.
- Replaced the frozen GoodAI List CSV with a live data feed, and removed warehouse CSV files
  that nothing used (#110, #309).
- Removed an openness class the schema forbids, obsolete prose-cleanup tooling, historical
  snapshots, and dead build code (#178, #179, #306, #310).

### Fixed

- Corrected score, license, and adoption records against reachable evidence across the
  corpus (#204, #215, #226, #255, #260).
- Dated each score file from its last content change, not its last file touch (#190).
- Stopped the score-import step from overwriting the "last verified" date through a stale
  cache, and reverted the dates it had written (#115, #124).
- Reconciled the verification tracking file and restored nine deferred items (#301).

## [0.1.0] - 2026-07-01

Initial release: the first full snapshot of the AI Stack Map corpus, at the start of July —
**458 products across 15 categories**, from **249 organizations**, each scored on openness,
adoption, and capability. Tagged at commit `2e9d6eb`.

[unreleased]: https://github.com/currentai-org/os-ai-map/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/currentai-org/os-ai-map/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/currentai-org/os-ai-map/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/currentai-org/os-ai-map/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/currentai-org/os-ai-map/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/currentai-org/os-ai-map/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/currentai-org/os-ai-map/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/currentai-org/os-ai-map/releases/tag/v0.1.0
