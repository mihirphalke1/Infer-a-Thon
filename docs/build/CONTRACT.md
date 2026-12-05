# Landmark interface

The server binds 127.0.0.1:4173. Browser assets are in web/. The workspace is a private local case rehearsal. Each analyzed run is immutable except its approval/status/proof.

- GET /api/workspace returns {cases:[Case],runs:[Run],engine:{mode,label,model}}. Runs newest first.
- POST /api/runs with {caseId,report?} inspects source, runs the failing check, ranks playbooks and returns Run. A custom report replaces the case report. Approved writes require a matching reproduced defect and the ranked candidate's structural preconditions. On disagreement, abstain.
- POST /api/runs/{id}/approve with {digest} applies only that run's proposed bytes to its own workspace and verifies in fresh Chromium. Returns Run. GET /api/runs/{id} returns Run, GET /api/runs/{id}/proof downloads Run JSON. Errors use {error:string}.
- Case fields: id (checkout, pagination, navigation, ambiguous), title, component, report, sourcePath, pr (integer or null), url (upstream PR or null), html (self-contained HTML excerpt), kind (historical or challenge). Human-facing titles: Missing checkout heading; Current page on the wrong element; Disabled navigation has no state; Unnamed icon buttons.
- Run fields: id,caseId,report,createdAt (UTC ISO), status (proposed|verified|blocked|failed),engine (live|recorded|unavailable),model,rankings:[{id,title,score}],decision (human-readable sentence),diff (unified string),digest, before:[{label,passed,detail}],after:[same],events:[{tool,detail,at}], elapsedMs. Digest and diff may be null. Run IDs generated server-side. Case and run selection are frontend state. Show previous and current evidence distinctly.
- POST actions accept application/json, same origin. No external messaging, shell, file path or URL fields.
- Backend calls landmark.ranking.rank(report) returning {mode,model,rankings:[{id,title,score}]}. Playbook IDs heading, current, disabled, name. ranking.engine_info() returns workspace engine fields. Model-unavailable/no exact recording yields mode unavailable and empty list. Recorded results must be genuine origin-tagged SIE outputs keyed by exact inputs. Backend reads cases/catalog.json (list of Cases with html read separately from cases/{id}.html). Verification may use source markup and browser properties but must reproduce misbehavior and preserve neighbors before declaring success. Baseline metrics are measured separately.

## Release extensions

POST /api/cases accepts {title, report, filename, html} for a static HTML cutout of at most 48 KiB. The resulting immutable case has kind local. GET /api/runs/{id}/source downloads the verified HTML. Source identity, verified output hash and machine-readable before/after observations accompany the JSON proof. History includes all workspace runs; selecting a history entry opens its own case. The UI restores the current selection within a browser session.
