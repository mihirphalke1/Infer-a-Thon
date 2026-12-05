# References

## Event and inference

- The official problem brief specifies December 7 as the submission deadline, lists the three-case and proof requirements for Track 2, and supplies the README and license language. [Infer-a-Thon problem statements](https://docs.google.com/document/d/1WWQrRUKV_aTIXQmEFK6JAyJlaMu_EO0FhKWhgwlS-L8/edit)
- The organizer listings describe different seven-day build windows. Luma gives December 1–7 and Geek Room gives December 5–11, 2026. Luma also requires individual registration. The package plans to the brief’s December 7 deadline. [Luma organizer page](https://luma.com/f7ef30j2) · [Geek Room event listing](https://www.geekroom.co.in/event/infer-a-thon)
- Landmark uses the official Superlinked SIE server for local reranking. The capture includes the runtime, model revision, ordered inputs, and raw responses. [SIE](https://github.com/superlinked/sie) · [SIE Server 0.11.6](https://pypi.org/project/sie-server/0.11.6/) · [Pinned model checkpoint](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2/tree/c5ee24cb16019beea0893ab7796b1df96625c6b8) · [Local capture notes](../evidence/sie/README.md)
- The sponsor cookbook contains example applications using SIE and serves as background for the track. [Superlinked Cookbook](https://github.com/superlinked/cookbook)

## Historical cases

The catalog identifies each original source path, pre-fix revision, line range, and full upstream source digest. The notice explains the scope and adaptation of the Bootstrap examples. The unnamed toolbar is an original synthetic challenge. [Case catalog](../cases/catalog.json) · [Attribution and license](../cases/NOTICE.md)

| Case | Source |
| --- | --- |
| Checkout heading | [Bootstrap PR #40619](https://github.com/twbs/bootstrap/pull/40619) |
| Current page on the wrong element | [Bootstrap PR #43040](https://github.com/twbs/bootstrap/pull/43040) |
| Disabled navigation has no state | [Bootstrap PR #38827](https://github.com/twbs/bootstrap/pull/38827) |

## Prior art and local evidence

- Axe DevTools offers accessibility testing and AI-guided fixes. Landmark’s demonstrated workflow pairs a reviewed HTML diff with source provenance and per-defect evidence from before and after in Chromium. [Deque Axe DevTools for Web](https://www.deque.com/axe/devtools/web-accessibility/)
- W3C describes the role of accessibility evaluation tools alongside human evaluation. The browser assertions here cover specific symptoms and neighboring behavior in the excerpts. [W3C guidance on evaluation tools](https://www.w3.org/WAI/test-evaluate/tools/selecting/)
- The workflow proof harness uses the accepted upstream lines as expectations. The app ranks and applies its own bounded playbooks. The ranking comparison uses a separate set of eight synthetic reports and a Jaccard word-overlap baseline. [Proof harness](../scripts/prove.py) · [Live run records](evidence/live-runs.json) · [Labeled reports](../evaluation/reports.json) · [Ranking results](../evaluation/results.json)
