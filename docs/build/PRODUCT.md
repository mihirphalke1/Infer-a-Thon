# Product decision

A design-system maintainer receives a report from someone who navigates by heading or tab or relies on announced control state. Reviewing the visible page alone misses the defect. The maintainer needs to identify the right element, preserve neighboring behavior and show what changed in the browser. Three merged Bootstrap fixes document the workflow. Their frequency at a given company is unknown. [Case sources](../../cases/NOTICE.md)

## Alternatives

Scores reflect product judgment before implementation. Columns use 0–5 ratings. Weighting is user value 25, novelty 20, feasibility 20, demo clarity 15, verifiability 10 and event fit 10. Total is the sum of rating × weight / 5.

| Workflow | Value | Novelty | Feasibility | Demo | Proof | Fit | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Accessibility repair from OSS issue history | 5 | 4 | 4 | 5 | 5 | 5 | 92 |
| Purchase order, receipt and invoice reconciliation | 5 | 3 | 3 | 5 | 4 | 5 | 82 |
| Reproduce a failing CI artifact | 4 | 4 | 3 | 3 | 4 | 5 | 75 |

PO matching is valuable and visually legible, but obtaining representative multilingual invoices, extraction, and guarded replies introduces more independent failure points. CI artifacts convey genuine impact but expire and may be hard to reproduce. Landmark uses archived, redistributable examples and objective browser checks. Its key dependency is real offline-capable model inference. [Zoho purchase receives](https://www.zoho.com/inventory/api/v1/purchasereceives/) · [GitHub retention](https://docs.github.com/en/enterprise-cloud%40latest/organizations/managing-organization-settings/configuring-the-retention-period-for-github-actions-artifacts-and-logs-in-your-organization)

## Scope and proof

P0 includes real issue evidence, SIE retrieval, bounded patch proposals, explicit approval, fresh browser assertions, ambiguity holds and an exportable run. P1 adds a retrieval baseline and portable evidence. Multi-repo crawling, automatic pushes, general WCAG conformance certification and automatic guessing of UI labels are outside the build.

Axe DevTools already offers accessibility testing and AI-guided fixes. Landmark's submission focuses on a reproducible chain from an actual upstream regression to the exact local patch a maintainer approved, followed by evidence for that specific semantic behavior. Human evaluation remains essential to broader accessibility claims. [Deque](https://www.deque.com/axe/devtools/web-accessibility/) · [W3C evaluation guidance](https://www.w3.org/WAI/test-evaluate/tools/selecting/)

Hypothesis: for each of the three bounded cases, the agent can reproduce the failure, propose the correct playbook, and pass a fresh browser verification after approval while preserving neighboring behavior. An unlabeled toolbar with absent intent must produce zero applied edits. Compare literal token overlap with SIE top-ranked playbooks on a small labeled report set and publish the denominator and limitations.
