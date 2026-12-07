# Landmark demo

Allow about four minutes, narrated live or recorded by the presenter. The checked-in [demo.mp4](demo.mp4) is an earlier recording and does not show the Upstream precedents panel. This script covers the current build.

## Before you start

Start SIE first, then open the workbench with one of these setups. Check the mode chip in the header before you begin.

| Mode | Command | Chip |
| --- | --- | --- |
| Self-hosted SIE | `bash scripts/run-sie.sh`, then `LANDMARK_SIE_URL=http://127.0.0.1:8080 make dev` | **Live SIE** |
| SIE Serverless | `SIE_API_KEY=<key> make dev` | **Live SIE Serverless** |
| Offline replay | `make dev` | **Recorded SIE** (say "recorded SIE scores") |

For a clean history list, add `LANDMARK_DATA_DIR="$(mktemp -d)"` to the command. Open http://127.0.0.1:4173. Keep [README.md](../README.md) open at **Measured results** for the closing step.

## Script

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:20 | The workbench on **Missing checkout heading**. Point to the report, the upstream PR link, and the mode chip. | “Design-system maintainers get accessibility reports they have to reproduce, fix and recheck by hand. Landmark does that job. These three cases are merged Bootstrap defects, replayed from their pre-fix source.” |
| 0:20–0:55 | Click **Analyze case**. Point to the failed level-one heading check, then **SIE · Playbook ranking**. | “Chromium renders the page and confirms the defect: the title is exposed at level two and there's no level-one heading. Superlinked SIE's cross-encoder reranks our repair playbooks. The heading playbook wins, and it agrees with what the browser saw. A patch is proposed only when those two agree.” |
| 0:55–1:20 | Scroll to **SIE · Upstream precedents**. Point to #40619 at rank 1 and the model line. | “SIE does a second job. It embeds the report and searches 290 merged Bootstrap accessibility pull requests. On Serverless it then reranks the top 20 with Qwen3. Its first result, #40619, is the fix Bootstrap actually merged for this bug. The reviewer can compare our diff with upstream's before approving.” |
| 1:20–1:45 | Point to the `h2` → `h1` diff. Click **Approve & verify** and show the passed checks. | “Approval is bound to this exact diff by a digest. After approval, a fresh Chromium session checks the level-one heading and confirms the title typography and form controls haven't changed. Only then is the repaired HTML saved.” |
| 1:45–2:10 | Choose **Current page on the wrong element**. Analyze, point to precedent #41154, approve, and show the checks. | “The current-page marker is on the list item rather than the link. SIE finds #41154, an earlier upstream pull request that made the same fix, along with #43040, the fix that was merged for this case. Landmark moves the marker, and fresh Chromium confirms one marker and unchanged link destinations and focus.” |
| 2:10–2:30 | Choose **Disabled navigation has no state**. Analyze, point to the precedent list, approve, and show the checks. | “A visually disabled tab is exposed as enabled. SIE's precedents include #28305, which added aria-disabled to disabled links upstream. The approved edit passes four checks, including that the neighboring tabs stay enabled.” |
| 2:30–2:55 | Choose **Unnamed icon buttons** and analyze. Show the abstention, and that there is no diff or approve button. | “This is where Landmark stops and asks. Chromium finds two buttons with no accessible name. Their intended actions are unknown, and SIE's precedents are only weak matches, so Landmark proposes nothing and asks a person.” |
| 2:55–3:15 | In a terminal or Claude Code, show [the MCP session record](evidence/mcp-session.json), or call `analyze_case` live through the Landmark MCP server. | “Landmark is also an MCP server, so another agent can use it as a tool. The agent can analyze a case and read the result, but it can't approve its own fix. It gets back a note asking a person to approve in the workbench.” |
| 3:15–3:45 | Expand **Tool activity** and click **Export JSON**. Then switch to the README's **Measured results** table. | “Every step is in the exported record, with timestamps. We measured the precedent search on 67 real Bootstrap issues. GitHub records which pull request fixed each one, so the answers aren't our labels. SIE finds the fix first 70% of the time on Serverless and 69% self-hosted; BM25 keyword search manages 57%. We chose the models by measuring them. On Serverless, the Qwen3 reranker added nine points, so we use it there. Self-hosted, no reranker helped, so we skip that stage. All three live repairs passed 11 post-approval browser checks.” |

## If asked

- **Does it need an API key?** No for self-hosted SIE. SIE Serverless uses `SIE_API_KEY`, sent only to `https://api.superlinked.com`.
- **Why different models on Serverless?** Serverless doesn't host the two small self-hosted models. We measured the hosted alternatives on the same 67-issue benchmark and picked the best.
- **What if SIE is down?** In live mode a failed SIE call causes an abstention. Landmark never falls back to a guess.
- **Can another agent use it?** Yes, over MCP: `python -m landmark.mcp_server`. Approval stays with a person unless the server is started with `--allow-approve`.
- **What does it write?** Only to its private run directory. Upstream files and shared branches are outside its write scope.

[Live run records](evidence/live-runs.json) · [Serverless run records](evidence/serverless-runs.json) · [Precedent benchmark](../evaluation/history-results.json) · [Playbook evaluation](../evaluation/results.json)
