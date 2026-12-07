Workflow: Design-system maintainers reproduce accessibility reports in a browser, inspect the affected markup, review a small fix, and recheck the behavior manually.<br>
Input: A plain-language issue report and a pinned historical or imported static HTML excerpt.<br>
Action: Landmark reproduces the issue in Chromium, uses Superlinked SIE to rank repair playbooks and to retrieve the closest upstream fix from 290 merged Bootstrap accessibility pull requests, and prepares an exact HTML diff for approval.<br>
Proof: After approval, fresh Chromium checks the repair and neighboring behavior. Landmark exports the verified HTML and a JSON record with the checks and timestamped tool actions. On 67 real Bootstrap issues, SIE retrieval finds the pull request that fixed the issue at rank 1 in 68.7% of cases self-hosted and 70.1% on SIE Serverless, against 56.7% for BM25.

# Landmark

An accessibility repair workbench for Infer-a-Thon Track 2. The three demos reproduce merged Bootstrap issues in isolated pre-fix excerpts. A fourth case contains two unnamed toolbar buttons with unknown actions. Landmark identifies the missing names and abstains. [Case provenance](cases/NOTICE.md)

[Watch the narrated demo](submission/demo.mp4) · [Read the five-slide pitch](submission/landmark-pitch.pdf) · [Inspect a live proof](submission/evidence/live-runs.json)

![Landmark showing the checkout case and its markup map](submission/evidence/workbench.png)

## How Landmark uses SIE

SIE makes two decisions in every run. Both are shown in the workbench and saved in the exported run record. SIE Serverless does not host the two self-hosted models, so each mode uses models that are available to it. Each choice is backed by the measurements below.

| Step | What it decides | Self-hosted SIE | SIE Serverless |
| --- | --- | --- | --- |
| Pick the repair playbook | Which of four repair playbooks fits the report. A repair is proposed only when the top playbook matches the defect Chromium reproduced and the source pattern. Otherwise Landmark abstains. | `/v1/rerank` · `cross-encoder/ms-marco-MiniLM-L-6-v2` | `/v1/score` · `Qwen/Qwen3-Reranker-0.6B` |
| Find upstream precedents | Which of 290 merged twbs/bootstrap accessibility pull requests are closest to the report. The reviewer sees the upstream fix to compare against before approving. | `/v1/encode` · `ibm-granite/granite-embedding-english-r2` | `/v1/encode` · `Snowflake/snowflake-arctic-embed-l-v2.0`, then `/v1/score` · `Qwen/Qwen3-Reranker-0.6B` on the top 20 |

**Deployment and API keys.** The self-hosted SIE server needs no API key. Landmark uses SIE Serverless only when `SIE_API_KEY` is set and `LANDMARK_SIE_URL` is not.

| Mode | Configuration | Key |
| --- | --- | --- |
| Self-hosted (open-source `sie-server` on loopback) | `LANDMARK_SIE_URL=http://127.0.0.1:8080` | None |
| SIE Serverless | `SIE_API_KEY=…` from [console.superlinked.com](https://console.superlinked.com) | Bearer token, sent only to `https://api.superlinked.com`. Never logged or written to run records. |
| Offline replay | Neither set | None. Genuine SIE responses replay only for exact recorded inputs. |

Both live modes were run end to end on December 7. In each, the three repairs were approved and passed fresh Chromium verification, and the ambiguous case abstained. [Self-hosted receipts](submission/evidence/live-runs.json) · [Serverless receipts](submission/evidence/serverless-runs.json)

In any live mode, a failed SIE call results in an abstention. Landmark never substitutes a guess. The SIE client is in [landmark/sie.py](landmark/sie.py), and the precedent search is in [landmark/history.py](landmark/history.py).

## Track 2 requirements

| Requirement | Where Landmark meets it |
| --- | --- |
| Real work | Three merged Bootstrap accessibility fixes, reproduced from pinned upstream revisions. Precedent search covers 290 merged Bootstrap pull requests and is scored against 67 real issue-to-fix links. |
| Uses SIE | SIE drives the playbook decision and the precedent search on every run. Self-hosted uses two models and Serverless uses three, across `/v1/rerank`, `/v1/score` and `/v1/encode`. |
| Tool use | An [MCP server](#use-landmark-from-another-agent-mcp) gives other agents `list_cases`, `analyze_case`, `get_run` and `sie_status`. Every run logs its tool steps (source read, Chromium inspection, SIE rank, SIE history search, guardrail, diff, approval, verification, workspace write) with timestamps under **Tool activity**. |
| Checks its own work | After approval, a fresh Chromium session reruns the defect check and the neighboring-behavior checks (11 assertions across three cases). A failed check discards the edit. |
| Doesn't break anything | Writes stay in a private run directory. The edit is bound to a digest the reviewer approves. Over MCP, an agent can propose but can't approve unless the server is started with `--allow-approve`. Upstream files and shared branches are outside the write scope. |
| Measured number | On 67 real issues, SIE retrieval scored 68.7% Recall@1 self-hosted and 70.1% on Serverless, against 56.7% for BM25. Playbook selection scored 8/8 in both modes, against 6/8 for word overlap. |
| Unsafe or uncertain case | Unnamed toolbar buttons with unknown intent produce an abstention with zero edits. When SIE's top-ranked playbook disagrees with what Chromium observed, Landmark withholds the patch. |

**Closest existing tools.** Axe DevTools and Accessibility Insights detect defects but don't propose verified edits. GitHub Copilot Autofix proposes code edits but doesn't reproduce the defect in a browser or re-verify the edit after approval. Landmark ties a reproduced defect, an SIE-selected playbook, the upstream precedent, an approved diff and a fresh browser recheck into a single record.

## Live SIE

For the judging demo, use Python 3.12 and Make. From the repository root, install the app and start the official SIE server in one terminal. The first setup downloads Playwright, Chromium and the public model. Inference runs locally on CPU.

```sh
make setup PYTHON=python3.12
python3.12 -m venv .venv-sie
.venv-sie/bin/python -m pip install -r requirements-sie.txt
bash scripts/run-sie.sh
```

In a second terminal, check SIE readiness and start the workbench.

```sh
curl --fail http://127.0.0.1:8080/readyz
LANDMARK_SIE_URL=http://127.0.0.1:8080 make dev
```

Open the workbench and check for **Live SIE**. In the recorded demo at **0:38**, the Playbook ranking panel shows all four scores and the model alongside the proposed diff. The recording predates the Upstream precedents panel. The [demo script](submission/demo-script.md) covers it. [Local workbench](http://127.0.0.1:4173) · [Demo recording](submission/demo.mp4)

SIE serves both models on CPU. To use SIE Serverless instead, skip the SIE install and run `SIE_API_KEY=<your key> make dev`. The header chip then reads **Live SIE Serverless**. SIE reranks four playbooks with `cross-encoder/ms-marco-MiniLM-L-6-v2` self-hosted, or `Qwen/Qwen3-Reranker-0.6B` on Serverless. Its top-ranked playbook must agree with one reproduced browser defect and a matching source pattern. Missing or invalid inference, a tie, conflicting evidence, or uncertain control intent stops the proposal. A configured live endpoint that fails results in an abstention for a reproduced issue. [SIE project](https://github.com/superlinked/sie) · [Runtime and model details](evidence/sie/README.md)

1. Select **Missing checkout heading** and choose **Analyze case**. Inspect the failed level-one heading check, SIE ranking, and proposed HTML diff. **Upstream precedents** lists the closest upstream pull request first: #40619, the fix Bootstrap merged for this issue.
2. Choose **Approve & verify** to authorize that exact proposal. Landmark compares a digest bound to the run and runs fresh Chromium checks on the proposed HTML. A passing result makes the private copy available as **Download repaired HTML**.
3. Choose **Export JSON** for the run record. Expand **Tool activity** for the timestamped actions. **History** reopens earlier runs.
4. Repeat for pagination and navigation. Analyze **Unnamed icon buttons** to see an abstention with no proposal or approval control. [Demo script](submission/demo-script.md)

### Use Landmark from another agent (MCP)

`python -m landmark.mcp_server` serves Landmark's tools over MCP on stdio, so Claude Code, Claude Desktop, Cursor or any MCP client can drive it. The repository's [.mcp.json](.mcp.json) registers it for Claude Code; run `make mcp` to start it by hand. It uses the same SIE settings (`LANDMARK_SIE_URL` or `SIE_API_KEY`) and the same run store as the workbench.

| Tool | What it does |
| --- | --- |
| `list_cases` | Lists cases with their issue reports and upstream pull requests. |
| `analyze_case` | Reproduces the defect in Chromium, runs both SIE steps, and returns the checks, SIE scores, precedents, proposed diff and review digest. Changes no source. |
| `get_run` | Returns a run's status, checks, diff and timestamped tool log. |
| `sie_status` | Reports the SIE deployment and model in use. |
| `approve_run` | Only with `--allow-approve`, for clients that ask the person before each tool call. Requires the run's digest, then verifies in fresh Chromium. |

By default an agent can't approve its own proposal. `analyze_case` returns the run with a note asking the person to approve it in the workbench, and the agent then reads the verified result with `get_run`. That loop was run on December 7 against SIE Serverless and real Chromium. [MCP session record](submission/evidence/mcp-session.json)

### Offline replay

After app setup, running `make dev` with `LANDMARK_SIE_URL` unset opens **Recorded SIE** mode. It replays genuine bundled responses only for exact matches on the report, model and ordered candidates. Chromium reproduction and verification still run locally. [Recording provenance](evidence/sie/README.md)

## Supported inputs and edits

**Add case** accepts a title, a short report, and inert UTF-8 `.html` or `.htm` up to 48 KiB. Use an isolated excerpt containing one supported defect. Imports accept allowlisted elements and attributes, same-document fragment links, and limited static typography CSS. Scripts, remote resources, and full sites are outside this input format. Live SIE can rerank a new report. A recording can be used for an exact report match, with the imported HTML checked separately.

Landmark can promote a form title to a level-one heading, move the current-page marker to its pagination link, or expose a disabled tab's semantic state. Unnamed controls with uncertain intent are held for human review. Landmark reads the excerpt, renders it in isolated Chromium, ranks repair playbooks, and generates a bounded HTML diff. Durable writes are scoped to its private local data directory, `.landmark` by default. Use `LANDMARK_DATA_DIR` to put a rehearsal in a separate directory. The reviewer approves a specific diff before Landmark verifies and saves the resulting HTML. Upstream files and shared branches are outside the write scope.

## Measured results

| Case | Repair and verification | Live result |
| --- | --- | --- |
| Checkout | Promote the title to `h1` and compare typography and form controls | 4 of 4 checks passed |
| Pagination | Move `aria-current="page"` to the focused link and check link destinations and focus | 3 of 3 checks passed |
| Disabled tab | Add `aria-disabled="true"` and check tab destinations, focus, and neighboring enabled tabs | 4 of 4 checks passed |
| Unnamed toolbar buttons | Detect two buttons with empty accessible names and hold for intent | Abstained with zero edits |

Three live SIE runs reached **Verified** and passed all **11 post-approval Chromium assertions**, including three accessible-name checks that found no buttons in the historical excerpts. The proof script checked that each verified HTML download contained the target lines from the merged fix. These checks cover isolated excerpts in Chromium. Full-site behavior and accessibility conformance require broader evaluation. [Live run records](submission/evidence/live-runs.json)

A fifth, synthetic example tests local intake with a statement-archive pager and a new report. Live SIE and Chromium agreed and the approved HTML passed. Reusing the same source with a report about a missing form heading changed the top-ranked playbook. Chromium still observed a pagination issue, and Landmark withheld the patch. [Import and disagreement receipts](submission/evidence/import-and-hold.json)

### Precedent retrieval on real Bootstrap history

The benchmark uses 67 closed twbs/bootstrap issues. The correct answer for each is the merged pull request that GitHub records as closing it. That link comes from GitHub, so no hand labels are involved. Each method ranks all 290 accessibility pull requests in the snapshot. [Benchmark results](evaluation/history-results.json) · [Snapshot](evidence/history/bootstrap-a11y.json)

| Method | Recall@1 | Recall@3 | Recall@5 | MRR |
| --- | ---: | ---: | ---: | ---: |
| BM25 baseline | 56.7% | 73.1% | 79.1% | 0.666 |
| **SIE dense retrieval (granite-embedding-english-r2), as shipped** | **68.7%** | **89.6%** | 91.0% | **0.794** |
| SIE dense + `gte-reranker-modernbert-base` rerank of top 20 | 68.7% | 88.1% | 92.5% | 0.788 |
| SIE dense + `ms-marco-MiniLM-L-6-v2` rerank of top 20 | 55.2% | 77.6% | 86.6% | 0.690 |
| SIE dense + `bge-reranker-base` rerank of top 20 | 44.8% | 65.7% | 77.6% | 0.594 |
| *SIE Serverless:* `snowflake-arctic-embed-l-v2.0` dense | 61.2% | 86.6% | 89.6% | 0.739 |
| ***SIE Serverless:* Arctic dense + `Qwen3-Reranker-0.6B` rerank of top 20, as shipped** | **70.1%** | 86.6% | 91.0% | **0.790** |
| *SIE Serverless:* Arctic dense + `R3-rerank-0.6b` rerank of top 20 | 65.7% | 83.6% | 86.6% | 0.755 |

SIE dense retrieval found the fixing pull request first 12 points more often than BM25. Median query latency was 0.5 s on a laptop CPU. On the self-hosted models, none of the three rerankers improved on dense retrieval, so self-hosted Landmark ships the simpler single-stage pipeline. On Serverless, the Qwen3 reranker raised Recall@1 from 61.2% to 70.1%, the best result measured, so Serverless runs both stages. With either deployment, SIE finds the fixing pull request first in 12 to 13 more of every 100 issues than BM25. [Serverless results](evaluation/history-results-serverless.json) For the three demonstration cases, retrieval ranks first the merged fix (#40619) or an earlier upstream pull request that made the same change (#41154 and #28305).

```sh
LANDMARK_SIE_URL=http://127.0.0.1:8080 .venv/bin/python scripts/evaluate_history.py
SIE_API_KEY=<key> .venv/bin/python scripts/evaluate_history.py --rerank Qwen/Qwen3-Reranker-0.6B --output /tmp/serverless.json
.venv/bin/python scripts/fetch_history.py   # refresh the GitHub snapshot (needs an authenticated gh)
LANDMARK_SIE_URL=http://127.0.0.1:8080 .venv/bin/python scripts/build_history.py   # re-embed the corpus and recordings
```

### Playbook ranking

On eight labeled, hand-authored paraphrases across four known playbooks, SIE picked the expected playbook **8/8** times and a Jaccard word-overlap baseline scored **6/8**. This is a small retrieval comparison on a known catalog. [Reports and scores](evaluation/results.json)

## Reproduce the checks

```sh
make test
LANDMARK_TEST_CHROMIUM=1 make test
.venv/bin/python -m scripts.check_ui
```

All 40 tests passed with real Chromium checks enabled. They cover the SIE transport, Serverless key scoping, fail-closed handling, and the MCP server, including that an agent can't approve without the opt-in. The interface audit exercised keyboard operation, the two downloads, history, abstention, reload, and local import. Its four viewport checks found no horizontal overflow. Axe-core 4.10.3 reported zero violations across the six inspected states. [Interface audit](submission/evidence/interface-qa.json)

To repeat the optional axe checks, install the pinned package with npm in a temporary directory.

```sh
landmark_audit_dir="$(mktemp -d)"
npm install --prefix "$landmark_audit_dir" --no-save axe-core@4.10.3
.venv/bin/python -m scripts.check_ui --axe "$landmark_audit_dir/node_modules/axe-core/axe.min.js"
```

Run the proof harness while Landmark is serving on port 4173. It sends approvals through the same API used by the UI and checks verified downloads against the expected upstream lines.

```sh
.venv/bin/python -m scripts.prove
```

To regenerate live evidence, start Landmark with live SIE enabled as above. These commands write fresh results to a temporary directory.

```sh
landmark_proof_dir="$(mktemp -d)"
.venv/bin/python -m scripts.prove --require-live --output "$landmark_proof_dir/live-runs.json" --import-evidence "$landmark_proof_dir/import-and-hold.json"
LANDMARK_SIE_URL=http://127.0.0.1:8080 .venv/bin/python -m scripts.evaluate --output "$landmark_proof_dir/ranking-results.json"
```

[Five-slide pitch](submission/pitch.md) · [Submission checklist](submission/checklist.md) · [References](submission/references.md)

## License and AI disclosure

Superlinked has permission to republish this project as an example.

Landmark application code is under the [MIT License](LICENSE). Bootstrap excerpts credit the Bootstrap Authors and include their [MIT code notice](cases/BOOTSTRAP-LICENSE). Bootstrap documents its code under MIT and documentation under CC BY 3.0. The source paths, revisions, and adaptations are recorded with the cases. [Bootstrap attribution](cases/NOTICE.md)

The demonstration records the local application with synthesized macOS narration and English captions. OpenAI Codex assisted research, design, implementation, testing, and submission materials. Landmark's runtime model is the SIE reranker. Source transformations and Chromium assertions are implemented in code, and the interactive workflow requires approval before applying a repair.
