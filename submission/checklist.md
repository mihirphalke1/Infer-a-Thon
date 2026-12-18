# Landmark submission checklist

## Final round (20 December 2026)

Everything below is local and uncommitted until the team commits and pushes it.

- [x] [11-slide deck](landmark-final.pptx) with speaker notes naming each speaker. It contains no pictures of other people's sites.
- [x] [Script for the final](demo-script.md): talk, live demo, setup and honest answers to likely questions.
- [x] [Our own test shop page](../web/samples/sports-shop.html) for the opening sound clip and the demo, so the demo doesn't depend on any live site.
- [x] 133 unit tests pass. The full run in real Chromium (`LANDMARK_TEST_CHROMIUM=1`) passed with 132, before the history-privacy test was added; that test needs no browser. The interface check passes on 20 screens with 0 axe violations. `benchmark --check` shows no score got worse.
- [x] Picture truth check measured with the swap test on 24 real sites, plus a hand review of every flag. [Swap test](../evaluation/swap.json) · [Review](../evaluation/swap-review.json)
- [x] Load test in containers on one laptop: 13, 27 and 47 pages a minute with 1, 2 and 4 workers, 0 failed. [Load test](../evaluation/loadtest.json)
- [x] Fix these first, shared causes, hear the page, draft conformance report, fix memory and the MCP guard, each tested end to end. [Fix first](evidence/fix-first.png) · [Lens report](evidence/lens-report.png)
- [x] MCP server with 13 tools, including `check_repo` for a whole folder. An agent can't approve its own change.

### Not done, and we say so

- [ ] Ready to deploy on Cloud Run, but the deploy hasn't been run. The script was checked with `DRY_RUN=1` only.
- [x] The GitHub Action ran on a test repository on 19 Dec 2026: 13 problems and one suggestion; committing it fixed 11, and the rerun left 2 for a person. Save screenshots of the comment and the green run as evidence.
- [ ] The GitHub App hasn't run on GitHub. It was tested locally with signed test events. Mihir still has to register the App.

  **To run the Action (do this last):**
  1. Commit and push this branch, including `action.yml`.
  2. Make a small test repository on your own GitHub with a copy of `web/samples/sports-shop.html` (our own page).
  3. Add `.github/workflows/landmark.yml`:
     ```yaml
     name: landmark
     on: pull_request
     permissions:
       contents: read
       pull-requests: write
       security-events: write
     jobs:
       check:
         runs-on: ubuntu-24.04
         steps:
           - uses: actions/checkout@v4
           - uses: mihirphalke1/Infer-a-Thon@mentoring-demo
             with:
               paths: sports-shop.html
               fail-on: none
     ```
  4. Open a pull request that changes the page. Landmark posts its results and one-click suggestions on it.
  5. Click **Commit suggestion** on one. Save screenshots of the comment and the green run as evidence.

- [ ] Lens has been tested only by script, on our own test page. It hasn't been tried on amazon.com, and Lens isn't in the Chrome Web Store.
- [x] See it: colour blindness, blur and screen reader only, before and after a fix. Checked with axe in `make check`.
- [ ] Rehearse once on Google Meet: share one window, check that audio from **Hear the whole page** reaches the call.

## Round 2 package

- [x] Public-facing [README](../README.md) with the four opening lines, Superlinked reuse permission, setup, result limits, and AI disclosure.
- [x] [MIT license](../LICENSE) and [Bootstrap attribution](../cases/NOTICE.md).
- [x] Three historical cases and one synthetic abstention challenge. [Case catalog](../cases/catalog.json)
- [x] Live inference receipts and exact replay recordings. December 7 recheck confirmed two unseen reports and failure handling. The demo shows the live scores at 0:38. [Integration check](evidence/sie-integration-check.json) [Workflow evidence](evidence/live-runs.json) · [SIE capture notes](../evidence/sie/README.md)
- [x] All 105 tests passed (round 2; now 132) with real Chromium on December 13 (`make check`). The browser harness exercised keyboard analysis and approval, both downloads, history, abstention, reload, page checks, accepted suggestions, a live website report and a live benchmark run. axe reported no violations in the 23 inspected states. [Interface audit](evidence/interface-qa.json)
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
