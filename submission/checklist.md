# Landmark submission checklist

## Local package

- [x] Public-facing [README](../README.md) with the four opening lines, Superlinked reuse permission, setup, result limits, and AI disclosure.
- [x] [MIT license](../LICENSE) and [Bootstrap attribution](../cases/NOTICE.md).
- [x] Three historical cases and one synthetic abstention challenge. [Case catalog](../cases/catalog.json)
- [x] Live inference receipts and exact replay recordings. December 7 recheck confirmed two unseen reports and failure handling. The demo shows the live scores at 0:38. [Integration check](evidence/sie-integration-check.json) [Workflow evidence](evidence/live-runs.json) · [SIE capture notes](../evidence/sie/README.md)
- [x] All 102 tests passed with real Chromium on December 13 (`make check`). The browser harness exercised keyboard analysis and approval, both downloads, history, abstention, reload, page checks, accepted suggestions, a live website report and a live benchmark run. axe reported no violations in the 23 inspected states. [Interface audit](evidence/interface-qa.json)
- [x] Small ranking comparison with labeled reports, baseline, and results. [Evaluation](../evaluation/results.json)
- [x] Precedent retrieval on 67 real twbs/bootstrap issues with GitHub issue-to-fix ground truth: SIE dense Recall@1 68.7% vs BM25 56.7%. Three SIE rerankers also compared. [History benchmark](../evaluation/history-results.json)
- [x] SIE Serverless mode checked end to end on December 7: three verified repairs, the abstention, and the import with its disagreement hold. Arctic + Qwen3 reached 70.1% Recall@1. [Serverless receipts](evidence/serverless-runs.json) · [Serverless benchmark](../evaluation/history-results-serverless.json)
- [x] MCP server (`python -m landmark.mcp_server`) with ten tools plus opt-in approval. A December 7 session against SIE Serverless analyzed a case over MCP, the person approved in the workbench, and `get_run` read back the verified result. [MCP session](evidence/mcp-session.json)
- [x] Workbench copy explains the job, the three steps, and what each SIE panel decides.
- [x] [Demo script](demo-script.md) updated for precedent search, the benchmark and Serverless mode. The recorded video is kept unchanged.
- [x] Five-slide outline and timed demo script. [Pitch](pitch.md) · [Demo script](demo-script.md)
- [x] Five-page [PDF deck](landmark-pitch.pdf) and [editable slides](slides.html). [Desktop](evidence/workbench.png) · [Verified repair](evidence/verified.png) · [Mobile](evidence/mobile.png)
- [x] [Narrated demo with English captions](demo.mp4).

## Organizer and release

Use **December 7, 2026** as the submission planning date from the official brief. The public organizer pages conflict on the seven-day build window. Luma lists December 1–7 and Geek Room lists December 5–11. The brief gives the date without a cutoff hour. Check the current organizer instructions for the portal, exact cutoff, and upload fields before releasing. [Official problem brief](https://docs.google.com/document/d/1WWQrRUKV_aTIXQmEFK6JAyJlaMu_EO0FhKWhgwlS-L8/edit) · [Luma organizer page](https://luma.com/f7ef30j2) · [Geek Room listing](https://www.geekroom.co.in/event/infer-a-thon)

- [ ] **Registration** · Confirm individual Luma registration for each entrant and the exact team name and team lead if entering as a group. Registration status and team details are unverified. Organizer credit and RSVP forms are participant actions. [Event registration](https://luma.com/f7ef30j2)
- [ ] **Publication** · Obtain explicit release authorization before pushing to the remote, publishing the repository or media, or deploying a public instance. Verify that the approved public repository and any media links are accessible to a signed-out judge. The official brief requires a public repository.
- [ ] **Portal submission** · Obtain explicit authorization for the final submission. Verify the organizer portal, Track 2 selection, and identity fields. Include the supplied links and files required by the portal and retain the confirmation receipt.
