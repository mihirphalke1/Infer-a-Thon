# Release verification

Verified locally on Apple Silicon, Python 3.12 and Playwright 1.58.0. All examples use public excerpts or synthetic reports. Dates in run receipts are UTC.

| Check | Observed result |
| --- | --- |
| Fresh app install | `make setup` created a new environment, installed pinned Playwright and resolved Chromium |
| Fresh sponsor runtime | Installed `requirements-sie.txt` in an isolated environment without system packages. SIE 0.11.6 reported ready and ranked a previously unrecorded toolbar query using the pinned local cross-encoder |
| Core suite | `LANDMARK_TEST_CHROMIUM=1 make test` passed all 20 tests, including two reviewers' failure classes, concurrent approval and download state |
| Python and browser JS syntax | `ruff check landmark tests scripts` passed, every browser module passed Node's ES-module syntax check |
| Track cases | 3/3 historical outputs contained the relevant accepted upstream edit. Checkout passed 4 postchecks, pagination 3, and disabled navigation 4. The ambiguous toolbar returned no proposal |
| Fresh input | A new, imported statement-archive pager was repaired. Changing the report to a heading complaint on identical HTML caused SIE and Chromium to disagree and the agent abstained |
| Ranked playbooks | Eight hand-authored paraphrases, SIE 8/8 top-1, Jaccard 6/8. No production accuracy or speedup is inferred |
| Local review UI | Keyboard reproduction and approval, JSON/HTML downloads, history, refresh, native import and repair completed |
| Accessibility | axe-core 4.10.3 found zero WCAG 2/2.1 A/AA rule violations in six states. No page errors. Widths of 320, 390, 768 and 1280 CSS pixels had no page overflow. Desktop, phone and proof screenshots were visually inspected |
| Pitch | Independently rendered every page of the local five-slide PDF and checked its numbers against run evidence |

[Live receipts](../../submission/evidence/live-runs.json) · [Fresh input and conflicting report](../../submission/evidence/import-and-hold.json) · [Retrieval results](../../evaluation/results.json) · [UI audit](../../submission/evidence/interface-qa.json)

## Independent review and fixes

Astra reviewed source and ran ordinary case variations. A visible title with an empty accessible name could previously pass a heading check. A hidden second tab target could interrupt analysis. An unrelated tablist could be counted as a neighbor. A sidebar heading could be promoted in place of a form title. The revised logic checks the accessible name, title position and container, target uniqueness and same-tablist neighbors. The Chromium regression test exercises these examples. Unrelated or incomplete inputs are held.

The review also found that a disconnected live service and early browser failures could appear as progress, and that a multibyte report could exceed the analysis limit after import. Workbench status now checks SIE readiness and actual approval events. Intake checks the encoded size. Selected case, run and view survive reload.

The judge review used provisional weights and scored the pre-release build 80/100. The primary concern was whether the model changes a consequential decision. A live disagreement replay now demonstrates the model's role on one source with two reports. Application scope remains three bounded edit families. Tests establish browser behavior for the supported excerpts; human assistive-technology evaluation and wider-site behavior remain unmeasured.

## Recorded demonstration

The 111.28-second MP4 contains a real local browser session and synthesized English narration. FFmpeg decoded the video and audio, and extracted the timed English caption stream. Sampled frames show the workbench, proposed diff, verification results and history. The media file is 4,314,572 bytes. [Watch the demo](../../submission/demo.mp4)

## December 7 live SIE integration check

Sent two previously unrecorded reports about the same pagination excerpt through fresh Landmark runs. The independently requested `POST /v1/rerank` responses carried `X-SIE-Served-By: local`. Their four scores and order matched the application receipts. The official server reported SIE 0.11.6 and the pinned MiniLM model revision.

| Report | SIE's first choice | Agent outcome |
| --- | --- | --- |
| Focused page link lacks the current-page announcement | Pagination | Proposed the edit, waited for approval, then passed three fresh Chromium checks. The downloaded HTML matched the receipt hash. |
| Level-one heading navigation skips the form title | Heading | The browser reproduced a pagination defect. Landmark withheld the patch. |

A separate disposable workbench pointed at an unreachable live endpoint also held a bundled case. No ranking or diff was produced. At 0:38, the local demo recording visibly shows the live model name, scores and proposed repair. [Deadline check receipts](../../submission/evidence/sie-integration-check.json) · [Demo](../../submission/demo.mp4)
