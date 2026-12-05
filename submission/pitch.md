# Landmark · Infer-a-Thon Track 2

## 1. Reproduce the report a maintainer receives

The checkout title is visible, but heading navigation skips it. A design-system maintainer must reproduce the failure, inspect the source, fix the semantics, and show that the surrounding behavior still works. Landmark starts from the report and the pre-fix HTML of a merged Bootstrap issue.

Source · [Bootstrap checkout PR #40619](https://github.com/twbs/bootstrap/pull/40619)

## 2. Put SIE in the repair decision

1. Inspect the source and reproduce a supported defect in Chromium.
2. Rerank four repair playbooks with self-hosted Superlinked SIE.
3. Draft a diff only when the top playbook, browser observation, and source edit agree.

Draw three inputs converging on **Review exact diff**. Show the ranked heading playbook beside the failed browser check. The live engine uses `cross-encoder/ms-marco-MiniLM-L-6-v2`. The default rehearsal can replay exact recorded requests.

Sources · [SIE runtime and capture](../evidence/sie/README.md) · [Playbook catalog](../landmark/playbooks.json)

## 3. Approve the exact edit and verify in fresh Chromium

Show the checkout diff, then the approval button and before/after checks. Approval is bound to this run's reviewed proposal. The repaired HTML is downloadable once fresh Chromium passes the checks. The JSON export includes the action log and named results. In the unnamed-toolbar challenge, uncertain button intent ends the run with zero edits.

Sources · [Live run records](evidence/live-runs.json) · [Approval flow](../landmark/workflow.py)

## 4. Three real repairs and one abstention

| Historical case | What fresh Chromium checked | Passed |
| --- | --- | --- |
| Checkout heading | Level-one heading, typography, form and headings, accessible button names | 4/4 |
| Current pagination link | Current-page marker, link destinations and focus, accessible button names | 3/3 |
| Disabled navigation tab | Disabled state, destinations and focus, neighboring tabs, accessible button names | 4/4 |

**Live workflow** · Three verified repairs, 11 post-approval assertions, and one abstention on an original synthetic toolbar challenge.

**Ranking comparison** · SIE **8/8** and Jaccard word overlap **6/8** on eight hand-authored paraphrases over four known playbooks. The browser results cover the static excerpts.

Sources · [Case provenance](../cases/NOTICE.md) · [Live run records](evidence/live-runs.json) · [Evaluation data](../evaluation/results.json)

## 5. Give a reviewer a reproducible record

Axe DevTools already offers browser accessibility testing and AI-guided fixes. Landmark centers the maintainer’s review of a small source edit tied to pinned upstream history, observed Chromium behavior, and an exportable local record. Start the workbench with `make dev` after setup. The demo shows the three repairs and the abstention.

Sources · [Axe DevTools](https://www.deque.com/axe/devtools/web-accessibility/) · [Reviewer setup](../README.md) · [Demo script](demo-script.md)
