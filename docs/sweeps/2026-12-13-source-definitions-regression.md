# Software `source` definitions: corpus regression check, 2026-12-13

Ruling R-2026-12-13-c rewrote two of the software ladder's `source` definitions
(`sources/rubrics/software.yaml`; the reasoning is in `docs/reference/openness.md`, "What `partial`
and `closed` source mean"):

- **`partial`:** source implementing some substantive functionality of the evaluated product is
  published, but the complete implementation is not.
- **`closed`:** no source implementing the evaluated product's core functionality is published.
  Client SDKs, API wrappers and deployment tooling alone do not qualify.

The maintainer made a corpus-wide check against the new text a condition of merging. This is that
check. **No score changed with it.** The only score record edited alongside the ruling is
`reducto`, whose self-hosting claim was wrong. It stays at 1/`closed`. Every move, conflict and
question listed below waits on the maintainer. The maintainer's decisions, and the moves made on
them, are under "Maintainer decisions, 2026-12-13" at the end.

## Scope and method

Every category that scores software extends the shared ladder through
`scoring_recipe: {extends: software}`, and no other recipe reads `source` with these values. That
covers 799 products: 628 `public`, 25 `partial`, 145 `closed` and one unanswered (`atlas-data`,
which a separate rung scores). Every `partial` record sits at 2/`source_available` and every
`closed` record at 1/`closed`, so a move is always 2 → 1 or 1 → 2.

Each `partial` and `closed` record was read in full: components and their details, the note, and
the sources. Where the record left open what the published code does, the primary source was
fetched on 2026-12-13 with `build.fetch_source`, through the Actions route for `api.github.com`. Those
checks are listed under "Evidence fetched" with their digests.

Closed records were also checked for open components the record does not mention, because a
reading from records alone can miss one. The first pass checked six: `lm-studio`,
`github-copilot`, `github-copilot-ide`, `deepseek-chat`, `credo-ai` and
`amazon-bedrock-evaluations`. It found `lm-studio`'s `mlx-engine` and the Copilot Chat extension. A
second pass, on review, checked the large vendors' closed records whose reading rested on
documentation or client SDKs alone, through the vendor's GitHub organization or a repository
search: `huggingface-hub-platform`, `hugging-face-inference-providers`, `braintrust`,
`kaggle-datasets`, `kaggle-models`, `modelscope`, `groq-inference`,
`amazon-bedrock-agentcore-identity`, `amazon-bedrock-agentcore-memory`, `auth0-for-ai-agents`,
`datadog-llm-observability`, `perplexity` and `perplexity-sonar-api`. It found Hugging Face's
dataset viewer backend, and Braintrust's AI proxy and `autoevals` library. The other organizations
publish clients, samples, deployment tooling, benchmarks, or projects the map scores separately.
Apify's first-party Actors, which the review also raised, change the reason for a `partial` record
but not its value. The remaining SDK-only records, among them the Microsoft, Google and AWS pipeline
and identity services, were read from the record alone.

Three readings were applied throughout:

1. **A client is anything that only calls, wraps, installs or tracks the product.** An SDK, a CLI
   over the API, an MCP server in front of the hosted API, a Helm chart or Terraform installer, an
   issue tracker or a cookbook leaves a product `closed`. Code that does part of the product's work
   (a core library, a server component, an on-device runtime, a gateway, or an evaluation harness
   the record treats as one of the product's components, like `vals-ai`'s Valkyrie) is
   substantive. A project the record treats as separate from the product is question A, and an
   app or extension the user installs is question B.
2. **`partial` and `closed` are read as one line.** `partial` asks for *substantive* functionality
   and `closed` for none of the *core*. A product publishing code for a peripheral feature and
   nothing of its core meets both texts. Two records turn on that gap: `huggingface-hub-platform`,
   whose dataset viewer backend does real work for every dataset page while the Hub's repository
   hosting stays closed, and `braintrust`, whose AI proxy is a feature beside its logging and
   evaluation core (question C). This check reads such code as `partial` when it does part of the
   product's work, because `partial`'s text is then met, and marks both rows so the maintainer can
   read the gap the other way.
3. **A third party's project never counts.** A sandbox built on Firecracker, Kata Containers or
   gVisor that its vendor did not write publishes nothing of its own, and the same holds for
   research code another organization publishes, such as the FlashAttention and ThunderKittens
   repositories `together-inference-engine`'s record names.

## Summary

| | records | unchanged | would move | conflict with an earlier ruling | open question |
|---|---:|---:|---:|---:|---:|
| `partial`, 2/`source_available` | 25 | 16 | 4 to `closed` | 2 | 3 |
| `closed`, 1/`closed` | 145 | 129 | 3 to `partial` | 0 | 13 |
| **total** | **170** | **145** | **7** | **2** | **16** |

Questions A, B and C hold 11, 3 and 3 of the 16 open records. `braintrust` is under both A and C
and is counted once. The two conflicts, `claude-agent-sdk` and `amazon-q-developer`, are set out
under "Earlier rulings that bear on this", and `amazon-q-developer` is also listed under B and C.
Two records counted as unchanged, `arcade` and `daytona-sandbox`, are unchanged because an earlier
ruling already settles them.

### Would move under the new text

| Product | Category | Recorded | Would move to | Why |
|---|---|---|---|---|
| `webcontainers` | deployment | partial, 2 | closed, 1 | The public repository is an issue tracker and the npm package is a client that loads StackBlitz's runtime. The runtime is not published. |
| `patronus-evaluation-platform` | evaluation_code | partial, 2 | closed, 1 | `patronus-py` is the SDK for tracing, remote evaluators and experiment tracking against the hosted API. The record calls it "a client wiring to the hosted API, not the engine". Same SDK-only shape as `promptlayer`, which is closed. |
| `context7` | search_retrieval | partial, 2 | closed, 1 | The MIT MCP server, CLI and SDK are clients. The API backend, parsing engine and crawling engine are private. |
| `logfire` | telemetry_observability | partial, 2 | closed, 1 | The MIT SDK sends OpenTelemetry data to the platform, and the platform's server and UI are closed. Same SDK-only shape as `datadog-llm-observability` and `promptlayer`, both closed. |
| `pipedream` | agent_tools_connectors | closed, 1 | partial, 2 | The record says "tool definitions are published, the platform is not". The PipedreamHQ/pipedream README says the repo contains "The code for all pre-built integration components", which is the code behind the tools Connect serves. The hosted runtime and credential store stay closed. |
| `lm-studio` | ui_api | closed, 1 | partial, 2 | The record says only "peripheral CLI/SDKs are open". The lmstudio-ai org also publishes `mlx-engine` (MIT, "LM Studio Apple MLX engine"), one of the two runtimes LM Studio's own description names. The app and its llama.cpp integration stay closed. |
| `huggingface-hub-platform` | model_hubs | closed, 1 | partial, 2 | Not in the record. `huggingface/dataset-viewer` (Apache-2.0) is "the backend that provides the dataset viewer with pre-computed data through an API, for all the datasets on the Hub". Its README says the frontend "is not open-source, as the rest of the Hub". The viewer does part of the Hub's work but is not its repository hosting, so this row depends on reading 2. |

### Earlier rulings that bear on this

Four in-force rulings already decide records this check reads. R-2026-12-13-c does not overturn
any of them. Where a reading of the new text points the other way, the record keeps the value the
earlier ruling gave it until the maintainer decides.

| Ruling | What it says | Records | What it means here |
|---|---|---|---|
| R-2026-10-08-w | "A closed piece that is the product's core function makes it source_available, as with the Claude Agent SDK." | `claude-agent-sdk` | **Conflict.** The maintainer settled this record by name as `partial`, 2/`source_available`. Under the new `closed` text it is an MIT Python wrapper around the bundled, closed Claude Code binary, which is the agent: an API wrapper alone, which would make it `closed`. The maintainer decides whether R-2026-12-13-c replaces the ruling's first clause. `docs/reference/openness.md` keeps that clause as written. |
| R-2026-11-12-i | Arcade's `arcade-mcp` "would be assessed as its own product; it does not raise the platform's score", and "A published SDK or framework is not the source of a managed authentication and execution service." | `arcade` | Answers question A for `arcade`, which stays `closed`. It is also the existing precedent for question A as a whole, and it points to "no". |
| R-2026-11-08-l | "Open SDKs and an archived server release do not make the current service source-available." | `daytona-sandbox` | `daytona-sandbox` stays `closed`. The ruling rules out "an archived server release", which narrows question C. |
| R-2026-10-08-zc | "Record Amazon Q Developer's CLI as an open part." | `amazon-q-developer` | **Conflict.** The record stays `partial`. AWS no longer maintains the CLI, so a "no" to question C would point to `closed`, against this ruling. The maintainer decides. |

### Questions for the maintainer

**A. Does a project the vendor releases separately count when the hosted product runs it?** The
ruling asks about source "of the evaluated product". In eleven records the vendor publishes a
project the record treats as separate from the evaluated product (released under its own name,
and often scored as its own product on the map), while the record, the product's description or
the vendor's documentation says the evaluated product runs on it. If such a component counts,
these move. If it does not, they stay as they are. R-2026-11-12-i is the existing precedent and
points to "no": a framework the vendor releases as its own product is assessed as its own product
and does not raise the platform's score. That ruling settles `arcade`, which is not listed.
Third-party projects are excluded either way (reading 3). Perplexity's `pplx-garden` was checked
for the same reason as `deepseek-chat` and is not listed: its paper describes "three production
systems", but no source read ties them to the Perplexity app or the Sonar API, and Perplexity's
own posts about it returned 403.

| Product | Category | Recorded | If it counts | The vendor's project, and the evidence that the product runs it |
|---|---|---|---|---|
| `predibase` | finetuning_code | partial, 2 | stays partial | LoRAX, which the product description says the platform "serves models through". Ludwig is also the founders'. If it does not count, it moves to closed. |
| `zep` | agent_memory | closed, 1 | partial, 2 | Graphiti, scored as its own product. Its README says "Graphiti is the graph construction framework inside Zep". |
| `union` | ml_orchestration | closed, 1 | partial, 2 | Flyte. The product description: "Commercial AI runtime built on Flyte". |
| `confident-ai` | telemetry_observability | closed, 1 | partial, 2 | DeepEval, which the platform's evaluations are layered on. Scored as its own product. |
| `aws-lambda` | deployment | closed, 1 | partial, 2 | Firecracker, which the record calls "the microVM substrate underneath it". |
| `google-cloud-run` | deployment | closed, 1 | partial, 2 | gVisor, "one of its isolation layers". |
| `cloudflare-sandboxes` | deployment | closed, 1 | partial, 2 | workerd, the open Workers runtime. The record cites its README: workerd "is not a hardened sandbox", and the managed service adds layers around it. The `@cloudflare/sandbox` npm package is a client and does not count. |
| `anyscale-fine-tuning` | finetuning_code | closed, 1 | partial, 2 | Ray Train. LLaMA-Factory and SkyRL, which the record also names, are third-party. |
| `google-cloud-tpu-inference` | inference_code | closed, 1 | partial, 2 | JetStream, which the record calls "the open serving frontend". The record scopes the product to the closed Pathways runtime, which is a reason to read this one as unchanged even if the answer is yes. |
| `deepseek-chat` | ui_api | closed, 1 | partial, 2 | FlashMLA, DeepEP and the other Open Infra releases, "humble building blocks of our online service: documented, deployed, and battle-tested in production" (open-infra-index README). FlashMLA is scored as its own product. The chat application itself is not published. |
| `braintrust` | telemetry_observability | closed, 1 | partial, 2 | Not in the record. `autoevals` (MIT), a scorer library Braintrust develops and releases on its own: its README calls logging results to Braintrust "completely optional". Braintrust's documentation says users can "select them in the UI when running experiments, testing in playgrounds, or setting up online scoring rules". Its AI proxy is under question C. |

**B. Is an end-user app or extension that runs on the user's machine substantive?** The `closed`
text names client SDKs, API wrappers and deployment tooling. An app or editor extension the user
installs is none of those, and such apps differ in what they do. Some do part of the product's
work on the user's machine: Copilot's agent mode plans, edits files and runs commands inside VS
Code, and the Amazon Q Developer CLI's agent reads and writes files and runs commands. Others
present a remote service: the record reads Lumo's iOS app as a shell around a web view of Proton's
hosted service, where the backend, routing and model serving run. Reading 1 would count the first
kind as substantive and the second as a client, but the ruling names neither, so all four are left
to the maintainer, and the two kinds may take different answers.

| Product | Category | Recorded | What runs on the user's machine | If it counts | If it does not |
|---|---|---|---|---|---|
| `github-copilot-ide` | ui_api | closed, 1 | Not in the record. The Copilot Chat extension for VS Code (MIT, `microsoft/vscode-copilot-chat`, since moved into the main VS Code repository) provides chat, inline chat and agents that work in the user's workspace, "autonomously planning work, editing files, running commands". The models and the Copilot service are remote. | partial, 2 | stays closed |
| `github-copilot` | orchestration_agents | closed, 1 | The same extension. The record scores agent mode, which the extension runs locally ("Use agents locally in VS Code"). The cloud coding agent that runs assigned tasks in the background is not published. | partial, 2 | stays closed |
| `amazon-q-developer` | orchestration_agents | partial, 2 | The Q Developer CLI (MIT and Apache-2.0). Its chat agent's tools include `fs_read`, `fs_write`, `execute` and `use_aws`, so it reads and writes files, runs commands and calls AWS from the user's machine. The IDE plugins and the service are closed. Also under question C, and R-2026-10-08-zc. | stays partial | closed, 1 |
| `lumo` | ui_api | partial, 2 | The GPLv3 web, iOS and Android apps. They present Proton's hosted service: the record reads the iOS app as "a thin SwiftUI shell around a web view pointing at Proton's hosted service", and the backend, routing and model serving are closed. | stays partial | closed, 1 |

**C. Does code the vendor still presents as the product's implementation, but no longer
maintains, count?** R-2026-11-08-l already rules out an archived or superseded release, so
`daytona-sandbox`, whose AGPL v0.190.0 server survives only at its tag, stays `closed`. `zep` is
the same shape. Zep has "decided to stop maintaining and releasing Zep Community Edition", the
Community Edition survives at the repository's release tags (the v1.0.2 README describes "Zep
Community Edition"), and the default branch's README now says it is "not Zep's product or
service". It stays `closed` on this question, and Graphiti keeps it under A. The open question is
narrower: code the vendor still points to as the product's implementation but has stopped
developing.

- `chatbot-arena` (partial): FastChat's README still says "Currently, Chatbot Arena is powered by
  FastChat", but it has had no release since February 2024, and the record notes it is stale
  against the hosted platform. If it counts, it stays `partial`. If not, it moves to `closed`.
- `credo-ai` (closed): Credo AI's Lens framework carries "This project is no longer maintained",
  although its README still says the Credo AI app does "AI assessment (via Lens)". If it counts,
  it moves to `partial`.
- `braintrust` (closed): `braintrust-proxy` (MIT) holds "the underlying implementation" of
  Braintrust's AI proxy, and Braintrust's documentation says "The AI proxy is open source". The
  same page marks the proxy deprecated: it "will no longer be regularly maintained", and hosted
  requests to `api.braintrust.dev/v1/proxy` "now route to the gateway", whose source is not among
  Braintrust's public repositories (both pages of the organization's listing were read). Braintrust still runs the standalone proxy at
  `braintrustproxy.com/v1`, the only endpoint for temporary credentials. The proxy is a feature
  beside the product's core, so this row also depends on reading 2. If it counts, `braintrust`
  moves to `partial` whatever the answer to A.
- `amazon-q-developer` (partial): the CLI's README says "This open source project is no longer
  being actively maintained and will only receive critical security fixes", and that the CLI is
  now available as Kiro CLI, "a closed-source product". R-2026-10-08-zc records the CLI as an open
  part, so the record stays `partial`. A "no" here would point to `closed`, against that ruling,
  and the maintainer decides between them.

## Every `partial` record (25)

| Product | Category | Recorded | What is published | Verdict | Evidence |
|---|---|---|---|---|---|
| `memori` | agent_memory | partial, 2/source_available | Apache-2.0 SDKs and the core that stores memories in the developer's database and recalls them. The engine that extracts memories is not published. | unchanged | record: source detail, note |
| `validmind-library` | assurance_evidence | partial, 2/source_available | The test library (AGPL-3.0 or commercial), which runs the validation tests. The documentation platform it logs to is closed. | unchanged | record: source detail, note |
| `tensorrt` | compilers | partial, 2/source_available | The ONNX parser, plugins, bindings and samples (Apache-2.0). The optimizing builder ships as a binary. | unchanged | record: note |
| `registry-of-open-data-on-aws` | data_hubs | partial, 2/source_available | The registry's entries and schema as YAML, with the scripts and build spec around them (Apache-2.0). The website build and hosting are not published. | unchanged (the catalog is the registry's substance) | record; repo root listing and README fetched |
| `the-cancer-imaging-archive` | data_hubs | partial, 2/source_available | NBIA, the image archive software (BSD-3-Clause), deployable by anyone. The WordPress collection manager is not published. | unchanged | record: source detail, note |
| `webcontainers` | deployment | partial, 2/source_available | An MIT repository that is only an issue tracker, and a client package. The runtime is licensed separately by StackBlitz. | **would move to closed, 1** | record: note |
| `artificial-analysis-intelligence-index` | evaluation_code | partial, 2/source_available | Stirrup (MIT), a harness that runs several of the Index's evaluations. The Index pipeline is not published. | unchanged | record: source detail, note |
| `chatbot-arena` | evaluation_code | partial, 2/source_available | FastChat (Apache-2.0), the arena's original implementation, without a release since February 2024. | open (question C) | record: source detail, note |
| `epoch-ai-benchmarks` | evaluation_code | partial, 2/source_available | MIT and Apache evaluation components. No end-to-end harness, and FrontierMath stays private. | unchanged | record: source detail, note |
| `patronus-evaluation-platform` | evaluation_code | partial, 2/source_available | `patronus-py`, the SDK for tracing, remote evaluators and experiments against the hosted API. | **would move to closed, 1** | record; PyPI metadata fetched |
| `vals-ai` | evaluation_code | partial, 2/source_available | Valkyrie (AGPL-3.0), its agentic-benchmark harness, and its model library (MIT). Test sets private. | unchanged | record: note |
| `federated-compute-platform` | federated_learning | partial, 2/source_available | The device side of the platform and its protocol definitions (Apache-2.0). The production server is not published. | unchanged ("client" here is the on-device runtime, half the platform) | record: source detail, note |
| `predibase` | finetuning_code | partial, 2/source_available | LoRAX and Ludwig, maintained by the founders. The fine-tuning platform is closed. | open (question A) | record; product description |
| `aws-neuron` | inference_code | partial, 2/source_available | The kernel driver, the NKI kernel library, vLLM for Neuron and samples. Runtime and Compiler closed. | unchanged | record: source detail, note |
| `public-ai-inference-utility` | inference_code | partial, 2/source_available | The MIT developer portal and gateway, which handles sign-up, keys, billing, rate limits and forwarding. Model serving is not published. | unchanged (server-side service code, not a client) | record: source detail, note |
| `amazon-q-developer` | orchestration_agents | partial, 2/source_available | The Q Developer CLI (MIT and Apache-2.0), whose crates include `agent` and `chat-cli` and whose chat tools read and write files and run commands. Critical security fixes only, and AWS points users to the closed Kiro CLI. IDE plugins and service closed. | **conflict**: stays partial under R-2026-10-08-zc (questions B and C) | record; crates and tools listings and README fetched |
| `claude-agent-sdk` | orchestration_agents | partial, 2/source_available | An MIT Python wrapper. The bundled Claude Code binary that runs the agent is closed. | **conflict**: stays partial under R-2026-10-08-w; the new `closed` text would make it closed | record: source detail, note; R-2026-10-08-w |
| `apify` | search_retrieval | partial, 2/source_available | Crawlee (Apache-2.0), a scraping library for writing Actors. Not in the record: Apify's own Actors, among them Web Scraper and its sibling scrapers (`apify/actor-scraper`) and RAG Web Browser (`apify/actor-rag-web-browser`), all Apache-2.0. Their Store pages say "Maintained by Apify" and build them from those repositories, and RAG Web Browser runs the web search and fetch this category scores. The platform and Actor runtime are closed. | unchanged (Apify's own Actors do part of the product's work) | record; repositories, READMEs and Store pages fetched |
| `context7` | search_retrieval | partial, 2/source_available | The MIT MCP server, CLI and SDK. API backend, parsing and crawling engines private. | **would move to closed, 1** | record: source detail, note |
| `logfire` | telemetry_observability | partial, 2/source_available | The MIT SDK that exports OpenTelemetry data. Platform server and UI closed. | **would move to closed, 1** | record: source detail, note |
| `weave` | telemetry_observability | partial, 2/source_available | The Apache-2.0 SDK and a ClickHouse-backed trace-server library. The HTTP service is in W&B's closed core. | unchanged | record: source detail, note |
| `confer` | ui_api | partial, 2/source_available | The inference proxy and the confidential VM image (no license declared). The client app is private. | unchanged (server-side parts of the service) | record: source detail, note |
| `lumo` | ui_api | partial, 2/source_available | GPLv3 web, iOS and Android clients. Backend, routing and model serving closed. | open (question B) | record: source detail, note |
| `privatemode` | ui_api | partial, 2/source_available | Its trusted computing base, including the attestation agent and proxy, under an audit-only license with MIT subdirectories. | unchanged | record: source detail, note |
| `tinfoil` | ui_api | partial, 2/source_available | The chat app, model router and confidential VM image (AGPL-3.0), and the client SDKs (Apache-2.0). Billing and accounts closed. | unchanged | record: source detail, note |

## Every `closed` record (145)

"Nothing" means the record finds no published source at all. Every row not marked otherwise is
unchanged, and its evidence is the record's `source` detail and note. A row that names an earlier
ruling is unchanged because that ruling settles it.

| Product | Category | Recorded | What is published | Verdict |
|---|---|---|---|---|
| `aembit-iam-for-agentic-ai` | agent_authorization | closed, 1 | Nothing. The gateway ships as a closed VM. | unchanged |
| `amazon-bedrock-agentcore-identity` | agent_authorization | closed, 1 | The AgentCore SDK (Apache-2.0), a client. | unchanged |
| `auth0-for-ai-agents` | agent_authorization | closed, 1 | The Auth0 AI SDKs and framework integrations, clients. | unchanged |
| `microsoft-entra-agent-id` | agent_authorization | closed, 1 | Microsoft.Identity.Web libraries, clients of Entra ID. | unchanged |
| `amazon-bedrock-agentcore-memory` | agent_memory | closed, 1 | The AgentCore SDK, a client. | unchanged |
| `supermemory` | agent_memory | closed, 1 | An MCP server, plugins, framework wrappers and SDKs. The engine is built from a private codebase. | unchanged |
| `vertex-ai-agent-engine-memory-bank` | agent_memory | closed, 1 | ADK and SDK clients. | unchanged |
| `zep` | agent_memory | closed, 1 | SDKs and examples, and Graphiti, "the graph construction framework inside Zep". The Community Edition is no longer maintained and survives at release tags. | open (question A) |
| `arcade` | agent_tools_connectors | closed, 1 | `arcade-mcp`, which "powers the 7,500+ prebuilt tools" on Arcade. The Engine is closed. | unchanged (R-2026-11-12-i) |
| `browserbase` | agent_tools_connectors | closed, 1 | Stagehand, an automation SDK users run against Browserbase's browsers. | unchanged |
| `composio` | agent_tools_connectors | closed, 1 | SDKs, a CLI and provider adapters, clients. Helm self-hosting is an Enterprise arrangement. | unchanged |
| `pipedream` | agent_tools_connectors | closed, 1 | The code for every prebuilt integration component. The runtime is closed. | **would move to partial, 2** |
| `zapier-mcp` | agent_tools_connectors | closed, 1 | Nothing. One hosted endpoint. | unchanged |
| `credo-ai` | assurance_evidence | closed, 1 | Nothing current. The Lens framework is no longer maintained. | open (question C) |
| `ibm-watsonx-governance` | assurance_evidence | closed, 1 | Nothing. | unchanged |
| `amazon-rekognition` | classic_ml_cv | closed, 1 | Nothing. | unchanged |
| `google-cloud-vision` | classic_ml_cv | closed, 1 | Nothing. | unchanged |
| `aihub-korea` | data_hubs | closed, 1 | `aihubshell`, a download client. | unchanged |
| `figshare` | data_hubs | closed, 1 | Nothing. | unchanged |
| `google-dataset-search` | data_hubs | closed, 1 | Nothing. | unchanged |
| `kaggle-datasets` | data_hubs | closed, 1 | The CLI and `kagglehub`, clients. | unchanged |
| `uci-ml-repository` | data_hubs | closed, 1 | `ucimlrepo`, a client, and an issue tracker. | unchanged |
| `datology-ai` | dataset_processing_tools | closed, 1 | Nothing. VPC deployment only. | unchanged |
| `snorkel-flow` | dataset_processing_tools | closed, 1 | Nothing. Installed from a licensed distribution. | unchanged |
| `aws-lambda` | deployment | closed, 1 | Firecracker, "the microVM substrate underneath it". | open (question A) |
| `cloudflare-sandboxes` | deployment | closed, 1 | The Sandbox SDK (Apache-2.0), a client, and workerd. | open (question A) |
| `daytona-sandbox` | deployment | closed, 1 | SDKs and CLI clients. The AGPL server survives only at its last public tag. | unchanged (R-2026-11-08-l) |
| `fly-sprites` | deployment | closed, 1 | Client SDKs. Firecracker is AWS's, not Fly's. | unchanged |
| `google-cloud-run` | deployment | closed, 1 | gVisor, "one of its isolation layers". | open (question A) |
| `modal-sandboxes` | deployment | closed, 1 | Client SDKs. gVisor is Google's, not Modal's. | unchanged |
| `northflank-sandboxes` | deployment | closed, 1 | Nothing. Customer-VPC and on-premises deployment of closed software. Kata Containers and gVisor are third-party. | unchanged |
| `openai-code-interpreter` | deployment | closed, 1 | Nothing. | unchanged |
| `replit-agent-code-execution-api` | deployment | closed, 1 | An archived client. `omegajail` is third-party. | unchanged |
| `spaces` | deployment | closed, 1 | Gradio, an app SDK that runs anywhere. The Spaces host is not published. | unchanged |
| `vercel-sandbox` | deployment | closed, 1 | The SDK and CLI, clients. | unchanged |
| `adobe-pdf-extract` | document_conversion | closed, 1 | Nothing. | unchanged |
| `azure-document-intelligence` | document_conversion | closed, 1 | Nothing. Licensed containers run the closed service on customer hardware. | unchanged (note needs a fix, see below) |
| `google-document-ai` | document_conversion | closed, 1 | Nothing. | unchanged |
| `llama-parse` | document_conversion | closed, 1 | API clients. | unchanged |
| `mathpix` | document_conversion | closed, 1 | Nothing. | unchanged |
| `mistral-ocr` | document_conversion | closed, 1 | Nothing. | unchanged |
| `reducto` | document_conversion | closed, 1 | SDKs, deployment tooling (Terraform installers that pull a private Helm chart), cookbooks and benchmarks. | unchanged; record corrected in this PR |
| `textract` | document_conversion | closed, 1 | Nothing. | unchanged |
| `amazon-bedrock-evaluations` | evaluation_code | closed, 1 | Nothing. AWS's `fmeval` library makes no claim that Bedrock runs it. | unchanged |
| `openai-evals-api-dashboard` | evaluation_code | closed, 1 | Nothing of the service. `openai/evals` is a separate product. | unchanged |
| `scale-evaluation` | evaluation_code | closed, 1 | Nothing. VPC deployment of closed software. | unchanged |
| `vertex-ai-gen-ai-evaluation-service` | evaluation_code | closed, 1 | Nothing. | unchanged |
| `apheris-networks` | federated_learning | closed, 1 | Nothing. Helm chart and images need Apheris-issued credentials. | unchanged |
| `rhino-fcp` | federated_learning | closed, 1 | Nothing. | unchanged |
| `amazon-bedrock-custom-models-fine-tuning` | finetuning_code | closed, 1 | Nothing. | unchanged |
| `anyscale-fine-tuning` | finetuning_code | closed, 1 | Ray Train, which the platform runs. LLaMA-Factory and SkyRL are third-party. | open (question A) |
| `azure-openai-fine-tuning` | finetuning_code | closed, 1 | Nothing. | unchanged |
| `fireworks-fine-tuning` | finetuning_code | closed, 1 | `reward-kit`, not confirmed as part of the product. | unchanged |
| `lamini` | finetuning_code | closed, 1 | A thin API client. | unchanged |
| `mistral-fine-tuning-api` | finetuning_code | closed, 1 | Nothing of the API. `mistral-finetune` is a separate self-hosting product. | unchanged |
| `mosaic-ai-model-training` | finetuning_code | closed, 1 | Nothing. | unchanged |
| `openai-fine-tuning-api` | finetuning_code | closed, 1 | Nothing. | unchanged |
| `snowflake-cortex-fine-tuning` | finetuning_code | closed, 1 | Nothing. | unchanged |
| `tinker` | finetuning_code | closed, 1 | An example cookbook. | unchanged |
| `together-fine-tuning` | finetuning_code | closed, 1 | Nothing. | unchanged |
| `vertex-ai-tuning` | finetuning_code | closed, 1 | Nothing. | unchanged |
| `apple-core-ml-runtime` | inference_code | closed, 1 | Nothing. | unchanged |
| `cerebras-inference` | inference_code | closed, 1 | Nothing. | unchanged |
| `fireworks-inference` | inference_code | closed, 1 | Nothing. | unchanged |
| `google-cloud-tpu-inference` | inference_code | closed, 1 | JetStream, "the open serving frontend". The Pathways runtime is closed. | open (question A, lean unchanged) |
| `groq-inference` | inference_code | closed, 1 | Client SDKs, eval tools and demos. | unchanged |
| `hugging-face-inference-providers` | inference_code | closed, 1 | Client libraries. | unchanged |
| `mistral-studio` | inference_code | closed, 1 | Nothing. Self-hosted deployments are commercial. | unchanged |
| `qualcomm-ai-engine-direct` | inference_code | closed, 1 | `qai-appbuilder`, an API layer over the closed runtime. | unchanged |
| `sambanova-cloud` | inference_code | closed, 1 | Nothing. | unchanged |
| `together-inference-engine` | inference_code | closed, 1 | Research code the record names (FlashAttention, ThunderKittens), published by Dao-AILab and HazyResearch rather than Together. | unchanged (reading 3) |
| `azure-machine-learning-pipelines` | ml_orchestration | closed, 1 | The `azure-ai-ml` SDK, a client. | unchanged |
| `ibm-spectrum-lsf` | ml_orchestration | closed, 1 | API wrappers and integrations. | unchanged |
| `pai-dlc` | ml_orchestration | closed, 1 | Nothing. | unchanged |
| `sagemaker-pipelines` | ml_orchestration | closed, 1 | The SageMaker Python SDK, a client. | unchanged |
| `union` | ml_orchestration | closed, 1 | Flyte, which the product is "built on". | open (question A) |
| `vertex-ai-pipelines` | ml_orchestration | closed, 1 | The KFP and TFX authoring SDKs. Execution is closed. | unchanged |
| `azure-ai-foundry-models` | model_hubs | closed, 1 | Nothing. | unchanged |
| `huggingface-hub-platform` | model_hubs | closed, 1 | Documentation only in the record. Not in the record: the dataset viewer backend (Apache-2.0). The rest of the Hub is closed. | **would move to partial, 2** (reading 2) |
| `kaggle-models` | model_hubs | closed, 1 | The CLI and `kagglehub`, clients. | unchanged |
| `modelscope` | model_hubs | closed, 1 | Client libraries. | unchanged |
| `nvidia-ngc-catalog` | model_hubs | closed, 1 | Nothing. | unchanged |
| `ollama-library` | model_hubs | closed, 1 | Nothing of the registry service. The runner is a separate product. | unchanged |
| `sagemaker-jumpstart` | model_hubs | closed, 1 | Nothing. | unchanged |
| `vertex-ai-model-garden` | model_hubs | closed, 1 | Nothing. | unchanged |
| `antigravity` | orchestration_agents | closed, 1 | Nothing. | unchanged |
| `claude-code` | orchestration_agents | closed, 1 | Plugins, examples and scripts. No runtime source. | unchanged |
| `cursor` | orchestration_agents | closed, 1 | Nothing. | unchanged |
| `devin` | orchestration_agents | closed, 1 | Nothing. | unchanged |
| `github-copilot` | orchestration_agents | closed, 1 | Not in the record: the VS Code extension that runs agent mode (MIT). | open (question B) |
| `lovable` | orchestration_agents | closed, 1 | Nothing of the platform. GPT Engineer is a separate legacy project. | unchanged |
| `replit-agent` | orchestration_agents | closed, 1 | Nothing. | unchanged |
| `v0` | orchestration_agents | closed, 1 | Nothing. | unchanged |
| `windsurf` | orchestration_agents | closed, 1 | Nothing. | unchanged |
| `azure-content-safety` | safeguards | closed, 1 | Nothing. Containers are licensed deployments of the closed service. | unchanged |
| `bedrock-guardrails` | safeguards | closed, 1 | Nothing. | unchanged |
| `lakera-guard` | safeguards | closed, 1 | Nothing. A licensed self-hosted container. | unchanged |
| `openai-moderation` | safeguards | closed, 1 | Nothing. | unchanged |
| `perspective-api` | safeguards | closed, 1 | Nothing. | unchanged |
| `azure-grounding-bing` | search_retrieval | closed, 1 | Nothing. | unchanged |
| `brave-search-api` | search_retrieval | closed, 1 | An MCP client wrapper. | unchanged |
| `exa-search-api` | search_retrieval | closed, 1 | Client SDKs. | unchanged |
| `google-grounding-api` | search_retrieval | closed, 1 | Nothing. | unchanged |
| `google-programmable-search` | search_retrieval | closed, 1 | Nothing. | unchanged |
| `kagi-search-api` | search_retrieval | closed, 1 | Generated API wrappers and an MCP server. | unchanged |
| `linkup` | search_retrieval | closed, 1 | Clients and plugins. Separately, Apache-2.0 SPARSEUP embedding models (see below). | unchanged |
| `openai-web-search` | search_retrieval | closed, 1 | Nothing. | unchanged |
| `parallel-search` | search_retrieval | closed, 1 | MIT client SDKs. | unchanged |
| `perplexity-sonar-api` | search_retrieval | closed, 1 | Nothing. | unchanged |
| `serpapi` | search_retrieval | closed, 1 | MIT client SDKs. | unchanged |
| `serper` | search_retrieval | closed, 1 | Nothing. | unchanged |
| `tavily-search-api` | search_retrieval | closed, 1 | Thin client SDKs. | unchanged |
| `you-com-search-api` | search_retrieval | closed, 1 | Clients, MCP servers and eval harnesses. | unchanged |
| `algolia-ai-search` | storage | closed, 1 | Client and UI libraries (InstantSearch). | unchanged |
| `pinecone` | storage | closed, 1 | Nothing. BYOC runs the closed data plane in the customer's account. | unchanged |
| `arize` | telemetry_observability | closed, 1 | Nothing of AX. Phoenix is a separate product. | unchanged |
| `azure-ai-foundry-observability` | telemetry_observability | closed, 1 | Nothing. | unchanged |
| `braintrust` | telemetry_observability | closed, 1 | Client SDKs. Not in the record: the `autoevals` scorer library (MIT) and the deprecated AI proxy (MIT). Hybrid deployment is Enterprise-only. | open (questions A and C) |
| `confident-ai` | telemetry_observability | closed, 1 | DeepEval, which the platform is layered on. | open (question A) |
| `datadog-llm-observability` | telemetry_observability | closed, 1 | The `ddtrace` client library. | unchanged |
| `dynatrace-ai-observability` | telemetry_observability | closed, 1 | Nothing. | unchanged |
| `galileo` | telemetry_observability | closed, 1 | Separate tools and benchmarks, not the product. | unchanged |
| `langsmith` | telemetry_observability | closed, 1 | Nothing of LangSmith. BYOC and self-hosting are licensed deployments of closed software. | unchanged |
| `new-relic-ai-monitoring` | telemetry_observability | closed, 1 | Nothing. | unchanged |
| `promptlayer` | telemetry_observability | closed, 1 | An Apache-2.0 client library. | unchanged |
| `ragaai-catalyst` | telemetry_observability | closed, 1 | A client SDK that needs platform-issued keys. | unchanged |
| `vertex-ai-model-observability` | telemetry_observability | closed, 1 | Nothing. | unchanged |
| `character-ai` | ui_api | closed, 1 | Nothing. | unchanged |
| `chatgpt` | ui_api | closed, 1 | Nothing. | unchanged |
| `claude-ai` | ui_api | closed, 1 | Nothing. | unchanged |
| `deepseek-chat` | ui_api | closed, 1 | Model weights and the inference building blocks of DeepSeek's online service. Not the chat app. | open (question A) |
| `doubao` | ui_api | closed, 1 | Nothing. | unchanged |
| `duck-ai` | ui_api | closed, 1 | Nothing. | unchanged |
| `gemini` | ui_api | closed, 1 | Nothing. | unchanged |
| `github-copilot-ide` | ui_api | closed, 1 | Not in the record: the Copilot Chat extension for VS Code (MIT). | open (question B) |
| `glean-assistant` | ui_api | closed, 1 | Nothing. | unchanged |
| `glean-workplace-search-ai` | ui_api | closed, 1 | Nothing. | unchanged |
| `grok-app` | ui_api | closed, 1 | Nothing. | unchanged |
| `le-chat` | ui_api | closed, 1 | Nothing of Le Chat. Models and the Vibe CLI are separate. | unchanged |
| `lm-studio` | ui_api | closed, 1 | The CLI and SDKs, and `mlx-engine`, one of its two runtimes. | **would move to partial, 2** |
| `meta-ai` | ui_api | closed, 1 | Nothing. | unchanged |
| `microsoft-copilot` | ui_api | closed, 1 | Nothing. | unchanged |
| `openrouter` | ui_api | closed, 1 | An SDK. | unchanged |
| `perplexity` | ui_api | closed, 1 | Nothing. | unchanged |
| `poe` | ui_api | closed, 1 | Nothing. | unchanged |

## Linkup's SPARSEUP models

Linkup publishes three sparse embedding models on Hugging Face under Apache-2.0:
`Linkup-Platform/linkup-sparseup-embed-v1` (created 2026-09-16), `-v2` (2026-11-18) and
`-v2-pretrain` (2026-11-19), all ungated. The Enterprise page's banner calls SPARSEUP v2
"Linkup's powerful open-source sparse embedding model". None of the three model cards says the
models power Linkup's production search, index or ranking. They describe research releases (the v2
card: "State-of-the-art English Sparse Retrieval Model by Linkup Research") with BEIR results, and the
banner makes no production claim either. Model weights are also not source that implements a
search service. **Verdict: unchanged.** The models could be candidates for the map in their own
right, which is outside this check.

## Found and not changed

- **`azure-document-intelligence`'s note is wrong in the way Reducto's was.** It says the service
  cannot be self-hosted, but Microsoft documents containers that "enable you to run the Document
  Intelligence service in your own environment". The score is unaffected, since the containers run
  closed software under a connected license.
- **Many `closed` notes still argue from self-hosting.** Notes on `together-fine-tuning`,
  `together-inference-engine`, `sambanova-cloud`, `apple-core-ml-runtime` and others give "no
  self-hostable implementation" as the reason. Where they are true they still support the score,
  but they argue from the old definition. Rewording them belongs to `clean-corpus-prose`.
- **`patronus-evaluation-platform` cites a README that no longer resolves.** The record's
  `patronus-py` README URL returns 404 on `main`. The PyPI metadata carries the same description.
- **A Reducto public repository contains an API key.** One of the `reductoai` repositories, a
  workshop demo, publishes what its README calls a temporary API key. It is not cited, quoted or
  reproduced anywhere in this PR.
- **`amazon-q-developer`'s note states the old rule.** It ends "An open client in front of a closed
  service makes the product source-available rather than closed", which the new `closed` text no
  longer supports as a general rule. The record's value rests on R-2026-10-08-zc (see the conflict
  above), so only the sentence is out of date. Rewording it belongs to `clean-corpus-prose`.
- **`reducto`'s adoption note contradicts its openness record.** It says Reducto "publishes no
  countable artifact - no package, repository or registry entry", while the openness record now
  cites 33 public repositories, among them its SDKs. The adoption axis is outside
  this PR.
- **`apify`'s record argues from Crawlee.** Its `source` detail is "Crawlee SDK published, the
  platform that runs Actors is not", and it does not cite Apify's own open Actors, which are what
  keep it `partial` under the new text. Its value does not change, so the evidence is left for the
  category's next refresh.
- **`lumo`'s record does not cite Lumo's desktop app or Lumo Code.** The ProtonLumo organization
  publishes `lumo-desktop` and `lumo-code` (GPL-3.0) beside the iOS and Android apps. Lumo Code is
  "A privacy-first coding agent for your terminal, built on Proton Lumo" that "reads your code,
  edits files and runs commands". If it is read as part of Lumo it would bear on question B, and if
  it is read as a separate project it is question A's shape.

## Evidence fetched

All fetched 2026-12-13. `api.github.com` bodies came through the Actions route.

| URL | Status | content_sha256 | What it settled |
|---|---|---|---|
| `https://api.github.com/orgs/reductoai/repos?per_page=100` | 200 | `fcbdc63a4868d143f1f334deae1285c236c317e038d85b570ffab8493fdc484b` | `reducto`: 33 repositories, none the parsing engine |
| `https://raw.githubusercontent.com/reductoai/reducto-onprem-infra/main/README.md` | 200 | `b9aea3bbdbdc84adae34cd89ddd8539385b413b610bb79044c5f80a435febed8` | `reducto`: Terraform installer pulling a Helm chart from a registry that needs a login |
| `https://raw.githubusercontent.com/reductoai/reducto-onprem-azure/main/README.md` | 200 | `f0fee27f8f9337a43bfe7a6ce35684c966e04bc3c619adee43e798708da7826d` | `reducto`: the same on Azure |
| `https://raw.githubusercontent.com/reductoai/reducto-onprem-gcp/main/README.md` | 200 | `ba08af3f452e5f7c9f9cb7d16aa88c7e3d8fb869ed20eb8bf0a12299e6df4309` | `reducto`: the same on Google Cloud |
| `https://docs.reducto.ai/enterprise/enterprise-readiness/index.md` | 200 | `94fb3be04526d9da56cf0a3913e6e6a998db8cf0a5429ea6e68d4bae61dcb70a` | `reducto`: VPC and on-premises deployment for Enterprise customers |
| `https://docs.reducto.ai/onprem/enterprise_deployment_options` | 200 | `90227c2675a8b0f012a0efbd88b6ffdeac9a7b797cc8228cd01f01e65a14912c` | `reducto`: on-premises documentation is restricted to deployed customers |
| `https://reducto.ai/pricing` | 200 | `1e770581eba75364a88e9a2de6b8497ad9f4b39088b0f5423b15a3e4b09e617f` | `reducto`: paid service, Enterprise plan with on-premises deployment |
| `https://raw.githubusercontent.com/PipedreamHQ/pipedream/master/README.md` | 200 | `0f45acae13c2d06b064b51cf35232d39c05af0bb72276ae6b94e0a2f8a58af4d` | `pipedream` |
| `https://api.github.com/orgs/lmstudio-ai/repos?per_page=100` | 200 | `6002b94e6207687dd213c9ea96e3572cf25521369ba8256237e072fc63bc7fea` | `lm-studio` |
| `https://raw.githubusercontent.com/microsoft/vscode-copilot-chat/main/README.md` | 200 | `c33813a0bb4e7ad1f109c2956d90687d73376c938ecb98b187d5346682fa8601` | `github-copilot`, `github-copilot-ide`: agents that edit files and run commands locally in VS Code |
| `https://raw.githubusercontent.com/getzep/graphiti/main/README.md` | 200 | `c6d93e6dc509113f07deafd10eb03bf4ea7aa61075c7cdb67a41054b82bcde71` | `zep` |
| `https://raw.githubusercontent.com/ArcadeAI/arcade-mcp/main/README.md` | 200 | `ebc9d7584538ed6c8877a86fc476229ebce73eb396de76d8bd45df179b6bfa01` | `arcade` |
| `https://raw.githubusercontent.com/deepseek-ai/open-infra-index/main/README.md` | 200 | `24b66fde3db4377519a6315e187776ea714f00a2d96d1506a81251ecc2bfd76c` | `deepseek-chat` |
| `https://raw.githubusercontent.com/credo-ai/credoai_lens/main/README.md` | 200 | `7b1f38e542c3dde65b26c95a7beff16e63136bf7b26283d02bb4de8295677b6f` | `credo-ai` |
| `https://raw.githubusercontent.com/aws/fmeval/main/README.md` | 200 | `01896f7e7d31332efdcabe3ac54042660b76e52939bef85998c13413a48d830b` | `amazon-bedrock-evaluations` |
| `https://pypi.org/pypi/patronus/json` | 200 | `ed2b43e63073a715c472581ad33eab54068f57d71eefb7890ffe84ba3bf8d5d3` | `patronus-evaluation-platform` |
| `https://api.github.com/repos/aws/amazon-q-developer-cli/contents/crates` | 200 | `622532ca260eced428f95a93b2b26843ae2c77655d20b3df9d7bdf0427cdd139` | `amazon-q-developer` |
| `https://raw.githubusercontent.com/aws/amazon-q-developer-cli/main/README.md` | 200 | `c7ea66adfb406877d512ad4c9a63c887f77e38239e9b29675fef64df40475b08` | `amazon-q-developer`: maintenance only, succeeded by the closed Kiro CLI |
| `https://api.github.com/repos/awslabs/open-data-registry/contents/` | 200 | `165dac45bcc00cc4d22d6ded0b8f849168f05edff09001138c3c6b9d907f7ee0` | `registry-of-open-data-on-aws` |
| `https://raw.githubusercontent.com/awslabs/open-data-registry/main/README.md` | 200 | `6c3d3888cf6f3fdb10182292206e7dbaf8b8876d6e0f88f79d1994019c77abf7` | `registry-of-open-data-on-aws` |
| `https://api.github.com/repos/cloudflare/sandbox-sdk/contents/packages` | 200 | `92ff727c484836d9741b9ff1833ace87e2c30ebaff8c5e1a52e2f2703c68618d` | `cloudflare-sandboxes` |
| `https://data.jsdelivr.com/v1/packages/npm/@cloudflare/sandbox@1.0.3?structure=flat` | 200 | `cb456f40fdd112d93710a98094f85853446c7cb5f64682950131ffc94a5af9e2` | `cloudflare-sandboxes`: the npm package is client-side helpers |
| `https://cdn.jsdelivr.net/npm/@cloudflare/sandbox@1.0.3/README.md` | 200 | `37eeff1e170348ea8e9718182af88b2cb1c37bb0583bdd4144e02cd1c762c225` | `cloudflare-sandboxes` |
| `https://huggingface.co/api/models/Linkup-Platform/linkup-sparseup-embed-v1` | 200 | `269a6f9fe4ba561ec8753f851151cb3463639525cbdd6cbd4c59dbe095734009` | `linkup` |
| `https://huggingface.co/api/models/Linkup-Platform/linkup-sparseup-embed-v2` | 200 | `265592e4060067884464190c7a47a258a03d4759ee83616f483a88a78ddec89c` | `linkup` |
| `https://huggingface.co/api/models/Linkup-Platform/linkup-sparseup-embed-v2-pretrain` | 200 | `ddedcbefb6c7bf9a0c85ae71cf2bf82d637e068a1766ccfe1ec21dcd9c8da22d` | `linkup` |
| `https://huggingface.co/Linkup-Platform/linkup-sparseup-embed-v1/raw/main/README.md` | 200 | `88fdf044d5540038ec15183ddf6e8b7cbccab6147c95c9ae0b3654d6d4799b80` | `linkup` |
| `https://huggingface.co/Linkup-Platform/linkup-sparseup-embed-v2/raw/main/README.md` | 200 | `36bf9b12cb6485d632c198d66c26124249a63236a564c14025af3e19d1820a9d` | `linkup` |
| `https://huggingface.co/Linkup-Platform/linkup-sparseup-embed-v2-pretrain/raw/main/README.md` | 200 | `cd900c3258b0ff7ff506b1b7a960843bd8196f67b3d84120bb100bf57f141a9b` | `linkup` |
| `https://www.linkup.so/product/enterprise` | 200 | `7876f9f71bda3304d39df59b32daea0e3126e0b7774444936232438b168824e9` | `linkup`: the SPARSEUP banner |
| `https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/containers/install-run` | 200 | `85ad0182858d260eefcaebc97c7bc0cd723cdee1666a1c878dae519af3aa9f22` | `azure-document-intelligence` |
| `https://raw.githubusercontent.com/getzep/zep/v1.0.2/README.md` | 200 | `67ef30900b5e6f6116c2fb8bdfbd353af486d5f812e0917bfa1bbc68953bb05a` | `zep`: the Community Edition at its last tag |
| `https://api.github.com/repos/getzep/zep/tags?per_page=100` | 200 | `cbe40f30b27904f2fef83282a6e3466f6b6aadf25b905ed83244a7c2bf45e03a` | `zep`: release tags still published |
| `https://api.github.com/repos/getzep/zep/contents/` | 200 | `f57d9611c8570b733458e29f36ff102d474e1c91e8b9d43862b5b81d90bf7a76` | `zep`: the default branch holds examples, integrations and benchmarks |
| `https://raw.githubusercontent.com/lm-sys/FastChat/main/README.md` | 200 | `fba2bace33da09a922bfb8f2f49463f958c7cecfdb77a98a07c04e758a09b694` | `chatbot-arena`: "Currently, Chatbot Arena is powered by FastChat" |
| `https://api.github.com/repos/aws/amazon-q-developer-cli/contents/crates/chat-cli/src/cli/chat/tools` | 200 | `5540d36d47770b8a6fbcf86dfdbac00409223a98719c26326be8dbb9449d2220` | `amazon-q-developer`: the CLI agent's tools (`fs_read`, `fs_write`, `execute`, `use_aws`) |
| `https://api.github.com/repos/apify/actor-scraper` | 200 | `0442e4f80650aefe6b0f9d35d038e66914b4349c4132ce2ca24ea66551760942` | `apify`: "House of Apify Scrapers", Apache-2.0 |
| `https://api.github.com/repos/apify/actor-scraper/contents/` | 200 | `fcd6cdad3e1f64a7adf3594e54c0411b03c1c5a5cad0f2b46aeb8ff0b1bb2f60` | `apify` |
| `https://raw.githubusercontent.com/apify/actor-scraper/master/LICENSE.md` | 200 | `759ff25b4441926049a9ac5c72b9717263bff3e8bb8efb1a8de540c136fea4aa` | `apify`: Apache License 2.0 |
| `https://raw.githubusercontent.com/apify/actor-scraper/master/packages/actor-scraper/web-scraper/README.md` | 200 | `09b059d303d1b08c473c6230e615b2f278eaf27a06ed4fe060300dc74fb71d1e` | `apify`: Web Scraper "Runs entirely on the Apify platform" |
| `https://api.github.com/repos/apify/actor-rag-web-browser` | 200 | `5405b85c8773a1206ad930f03dc6e6ef3a8dcce273e66da101e559da45e43bf2` | `apify`: RAG Web Browser, Apache-2.0 |
| `https://raw.githubusercontent.com/apify/actor-rag-web-browser/master/actors/apify_rag-web-browser/README.md` | 200 | `4070a51242105f8d8583f233a5384c1cbf05870968714e27d2f558e1c7d7f2b6` | `apify`: it queries Google Search, crawls the top results and returns Markdown |
| `https://apify.com/apify/rag-web-browser` | 200 | `b28c05a6039fb0f4489cafee08716dd29283d002c62a81ef3674ad8e12db6018` | `apify`: "Maintained by Apify", built from the GitHub repository |
| `https://apify.com/apify/web-scraper` | 200 | `ecd9889a8c6fa573120f3f916f2032bc27bea88e8f3b41551d1e6dd7b6c4e206` | `apify`: "Maintained by Apify", built from the GitHub repository |
| `https://api.github.com/orgs/apify/repos?per_page=100&sort=pushed` | 200 | `bbcaf72cf30443ef701fe6d2b8b5a3caaabc3f5c9d19953de7f7a213389f7f39` | `apify` |
| `https://api.github.com/repos/huggingface/dataset-viewer` | 200 | `0d31cd1c362d52881989a6272f9892e81566d9080f6c25db3eae918dce149efa` | `huggingface-hub-platform`: Apache-2.0 |
| `https://raw.githubusercontent.com/huggingface/dataset-viewer/main/README.md` | 200 | `5bfa98facbc7785a6f5788290b881501f4e3221b0006c1e76f03d7000aaa79bf` | `huggingface-hub-platform`: the backend for every dataset page; the rest of the Hub is not open source |
| `https://api.github.com/search/repositories?q=org:huggingface+inference&per_page=100` | 200 | `5b0d9b8dde7825684ebbf0364eb2c90d8348ae133fffc3a48611af89e756999a` | `hugging-face-inference-providers`: no published router |
| `https://raw.githubusercontent.com/huggingface/responses.js/main/README.md` | 200 | `e0d9c7aa0f2175bbd3d8daf1ee9c06bad6e8b02ec17ca62da7bdb2021c1d70c7` | `hugging-face-inference-providers`: a translation-layer server, not claimed as the router |
| `https://api.github.com/orgs/braintrustdata/repos?per_page=100` | 200 | `c93f37c807da20861e5556c4900202bd40e8636dd20a65953965493f2388ed8f` | `braintrust`: page 1 of the listing, 100 repositories, no gateway repository (`gateway-demo` runs evals through the hosted gateway) |
| `https://api.github.com/orgs/braintrustdata/repos?per_page=100&page=2` | 200 | `4a813233a794b7763a5c279ef4a2f1637e64a6b4de0917d21c67bd4bc96a0ee8` | `braintrust`: page 2, the last 11 repositories (plugins, CI actions, an eval library), no gateway repository |
| `https://raw.githubusercontent.com/braintrustdata/gateway-demo/main/README.md` | 200 | `bef0a5a5a6df17400aca7bf7510a9b0bb2417e309db75f7e9911e7dda779f9db` | `braintrust`: `gateway-demo` is a "Small demo that runs Braintrust evals against multiple models through the Braintrust Gateway", a client |
| `https://api.github.com/repos/braintrustdata/braintrust-proxy` | 200 | `b7a90c93cda707bc348c65f94dd3297b435897b01e2289f1204ef949b734bfb2` | `braintrust`: the proxy, MIT |
| `https://raw.githubusercontent.com/braintrustdata/braintrust-proxy/main/README.md` | 200 | `bca4914df0782ff6e471820d733f5ff524aa9f4384a4ec2b01a7f9f85b19120a` | `braintrust`: "the underlying implementation" |
| `https://docs.braintrust.dev/deploy/ai-proxy` | 200 | `6abde34f0f001b56e8ed3e8f224153da0e9a70f2f1860d0a221662a93bd03da5` | `braintrust`: the proxy is deprecated and hosted traffic routes to the gateway |
| `https://docs.braintrust.dev/deploy/gateway` | 200 | `728ed6a6ba91e5cb3266ebef3fc1174d3f271ece9f286ae7a184109a56677969` | `braintrust`: the gateway, with no open-source claim |
| `https://api.github.com/repos/braintrustdata/autoevals` | 200 | `3661efe795cf064c041d6b911d3cd7306723b9189c39bdf2f1ac8b3e97c7e423` | `braintrust`: `autoevals`, MIT |
| `https://raw.githubusercontent.com/braintrustdata/autoevals/main/README.md` | 200 | `290c392cb10ddd2a6ed978930960c8c245f8344d414a0192fbccbc5ddc96e56d` | `braintrust`: developed by Braintrust, usable without it |
| `https://docs.braintrust.dev/evaluate/autoevals` | 200 | `4220c71063d21531b0e1d9fd95b4c4ce71f68951570f00a953bb823680ae504e` | `braintrust`: the scorers run in the UI and online scoring |
| `https://api.github.com/repos/Dao-AILab/flash-attention` | 200 | `1ab8391ff5d0063919191a46e115780dd4ee426cf08a61bf33134454402c218e` | `together-inference-engine`: a Dao-AILab project |
| `https://api.github.com/repos/HazyResearch/ThunderKittens` | 200 | `846d1e25444e12d1b06166ae780e804df334e6753f09924a39a565ed9de562fd` | `together-inference-engine`: a HazyResearch project |
| `https://api.github.com/orgs/perplexityai/repos?per_page=100` | 200 | `9d618a80bf25eb666e36fd6402f608de6e1c26497cac74d5c9cee5e42036b1c0` | `perplexity`, `perplexity-sonar-api` |
| `https://raw.githubusercontent.com/perplexityai/pplx-garden/main/README.md` | 200 | `8e116b239b9871e4d22e51d0c9621f24309f69e32723ea2f090b4f5b5be9afc9` | `perplexity`: `pplx-garden`, with no production claim |
| `https://arxiv.org/abs/2510.27656` | 200 | `52c6d2f223c605b1de8d5b0150f5a06546fae5c50c42712dfc446795ea466ee7` | `perplexity`: "three production systems", no product named |
| `https://api.github.com/orgs/Kaggle/repos?per_page=100` | 200 | `0ecf857b6251e6e8f68a3680cfe340428993f9fb8df1825999f1dcd36a3d1630` | `kaggle-datasets`, `kaggle-models` |
| `https://api.github.com/orgs/modelscope/repos?per_page=100` | 200 | `6002cc13b6faaea017c49b9472ffb1b423d3361d53dab831644469d72655bd7f` | `modelscope` |
| `https://api.github.com/orgs/groq/repos?per_page=100` | 200 | `9827fe82d2d8337728277aa8cd7972cf8775e6ba1558e3c1ad984950647b5ebd` | `groq-inference` |
| `https://api.github.com/search/repositories?q=agentcore+org:aws+org:awslabs&per_page=100` | 200 | `878bd0f128a9d49614128898c44e4501baed07dc6a25952b884eb908d1ee1f86` | `amazon-bedrock-agentcore-identity`, `amazon-bedrock-agentcore-memory` |
| `https://api.github.com/search/repositories?q=org:auth0+ai&per_page=100` | 200 | `0091af8fed5c38e5716767dd97ac1f897daccc15372e613fcc49ec7149be96cf` | `auth0-for-ai-agents` |
| `https://api.github.com/search/repositories?q=org:DataDog+llm&per_page=100` | 200 | `72f31798a283bcbfaec96dd7f224dc26993778e56d2469b97df8a1dcfb43b197` | `datadog-llm-observability` |
| `https://api.github.com/orgs/ProtonLumo/repos?per_page=100` | 200 | `adb23d39b6f419b62d4f719491706e06d3799affe4ac14f532510d26ec6edf80` | `lumo`: four GPL-3.0 apps |
| `https://raw.githubusercontent.com/ProtonLumo/lumo-code/main/README.md` | 200 | `cd3aa5d8b20dcda0e81166705cfee2cbfca5c02d86c72faa1487ebc5d029af4f` | `lumo`: Lumo Code |
| `https://api.github.com/repos/reductoai/reducto-local-playground/contents/` | 200 | `6bbbbe7b4ba1bbd9e0cfc9a8f255d72b94fe29aebb834bceb5d404a1c83c70de` | `reducto`: a local UI, not the engine |
| `https://api.github.com/repos/reductoai/data-outpost/contents/` | 200 | `24741bdfdc94255c2467ac628303b431e287b5b16cb893ec96df2c54c6ef2c06` | `reducto`: a static site |
| `https://api.github.com/repos/reductoai/remembrall/contents/` | 200 | `58f7d3d6755ba902e81012c117a44cc4fefdac41ea992ced3cbb516aced9883f` | `reducto`: a Next.js app |
| `https://api.github.com/repos/reductoai/jean-wiki/contents/` | 200 | `271d9e0adcbb081662fca6f4c7efcc07ee6bc9fbf611cce8c70bf4d7e5e001d2` | `reducto`: a wiki |
| `https://api.github.com/repos/reductoai/eotrs/contents/` | 200 | `cecb6d6533fc7526ac67d313a0717fbad9ed1c5ec4b80c15049a5cd32378d32a` | `reducto`: an EOT font library port |
| `https://api.github.com/repos/reductoai/rd-tablebench/contents/` | 200 | `cff47004058f59ae44db38999d9f5788d8c59e74ff88fdec464bd1905b063f40` | `reducto`: a table-parsing benchmark |
| `https://raw.githubusercontent.com/ProtonLumo/lumo-desktop/HEAD/README.md` | 200 | `5cfc3e8b0c346fa581b15620ed4a2e8bb68ceab1dad80335b4a581f846ef3cce` | `lumo`: Lumo Desktop's connectors read and edit local files, run shell commands and call MCP servers, behind an approval gate (the `main` path answers 404) |
| `https://raw.githubusercontent.com/ProtonLumo/lumo-desktop/HEAD/LICENSE` | 200 | `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986` | `lumo`: GPL-3.0 |
| `https://api.github.com/repos/ProtonLumo/lumo-desktop` | 200 | `430792de7f883b67bc195f22f9990833e5bf53e1e54783334e03185b7e24e12d` | `lumo`: GPL-3.0, default branch `master`, last pushed 2026-12-11 |
| `https://api.github.com/orgs/ProtonLumo/repos?per_page=100` | 200 | `fc619a1b9a4ffd2e78bfed386e40ab5d5799e0ddd9c3ff29e7601b73d13688ec` | `lumo`: five repositories, lumo-desktop among them (a second read, after the one above) |
| `https://github.com/ProtonLumo/ios-lumo` | 200 | `d4f093005ad0640a4303969d86b4aa0e6f88ce55791a0c3a6d5a290ba12b576f` | `lumo`: the iOS app is a SwiftUI shell around a WKWebView of the hosted app |
| VS Code docs page `agents/run/agent-harnesses.md` on `code.visualstudio.com` (full URL on the score record) | 200 | `4acbab4c83d17182fd1126822c3e12b43fd2d66059418458c1f869528abb561e` | `github-copilot`, `github-copilot-ide`: the Local harness is deprecated, hidden by default and outside the Agents window, and the Copilot harness is the default |
| VS Code docs page `agents/run/move-to-copilot.md` on `code.visualstudio.com` (full URL on the score record) | 200 | `4fbd5397972111d2ffd9dda251c3f36767256b595c5f5a4702d97016b9345484` | `github-copilot`: Local is "the legacy, editor-specific implementation", and the Copilot harness uses the Copilot SDK |
| `https://raw.githubusercontent.com/github/copilot-sdk/main/README.md` | 200 | `6078f988c374e630058c977fea9c2f3f5211b18f415dd570c72bddce757023e5` | `github-copilot`, `github-copilot-ide`: the SDK "exposes the same engine behind Copilot CLI" |
| `https://raw.githubusercontent.com/github/copilot-cli/main/LICENSE.md` | 200 | `c694e2d9b3f3bb40704ca9bdc823dc90269999ab4c013dfd8a52c407046074b4` | `github-copilot`, `github-copilot-ide`: the Copilot CLI license allows only unmodified use |
| `https://raw.githubusercontent.com/microsoft/vscode/main/extensions/copilot/README.md` | 200 | `22ca16e0ad05ca2adb7cba68db341db0d32266c475274a10133565200b2da764` | `github-copilot-ide`: the extension, inside the VS Code repository, offers inline suggestions, next edit suggestions, inline chat and agents |
| `https://raw.githubusercontent.com/microsoft/vscode/main/extensions/copilot/package.json` | 200 | `880b3c5c14d16b0017c18ef56bbb893720ca027e8c620aed7976994dd6ebd8b2` | `github-copilot-ide`: the manifest declares the completion and next-edit settings |
| `https://code.visualstudio.com/blogs/2025/11/04/openSourceAIEditorSecondMilestone` | 200 | `9d13d746b66a5c98b8c566edb1c478f5c80d2df022eea94afc2114843ef6a806` | `github-copilot-ide`: "inline suggestions are now open source", served from Copilot Chat |
| `https://github.com/features/copilot` | 200 | `2af752b3b98c9dcf5ff8c2fa1773ad2461a1982e7fb95b54607959dce3f628b3` | `github-copilot`, `github-copilot-ide`: plans and pricing, nothing about a source release, the license or self-hosting |
| `https://docs.patronus.ai/docs` | 200 | `0a5ac84c34c6a3730c4165865edb51120ada9cb5405b94640d2fd43b5d79dc71` | `patronus-evaluation-platform`: the platform is retired, and Lynx is "An open-source model for detecting hallucinations" |
| `https://api.github.com/orgs/patronus-ai/repos?per_page=100` | 200 | `35d3003b916c1ea5a7ee2ea3931c2f3e49a2d268d600f4dd6ab17b298ad2a49c` | `patronus-evaluation-platform`: 11 repositories, Lynx-hallucination-detection and glider among them, patronus-py not |
| `https://github.com/patronus-ai/patronus-py` | 404 | `ae4bf408d08cf1ac1f0eebc2d2e1c35ac4666640d5e894c9f36fb4b9fc719aeb` | `patronus-evaluation-platform`: the SDK repository is not public |
| `https://api.github.com/repos/patronus-ai/patronus-py` | 404 | `a298fd3d1a255b0eb21a952212460852e05ba9721d3445fb42d7ad054d88f94a` | `patronus-evaluation-platform`: the same |
| `https://huggingface.co/api/models/PatronusAI/Llama-3-Patronus-Lynx-8B-Instruct` | 200 | `da16a4e9dd98d51dfe39a4eeff7c97338a99339f5199a216938777bc33bf8a87` | `patronus-evaluation-platform`: public, ungated, cc-by-nc-4.0 |
| `https://huggingface.co/api/models/PatronusAI/Llama-3-Patronus-Lynx-70B-Instruct` | 200 | `14af4421b20ae1a1239814d28c96fc3891cf9bee82a0ba2100be99704dc137a3` | `patronus-evaluation-platform`: public, ungated, cc-by-nc-4.0 |
| `https://huggingface.co/api/models/PatronusAI/glider` | 200 | `e5601f4e5423c91590f9736e269871fb6ff89aaf02bc8080ba0878cbf089b8e7` | `patronus-evaluation-platform`: public, ungated, cc-by-nc-4.0 |
| `https://api.github.com/repos/predibase/lorax` | 404 | `a298fd3d1a255b0eb21a952212460852e05ba9721d3445fb42d7ad054d88f94a` | `predibase`: LoRAX is gone |
| `https://github.com/predibase/lorax` | 404 | `4dcb8214e923d69a8678d9ed172dd02b54c0d8bd9c713d206227127514aa290c` | `predibase`: the same |
| `https://raw.githubusercontent.com/predibase/lorax/main/LICENSE` | 404 | `d5558cd419c8d46bdc958064cb97f963d1ea793866414c025906ec15033512ed` | `predibase`: the same |
| `https://raw.githubusercontent.com/predibase/lorax/main/README.md` | 404 | `d5558cd419c8d46bdc958064cb97f963d1ea793866414c025906ec15033512ed` | `predibase`: the same |
| `https://api.github.com/orgs/predibase/repos?per_page=100` | 200 | `18439096b69a4a7edb6bef8f90b13981ba29e47212e3e4c6eab9def0c1ceeb0b` | `predibase`: 18 repositories, neither the platform nor LoRAX among them |
| `https://aws.amazon.com/q/developer/` | 200 | `25cba64a5501be42068e0c1ea3758d14a298b53cfb74f2a7ea355d66d5767c08` | `amazon-q-developer`: end of support for the IDE plugins on April 30, 2027 |

## Maintainer decisions, 2026-12-13

The maintainer decided both conflicts and all three questions in a session on 2026-12-13, and
approved applying the resulting moves subject to fresh product-level verification and review, with
any category-stage move escalated. The rulings are in `docs/rulings/log.yaml`,
`docs/reference/openness.md` states the rules, and
[#1207](https://github.com/currentai-org/os-ai-map/pull/1207) applied the moves.

| Ruling | Decides | In the maintainer's words |
|---|---|---|
| R-2026-12-13-d | `claude-agent-sdk`. Replaces R-2026-10-08-w, whose other two clauses it restates, and R-2026-10-09-n, which named the SDK as a case for `partial` and whose DDGS ruling it restates. | "Override the earlier partial-source ruling; classify as closed because the SDK wraps the proprietary agent." |
| R-2026-12-13-e | `amazon-q-developer`. Replaces R-2026-10-08-zc, whose Azure and Meta AI clauses it restates. | "Classify the current product as closed; the superseded open CLI no longer governs." |
| R-2026-12-13-f | Question A | "Do not count them toward the hosting product's openness merely because that product uses them." |
| R-2026-12-13-g | Question B | "Count substantive functionality, such as local agent execution, but not thin remote-service interfaces." |
| R-2026-12-13-h | Question C | "Count it only with credible evidence that it still implements the current product." |

Each move below was re-read against the product's own sources, fetched on 2026-12-13. The score
records carry those sources and their digests.

| Product | Category | Move | Decided by |
|---|---|---|---|
| `webcontainers` | deployment | 2/source_available → 1/closed | R-2026-12-13-c |
| `patronus-evaluation-platform` | evaluation_code | 2/source_available → 1/closed | R-2026-12-13-c |
| `context7` | search_retrieval | 2/source_available → 1/closed | R-2026-12-13-c |
| `logfire` | telemetry_observability | 2/source_available → 1/closed | R-2026-12-13-c |
| `claude-agent-sdk` | orchestration_agents | 2/source_available → 1/closed | R-2026-12-13-d |
| `amazon-q-developer` | orchestration_agents | 2/source_available → 1/closed | R-2026-12-13-e |
| `predibase` | finetuning_code | 2/source_available → 1/closed | R-2026-12-13-f |
| `pipedream` | agent_tools_connectors | 1/closed → 2/source_available | R-2026-12-13-c |
| `lm-studio` | ui_api | 1/closed → 2/source_available | R-2026-12-13-c |
| `huggingface-hub-platform` | model_hubs | 1/closed → 2/source_available | R-2026-12-13-c |
| `github-copilot-ide` | ui_api | 1/closed → 2/source_available | R-2026-12-13-g |

No category's stage or gap set moved. The `amazon-q-developer` note listed under "Found and not
changed" is rewritten with its move.

`github-copilot-ide` rests on what the MIT VS Code extension implements today: inline suggestions,
next edit suggestions, inline chat and chat. VS Code's post on the second milestone says "inline
suggestions are now open source", served from Copilot Chat. It does not rest on the extension's
Local agent harness, which is deprecated and hidden unless experimental settings turn it on.

**Not moved: `github-copilot`.** The record scores Copilot's agent work, and the open code does not
credibly implement the current agent. VS Code's harness guide says to "Start with the Copilot
harness". The Local harness in the MIT extension is "Available only while you migrate to the
Copilot harness", needs experimental settings to be visible, "is not available in the Agents
window", and stops when its editor window closes. Cloud sessions run "the Copilot runtime". The
migration guide calls Local "the legacy, editor-specific implementation" and says "The Copilot
harness uses the Copilot SDK", which "exposes the same engine behind Copilot CLI". The Copilot CLI
license allows redistribution only "in unmodified form". Under R-2026-12-13-h the record stays
1/closed. Its hold in `sources/verification_queue.yaml` now
says what still blocks a date.

**`lumo` stays 2/source_available, on new grounds.** Question B listed it as a thin interface,
from the record's reading of the iOS app. The fresh read found more. `lumo-desktop` (GPL-3.0, last
pushed 2026-12-11) "gives it access to your computer and your tools": its connectors "let Lumo read
and edit local files, run shell commands, and use Proton Mail, Luminance, and any MCP server",
through a Rust core that holds the "tool registry, connectors, keychain, approval gate". That is
substantive functionality under R-2026-12-13-g. The record's source detail and note now rest on
Lumo Desktop, which `lumo` declares as an artifact, the iOS app no longer establishes `source`, and
the axis is dated 2026-12-13.

Left for a later pass:

- **`github-copilot-ide`'s license and self-hosting citation is stale.** It cites
  github.com/features/copilot from 2026-08-13 for closed source, the license and no self-hosting,
  and the page says nothing about any of them today. The axis stays held and undated.
- **`chatbot-arena` (question C).** FastChat's README still says the Arena is powered by it, but it
  has had no release since February 2024 and the record's own note says it is not the pipeline
  that runs the platform today. Under R-2026-12-13-h that points to `closed`. It was not among the
  approved moves and needs its own product-level read.
- **`braintrust` (question C).** The AI proxy is deprecated, but its repository was pushed on
  2026-12-13 and Braintrust still serves temporary credentials from the standalone proxy. It stays
  `closed` until someone reads whether that is credible evidence the proxy still implements the
  product.
- **`patronus-evaluation-platform` is retired.** docs.patronus.ai reads "This documentation is
  retired" and says the evaluation API, SDKs and evaluators "are all retired". The record still
  describes a live platform in its description and components. Retiring the record is a separate
  change, and the openness hold waits on it.
- **LoRAX is gone.** `predibase/lorax` answers 404 on the API, the repository page and its raw
  LICENSE and README, and is not in the organization's listing. The `predibase` license detail,
  OSS-components context, note and LoRAX citation still describe it as live, and so does the
  `lorax` row in `sources/registry/inference_code.yaml`. The `predibase` openness hold names this
  as what blocks a date.
- **Amazon Q Developer's IDE plugins lose support on April 30, 2027**, by AWS's own notice on the
  product page.
