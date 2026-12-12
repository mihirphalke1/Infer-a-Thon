# Benchmark

Run it with `make benchmark`, or press **Run the benchmark** on the Metrics tab. It is offline and takes under a
minute. Results are saved in [evaluation/benchmark.json](../evaluation/benchmark.json).

| Measurement | Input | Who wrote the answers |
| --- | --- | --- |
| Finding | `act-cases.json`: 123 test cases for seven rules | W3C's ACT Rules Community Group marks each case passed, failed or inapplicable. Landmark and axe see the same files. |
| Fixing | `pages/`: six Bootstrap 5.3 pages with every label disconnected | Bootstrap. The page's original code says which label belongs to which field. |
| Holding back | `traps.json`: 12 forms where the right label can't be known | **Us.** Any automatic fix counts as wrong. |
| Suggested colors | The failing contrast cases and the six pages | axe measures each page again after the change. |

Three of the 123 cases need the page's own scripts. Landmark never runs those, so they are left out for both tools.

**Read the finding score with care.** Our first run found 33 of 44 problems with 5 false alarms. We then improved the
checks using what we learned from the same cases, so today's score shows that Landmark passes these tests. It doesn't
predict the score on websites it has never seen. The fixing test has the same limit: the rules were refined while
looking at these pages. A held-out set is the next step.

`python -m scripts.fetch_benchmark` downloads the inputs again. Licences: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
