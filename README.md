Workflow: Design-system maintainers reproduce accessibility reports in a browser, inspect the affected markup, review a small fix, and recheck the behavior manually.<br>
Input: A plain-language issue report and a pinned historical or imported static HTML excerpt.<br>
Action: Landmark reproduces the issue in Chromium, uses Superlinked SIE to rank repair playbooks, and prepares an exact HTML diff for approval.<br>
Proof: After approval, fresh Chromium checks the repair and neighboring behavior. Landmark exports the verified HTML and a JSON record with the checks and timestamped tool actions.

# Landmark

An accessibility repair workbench for Infer-a-Thon Track 2. The three demos reproduce merged Bootstrap issues in isolated pre-fix excerpts. A fourth case contains two unnamed toolbar buttons with unknown actions. Landmark identifies the missing names and abstains. [Case provenance](cases/NOTICE.md)

[Watch the narrated demo](submission/demo.mp4) · [Read the five-slide pitch](submission/landmark-pitch.pdf) · [Inspect a live proof](submission/evidence/live-runs.json)

![Landmark showing the checkout case and its markup map](submission/evidence/workbench.png)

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

Open the workbench and check for **Live SIE**. In the recorded demo at **0:38**, the Playbook ranking panel shows all four scores and the model alongside the proposed diff. [Local workbench](http://127.0.0.1:4173) · [Demo recording](submission/demo.mp4)

SIE reranks four playbooks with `cross-encoder/ms-marco-MiniLM-L-6-v2`. Its top-ranked playbook must agree with one reproduced browser defect and a matching source pattern. Missing or invalid inference, a tie, conflicting evidence, or uncertain control intent stops the proposal. A configured live endpoint that fails results in an abstention for a reproduced issue. [SIE project](https://github.com/superlinked/sie) · [Runtime and model details](evidence/sie/README.md)

1. Select **Missing checkout heading** and choose **Analyze case**. Inspect the failed level-one heading check, SIE ranking, and proposed HTML diff.
2. Choose **Approve & verify** to authorize that exact proposal. Landmark compares a digest bound to the run and runs fresh Chromium checks on the proposed HTML. A passing result makes the private copy available as **Download repaired HTML**.
3. Choose **Export JSON** for the run record. Expand **Tool activity** for the timestamped actions. **History** reopens earlier runs.
4. Repeat for pagination and navigation. Analyze **Unnamed icon buttons** to see an abstention with no proposal or approval control. [Demo script](submission/demo-script.md)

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

On eight labeled, hand-authored paraphrases across four known playbooks, SIE picked the expected playbook **8/8** times and a Jaccard word-overlap baseline scored **6/8**. This is a small retrieval comparison on a known catalog. [Reports and scores](evaluation/results.json)

## Reproduce the checks

```sh
make test
LANDMARK_TEST_CHROMIUM=1 make test
.venv/bin/python -m scripts.check_ui
```

All 20 tests passed with real Chromium checks enabled. The interface audit exercised keyboard operation, the two downloads, history, abstention, reload, and local import. Its four viewport checks found no horizontal overflow. Axe-core 4.10.3 reported zero violations across the six inspected states. [Interface audit](submission/evidence/interface-qa.json)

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
