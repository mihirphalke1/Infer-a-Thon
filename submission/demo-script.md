# Landmark demo

Allow about three minutes. Run the workbench using the [README](../README.md). For a live recording, start SIE first and open the workbench with `LANDMARK_SIE_URL` set. Read the mode chip before filming. The bundled cases also work in Recorded SIE mode, using exact saved model inputs and scores with real Chromium checks.

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:25 | Start on **Missing checkout heading**. Show the report, upstream PR, and engine mode. | “A design-system maintainer gets a report they have to reproduce and fix. Landmark replays three merged Bootstrap defects from their pre-fix HTML excerpts.” |
| 0:25–1:05 | Click **Analyze case**. Point to the failed level-one heading check, top SIE playbook, and `h2` to `h1.h2` change. Pause on **Approve & verify** before clicking it. | “Chromium sees the visible title at level two. SIE ranks the heading playbook first. The proposal changes the heading level and keeps the typography class. I approve this exact diff. Fresh Chromium now exposes one level-one heading and verifies the title typography and form controls.” |
| 1:05–1:35 | Choose **Current page on the wrong element**. Analyze, show the marker move, approve, and show the passed checks. | “The current-page marker starts on the list item. The repair moves it to the page-two link. The follow-up checks find one current-page marker and compare the link destinations and focus.” |
| 1:35–2:05 | Choose **Disabled navigation has no state**. Analyze, show the added attribute, approve, and show the passed checks. | “The visually disabled tab appears enabled in Chromium. The approved edit adds its disabled state and checks four neighboring tabs, the destination, and focus-related properties.” |
| 2:05–2:35 | Choose **Unnamed icon buttons** and analyze. Show the reproduced issue, first-ranked playbook, and abstention. | “Chromium detects two unnamed buttons. SIE recognizes the kind of problem. The buttons’ intended actions are unknown, so the run ends without a patch or approval control.” |
| 2:35–3:00 | Reopen a verified run through **History**. Expand **Tool activity** and click **Export JSON**. Point to **Download repaired HTML**. | “The three live runs passed 11 post-approval checks. The record ties the reproduction, model ranking, approval, and fresh browser result together. On eight hand-authored report paraphrases, SIE selected the expected playbook eight times and word overlap selected six.” |

[Live run records](evidence/live-runs.json) · [Ranking evaluation](../evaluation/results.json)

If using the default replay, say “Recorded SIE scores” when showing the engine. For a clean rehearsal, start the server with `LANDMARK_DATA_DIR="$(mktemp -d)"` alongside the selected inference settings.
