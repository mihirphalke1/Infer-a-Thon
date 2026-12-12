**Workflow:** Design-system teams like Bootstrap's get accessibility bug reports. Today a maintainer reproduces each one in a browser, finds the broken markup, writes a fix, and rechecks it by hand.

**Input:** A plain-English bug report and the page's HTML: three real Bootstrap bugs pinned to their pre-fix code, or a file you import.

**Action:** Landmark confirms the bug in Chromium, uses Superlinked SIE to choose the repair and to find how Bootstrap fixed similar bugs, and proposes an exact HTML diff for a person to approve.

**Proof:** After approval, a fresh Chromium session rechecks the fix and the behavior around it: 11 of 11 checks passed across the three cases. On 67 real Bootstrap issues, SIE ranks the pull request that fixed each one first 70.1% of the time, against 56.7% for BM25 keyword search.

# Landmark

**An agent that fixes accessibility bugs in website code and proves each fix works before anyone ships it.**

Built for Infer-a-Thon Track 2 (Agentic Engineering). You pick a reported bug and Landmark does the rest: it reproduces the bug in a real browser, lets SIE choose the repair, shows how Bootstrap fixed the same kind of bug before, and waits for your approval. Then it proves the fix in a fresh browser. When it can't tell what the right fix is, it changes nothing and asks a person.

[Demo script](submission/demo-script.md) · [Pitch deck](submission/landmark-pitch.pdf) · [Run records](submission/evidence/serverless-runs.json) · [Earlier demo video](submission/demo.mp4)

![The Landmark workbench: a plain-language summary, the three-step flow, and the case library](submission/evidence/overview.png)

## What happens in one run

1. **Confirm the bug.** Landmark loads the HTML in Chromium and runs a check for the reported problem, such as "no level-one heading". A failed check confirms the bug.
2. **Choose the fix (SIE).** SIE scores four repair playbooks against the report. Landmark continues only if SIE's top pick matches the bug Chromium found.
3. **Find past fixes (SIE).** SIE searches 290 merged Bootstrap accessibility pull requests and lists the closest ones, so the reviewer can compare with how upstream fixed it.
4. **Approve.** Landmark shows a small HTML diff. Nothing changes until a person clicks **Approve & verify**, and the approval is tied to that exact diff.
5. **Prove it.** A fresh Chromium session checks that the bug is gone and nearby behavior is unchanged. The fix is saved only if every check passes. Each step is logged with a timestamp and can be exported as JSON.

| Case | Real Bootstrap fix | Result |
| --- | --- | --- |
| Missing checkout heading | [#40619](https://github.com/twbs/bootstrap/pull/40619) | Verified, 4 of 4 checks |
| Current page on the wrong element | [#43040](https://github.com/twbs/bootstrap/pull/43040) | Verified, 3 of 3 checks |
| Disabled navigation has no state | [#38827](https://github.com/twbs/bootstrap/pull/38827) | Verified, 4 of 4 checks |
| Unnamed icon buttons (synthetic) | None. The buttons' purpose is unknown. | Refused, zero edits |

## Quick start

Requires Python 3.12. Setup installs Playwright and Chromium.

```sh
make setup PYTHON=python3.12
SIE_API_KEY=<your key> make dev
```

Open http://127.0.0.1:4173. The badge in the top-right corner should read **Live SIE Serverless**. Get a key at [console.superlinked.com](https://console.superlinked.com). To run SIE on your own machine with no key, see [Live SIE](#live-sie). Run `make dev` with neither setting to replay recorded SIE responses offline. To let another agent drive Landmark, see [MCP](#use-landmark-from-another-agent-mcp).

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

**Closest existing tools.** [Deque's Axe MCP Server](https://www.deque.com/axe/mcp-server/) lets a coding agent scan a page in a real browser, write a fix, and rescan it. [GitHub's accessibility scanner](https://github.com/github/accessibility-scanner) (beta) files issues and assigns them to Copilot, which opens fix pull requests; its README notes that it can't guarantee fully accessible suggestions. [TestParty](https://testparty.ai/) delivers source-code fixes as pull requests, written by experts with help from automation. In all three, a general-purpose agent or a person writes the change. Landmark works differently in four ways:

- **It refuses unless three checks agree.** SIE's ranking, the defect Chromium observed and the source structure must all point to the same fix. If any one disagrees, no edit is proposed. A misleading report fools SIE but not the other two, so Landmark withholds the patch.
- **Edits come from fixed playbooks, not generated code.** SIE only chooses which playbook applies. The playbook produces the exact diff, so a prompt can't steer it into an arbitrary edit.
- **Approval is bound to the exact diff.** The reviewer approves a digest of the change; any other change needs a new approval. Over MCP, an agent can propose but not approve unless the server is started with `--allow-approve`.
- **It is scored against known answers.** The three cases replay bugs Bootstrap's maintainers already fixed, and Landmark's verified edits match the merged fixes. Precedent search is scored against 67 real issue-to-fix links that GitHub recorded, not against labels we wrote.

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

1. Select **Missing checkout heading** and choose **Find and fix this bug**. Inspect the failed level-one heading check, SIE ranking, and proposed HTML diff. **Upstream precedents** lists the closest upstream pull request first: #40619, the fix Bootstrap merged for this issue.
2. Choose **Approve & verify** to authorize that exact proposal. Landmark compares a digest bound to the run and runs fresh Chromium checks on the proposed HTML. A passing result makes the private copy available as **Download repaired HTML**.
3. Open **See the technical details** and choose **Download the evidence (.json)** for the run record. Expand **Tool activity** for the timestamped actions. **History** reopens earlier runs.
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

**Check my own page** accepts a whole static page (pasted, chosen as a file, or one of the bundled samples) of up to 1 MB. Scripts, frames, event handlers and `javascript:`/`data:` links are refused. The `/api/cases` endpoint still accepts a title, a short report and an inert HTML excerpt up to 48 KiB for scripted use; the web page no longer shows an **Add case** button.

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

The earlier demonstration video records the local application with synthesized macOS narration and English captions. OpenAI Codex and Anthropic's Claude Code assisted with research, design, implementation, testing, and submission materials. At runtime, Landmark's only models are the SIE reranker and embedding models listed above. Source transformations and Chromium assertions are implemented in code, and the interactive workflow requires approval before applying a repair.
