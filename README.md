**Workflow:** Teams get accessibility bug reports, or have no idea what is wrong with a page at all. Today someone finds each problem by hand, works out the fix, and rechecks it.

**Input:** A web page's HTML, a public website address, or a plain-English bug report.

**Action:** Landmark finds the problems in a real browser, fixes the ones with a certain answer, and recommends a fix for the rest. With a bug report, Superlinked SIE chooses the repair and finds how Bootstrap fixed similar bugs. A person approves the exact change.

**Proof:** On six real Bootstrap pages with their labels disconnected, it reconnected 132 of 146 correctly, got none wrong, and left 14 for a person. On 67 real Bootstrap issues, SIE ranked the pull request that fixed each one first 70.1% of the time, against 56.7% for keyword search.

# Landmark

**Finds accessibility problems in web pages, fixes the certain ones, and proves each fix works before you use it.**

Built by Team Sunshine (Mihir Phalke and Aakanksha Singh, KJSCE) for Infer-a-Thon Track 2, Agentic Engineering.

![Landmark checking a page: each problem that needs a person comes with a recommended fix to accept or change](submission/evidence/overview.png)

## Quick start

You need Python 3.12.

```sh
make setup PYTHON=python3.12
make dev
```

Open http://127.0.0.1:4173, choose **Try it live**, then **Check a page or website**. Checking pages needs no key and no AI.

The bug-report flow uses SIE. Without a key it replays saved SIE answers for the bundled cases. For live answers, run `SIE_API_KEY=<your key> make dev` with a key from [console.superlinked.com](https://console.superlinked.com), or [run SIE yourself](#superlinked-sie).

## What it can do

**Check a page.** Paste or upload HTML, up to 5 MB. Landmark writes the fixes it is certain of and recommends one for each problem left. You accept, edit or skip each recommendation.

**Check a website.** Enter a public address and get a report. Landmark never edits a site it only visited. A page you upload that contains scripts also gets a report only, because Landmark removes scripts before checking.

**Fix a reported bug.** Give it a bug report and the HTML. Landmark edits only when three things agree: the problem Chromium sees, the repair SIE ranks first, and the pattern in the code.

Whichever way you start, every edit goes through the same steps:

1. You see the exact lines that change. Nothing is saved yet.
2. You approve. Approval is tied to a fingerprint of that change, so a different change needs a new approval.
3. A fresh browser checks that each fix works and nothing nearby broke. axe, a separate checker, must not find anything new.
4. Only then can you download the fixed page and a ready-written pull request.

### The problems it covers, and the rule behind each

| Problem | What Landmark does | Rule |
| --- | --- | --- |
| Form field with no name | Connects the visible label when it clearly belongs to that field. Otherwise suggests a name. | [WCAG 4.1.2](https://www.w3.org/WAI/WCAG22/Understanding/name-role-value), [H44](https://www.w3.org/WAI/WCAG22/Techniques/html/H44) |
| Field with only a placeholder | Suggests a name from the hint text | [WCAG 3.3.2](https://www.w3.org/WAI/WCAG22/Understanding/labels-or-instructions) |
| Image with no description | Drafts one from the caption or file name. It can't see the picture, so a person confirms. | [WCAG 1.1.1](https://www.w3.org/WAI/WCAG22/Understanding/non-text-content), [H37](https://www.w3.org/WAI/WCAG22/Techniques/html/H37) |
| Link with no name | Suggests one from its icon, tooltip or address | [WCAG 2.4.4](https://www.w3.org/WAI/WCAG22/Understanding/link-purpose-in-context), [ARIA8](https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA8) |
| Button with no name | Suggests one from its icon or tooltip. An arrow is never guessed. | [WCAG 4.1.2](https://www.w3.org/WAI/WCAG22/Understanding/name-role-value), [ARIA14](https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA14) |
| Text that is hard to read | Suggests the nearest shade that passes | [WCAG 1.4.3](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum), [G18](https://www.w3.org/WAI/WCAG22/Techniques/general/G18) |
| Page language not set | Suggests one from the page's words | [WCAG 3.1.1](https://www.w3.org/WAI/WCAG22/Understanding/language-of-page), [H57](https://www.w3.org/WAI/WCAG22/Techniques/html/H57) |
| Page with no title | Suggests the main heading | [WCAG 2.4.2](https://www.w3.org/WAI/WCAG22/Understanding/page-titled), [H25](https://www.w3.org/WAI/WCAG22/Techniques/html/H25) |
| No main heading | Promotes a form's visible title without changing how it looks. Otherwise suggests one. | Good practice, not a WCAG requirement: [G141](https://www.w3.org/WAI/WCAG22/Techniques/general/G141) |
| Current page marked on the wrong element | Moves the marker to the link | [WCAG 1.3.1](https://www.w3.org/WAI/WCAG22/Understanding/info-and-relationships), [ARIA26](https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA26) |
| Disabled tab that doesn't say so | Adds the disabled state | [WCAG 4.1.2](https://www.w3.org/WAI/WCAG22/Understanding/name-role-value), [ARIA5](https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA5) |

Suggestions come from evidence already on the page, and each says what it is based on. No AI model writes them.

## Evidence

`make benchmark` repeats the first five results below, offline, in under a minute. You can also press **Run the benchmark** on the Metrics tab. Saved results: [evaluation/benchmark.json](evaluation/benchmark.json).

| Question | Result | Who set the answers |
| --- | --- | --- |
| Does it find real problems? | **41 of 44**, no false alarms in 76 fine pages. axe-core 4.10.3 scores the same. | [W3C ACT Rules Community Group](https://act-rules.github.io/) test cases |
| Are its fixes right? | **132 of 146** labels correct, **0 wrong**, 14 left for a person | Bootstrap's own code, on six pages |
| Does a fix break anything else? | **6 of 6** pages had nothing else broken | Landmark's checks, plus axe |
| Does it hold back when it should? | **12 of 12** unclear forms left alone | Us |
| Do suggested colors pass? | **20 of 20**. axe went from 20 hard-to-read texts to 0. | axe |
| Can it repeat real fixes? | **3 of 3** bugs fixed as Bootstrap fixed them, 11 of 11 checks passed ([records](submission/evidence/serverless-runs.json)) | Bootstrap pull requests [#40619](https://github.com/twbs/bootstrap/pull/40619), [#43040](https://github.com/twbs/bootstrap/pull/43040), [#38827](https://github.com/twbs/bootstrap/pull/38827) |
| Does SIE find the right past fix? | First result right **70.1%** of the time. Keyword search (BM25): 56.7%. | GitHub's own links between 67 issues and their fixes |

![The Metrics tab](submission/evidence/metrics.png)

### What these numbers don't show

- **We tuned on the W3C cases.** Our first run found 33 of 44, with 5 false alarms. We improved the checks using those mistakes, so 41 of 44 means "passes these tests". It doesn't predict the score on a website it has never seen. The label rules were refined on the Bootstrap pages too.
- **Finding problems isn't where Landmark is better.** It ties with axe on these rules, and axe covers many more. Landmark adds the fix, the approval and the proof.
- **It misses text over gradients and photos.** Those are the three it didn't find. axe misses them too.
- **No automated tool proves a page is accessible.** Landmark covers common problems only. It doesn't replace testing with people who use assistive technology, and its reports are not certificates.

### Reproduce each number

| Result | Command |
| --- | --- |
| Finding, fixing, holding back, colors | `make benchmark` |
| Bootstrap bugs | Start the app with live SIE, then `.venv/bin/python -m scripts.prove --require-live` |
| Past-fix search | `SIE_API_KEY=<key> .venv/bin/python scripts/evaluate_history.py --rerank Qwen/Qwen3-Reranker-0.6B --output /tmp/history.json` |
| All tests, then the whole interface checked with axe | `make check` |

How the benchmark works and where its pages come from: [benchmark/README.md](benchmark/README.md).

## Use it from an AI agent (MCP)

Landmark is also an [MCP](https://modelcontextprotocol.io) server, so an agent such as Claude Code or Cursor can check a page while writing it. With [uv](https://docs.astral.sh/uv/) installed:

```sh
uvx --from git+https://github.com/mihirphalke1/Infer-a-Thon landmark-mcp --setup   # once, downloads Chromium
claude mcp add landmark -- uvx --from git+https://github.com/mihirphalke1/Infer-a-Thon landmark-mcp
```

To approve changes, open the app with `uvx --from git+https://github.com/mihirphalke1/Infer-a-Thon landmark`. Inside this repository, [.mcp.json](.mcp.json) sets the server up for Claude Code.

| Tool | What it does |
| --- | --- |
| `check_page` | Checks HTML and returns the problems, the safe fixes and the recommendations |
| `check_url` | Checks a public website. Report only. |
| `apply_suggestions` | Adds the recommendations a person accepted to the proposed change |
| `get_report`, `get_pull_request`, `get_fixed_page` | Returns the written report, the pull request text or the fixed HTML |
| `list_cases`, `analyze_case` | Works through a bundled bug report with SIE |
| `get_run`, `sie_status` | Reads a past run, or the SIE connection |

**An agent can't approve its own change.** It can only propose one, and a person approves it in the app. The `approve_run` tool exists only if you start the server with `--allow-approve`, for clients that ask you before every tool call. [A recorded session](submission/evidence/mcp-session.json)

## Safety

A website is someone else's code, so Landmark opens it behind several walls:

- a separate process that gets none of your environment variables or keys
- a temporary home folder with no logins or history, deleted afterwards
- Chromium's own sandbox, switched on
- one way out, through a proxy that refuses private and local network addresses
- read-only requests, with downloads, pop-ups and sockets off, and limits on time and data

Scripts are then removed, and the copy is checked offline. Some sites, such as amazon.com, turn robots away. Landmark doesn't try to get round that. Save the page from your own browser and upload it instead.

This is strong protection but not a virtual machine. [SECURITY.md](SECURITY.md) says what it does and doesn't cover.

## Superlinked SIE

SIE does two jobs in the bug-report flow. Checking a page or a website doesn't use it.

| Job | On SIE Serverless | On your own machine |
| --- | --- | --- |
| Choose the repair: rank four playbooks against the report | `/v1/score` · `Qwen/Qwen3-Reranker-0.6B` | `/v1/rerank` · `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Find past fixes among 290 merged Bootstrap pull requests | `/v1/encode` · `Snowflake/snowflake-arctic-embed-l-v2.0`, then `/v1/score` · `Qwen/Qwen3-Reranker-0.6B` on the top 20 | `/v1/encode` · `ibm-granite/granite-embedding-english-r2` |

If a live SIE call fails, Landmark stops and changes nothing. SIE only chooses between fixed playbooks, so it can't write an arbitrary edit. Your key is sent only to `https://api.superlinked.com` and never saved in a run.

**Run SIE yourself, with no key:**

```sh
python3.12 -m venv .venv-sie
.venv-sie/bin/python -m pip install -r requirements-sie.txt
bash scripts/run-sie.sh                              # leave this running
LANDMARK_SIE_URL=http://127.0.0.1:8080 make dev      # in a second terminal
```

**Why these models.** We compared them on 67 closed Bootstrap issues. The right answer is the pull request GitHub records as closing each one.

| Method | Right first time | In the top 3 | In the top 5 | MRR |
| --- | ---: | ---: | ---: | ---: |
| BM25 keyword search | 56.7% | 73.1% | 79.1% | 0.666 |
| **Own machine, as shipped:** Granite | **68.7%** | **89.6%** | 91.0% | **0.794** |
| Own machine: Granite, then gte-reranker-modernbert-base | 68.7% | 88.1% | 92.5% | 0.788 |
| Own machine: Granite, then ms-marco-MiniLM-L-6-v2 | 55.2% | 77.6% | 86.6% | 0.690 |
| Own machine: Granite, then bge-reranker-base | 44.8% | 65.7% | 77.6% | 0.594 |
| Serverless: Arctic | 61.2% | 86.6% | 89.6% | 0.739 |
| **Serverless, as shipped:** Arctic, then Qwen3-Reranker-0.6B | **70.1%** | 86.6% | 91.0% | **0.790** |
| Serverless: Arctic, then R3-rerank-0.6b | 65.7% | 83.6% | 86.6% | 0.755 |

None of the rerankers helped on our own machine, so that setup doesn't use one for this job. Results: [own machine](evaluation/history-results.json) · [Serverless](evaluation/history-results-serverless.json)

For choosing the repair, SIE picked the expected playbook for 8 of 8 reports, against 6 of 8 for matching words. That test is small and we wrote the reports ourselves, so it is a sanity check, not proof. [Scores](evaluation/results.json) · [How the recordings were made](evidence/sie/README.md)

## Track 2 requirements

| Requirement | Where it is met |
| --- | --- |
| Real work | Three merged Bootstrap fixes reproduced from pinned versions, plus checks on any page or public website |
| Uses SIE | Chooses the repair and finds past fixes in the bug-report flow |
| Tool use | Ten MCP tools. Every run logs its steps with times. |
| Checks its own work | A fresh browser and axe recheck every approved change. If a check fails, the change is thrown away. |
| Doesn't break anything | Writes only to its own folder, and only the exact change a person approved |
| Measured number | [Evidence](#evidence), with a command for each |
| Unsafe or uncertain case | Unnamed icon buttons with no clue to their purpose get no edit. A report that contradicts the browser gets none either. |

## How it compares

[axe MCP Server](https://www.deque.com/axe/mcp-server/) lets a coding agent scan, fix and rescan a page. [GitHub's accessibility scanner](https://github.com/github/accessibility-scanner) files issues and can assign them to Copilot. [TestParty](https://testparty.ai/) delivers fixes as pull requests, with experts involved. In those tools an AI model or a person writes the change.

In Landmark, fixed rules write the change, so the same page always gets the same edit. A person approves that exact edit, and a fresh browser proves it. The cost is range: Landmark handles only the problems in the table above.

## Project files

| Folder | What is in it |
| --- | --- |
| [landmark/](landmark) | The app: checks, fixes, suggestions, sandbox, SIE client and MCP server |
| [web/](web) | The interface, with no build step |
| [benchmark/](benchmark), [evaluation/](evaluation) | Test pages and saved results |
| [cases/](cases), [evidence/](evidence) | Bootstrap bugs, past pull requests and SIE recordings |
| [submission/](submission) | Hackathon [deck](submission/landmark-pitch.pdf), [video](submission/demo.mp4), [script](submission/demo-script.md) and run records. The deck and video are older than page checks, website checks and suggestions. |

Runs are saved in `.landmark/` here, or `~/.landmark` when installed. Set `LANDMARK_DATA_DIR` to change that.

## Licence and AI disclosure

Landmark's code is under the [MIT License](LICENSE). Parts by other people are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Superlinked has permission to republish this project as an example.

OpenAI Codex and Anthropic's Claude Code helped with research, design, code, tests and writing. The demo video uses a synthesized voice. While Landmark runs, the SIE models above are the only AI it uses.
