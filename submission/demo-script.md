# Landmark: script for the final (20 December, Google Meet)

One run of 7½ minutes: slides, the live demo and the Evaluation tab, in one table, then questions. The slides are in [landmark-final.pptx](landmark-final.pptx). Mihir drives the laptop.

The older [demo.mp4](demo.mp4) shows the round-2 build. Use it only if nothing else works.

## Before the call

Set these up in one window with large fonts, and share only that window.

| What | How | Check |
| --- | --- | --- |
| Landmark app | `set -a; . ./.env; set +a; make dev`, then open http://127.0.0.1:4173 on the home page (the call opens there) | The header chip says **Live SIE Serverless**. Click **Heard**, then **Listen**, once: you hear Chrome's voice. |
| Our test shop page | In the app, **Try it live** → **An HTML file** → **Sports shop** → **Check my page** | The page shows four products: a shoe, a bottle, a cap and a backpack. The bottle and cap descriptions are swapped on purpose. |
| Landmark Lens | Chrome → `chrome://extensions` → turn on **Developer mode** → **Load unpacked** → choose `extension/`. Pin it from the puzzle-piece menu. No key needed: it talks to the app on 4173. | Click it on the test shop: the report opens in the app |
| Claude Code | `claude mcp add landmark -- .venv/bin/python -m landmark.mcp_server` in this folder | `/mcp` lists landmark with 13 tools |
| GitHub pull request | Open https://github.com/aakanksha-singh-hub/landmark-action-test/pull/3 in a tab. Don't click **Commit suggestion** before the demo. | It shows run 1: the 13-problem comment, one suggestion and the line-5 comment |
| Backups | A saved run of the shop page and of one real site, under **Past checks** on Try it live. The **Evaluation** tab, for questions about numbers. These slides. | Open each one once before the call |

Practise Lens on one site the judges might name, such as amazon.com, before the call.

## The 7½-minute run

Hard limit: 7:30. Spoken words are about 150 a minute, so every block is sized to its time. **A** is Aakanksha, **M** is Mihir. Swap any row if you like.

| Time | Who | Show | Say |
| --- | --- | --- | --- |
| 0:00 | A | Slide 1: Landmark, Team Sunshine, Track 2, our names | "Hello everyone, and greetings of the day. We're Team Sunshine, in Track 2, Agentic Engineering, and we're here to present Landmark." |
| 0:10 | A | Switch to Landmark's home page, the **One shop page, two ways** card, on **Seen** | "Let me start with a scenario. A shop page: a steel bottle, its price, a heart to save it, a card field and a button to pay. I'm describing it in detail for a reason." |
| 0:25 | A | Click **Heard**, then **Listen**. Let it read to the end (about 10 seconds). | "Now the same page, through a screen reader." *(It plays.)* "The bottle is a baseball cap. The heart and the pay button are both just 'button'. Which one pays? A screen reader reads the code, not the screen. When a team forgets accessibility, it tells people the wrong thing. For them the page isn't broken. It's lying, and it still looks perfect to the team that built it." |
| 1:00 | M | Slide 2: the problem | "One in six people lives with a disability. 95.9% of the top million home pages have failures a tool can find, and they ship anyway, because the page looks fine to the people who built it. It costs businesses too: 2,045 lawsuits in the US in six months. So we built what's missing: a pre-production check that catches these mistakes before release, proves every fix with evidence, and keeps a person in control. Not another list of 300 warnings." |
| 1:35 | M | Slide 3: five things | "Landmark does five things. It uses the page the way disabled people do: it tabs through every control, shrinks the page to a phone, widens the text spacing, turns on reduce motion and sends forms empty without submitting them. It checks that names are true, which no scanner does. It says what to fix first. It writes the fixes that are certain, a person approves each one, and a fresh browser proves it. And it runs wherever code ships." |
| 2:10 | M | Slide 4: the eight SIE models | "Rules do what rules can. Every judgement that needs a model goes to Superlinked SIE: eight models, each making exactly one decision. SigLIP checks a picture against its description, and Qwen3.8 drafts a better one only if SigLIP agrees. GLiClass ranks which problem blocks checkout. GLiNER2.5-Decide screens page text for hidden instructions to AI agents, and PII-redact removes personal details from reports. Arctic and the Qwen3 reranker find the team's past fixes. And Kokoro reads the page aloud. Every one has a fallback: if SIE is down, Landmark says so. It never guesses." |
| 2:50 | M | Slide 5: safety and standards | "It's built so a wrong guess never reaches your page. No code comes from a model: fixes come from fixed rules. Every fix is tried in a fresh browser before it's saved. When it can't know the answer, it stops and asks a person. Live sites are only read, never changed. And every check maps to the W3C's WCAG 2.2, the standard the law points to: the US Justice Department's 2024 ADA rule and the European Accessibility Act both use WCAG 2.1 AA, which 2.2 builds on." |
| 3:25 | M | Chrome: amazon.com. Click the Lens icon, then **Check this page**. | "Now live. This is amazon.com. Lens checks the tab we're on, in our own browser, so there's nothing to get round. Each person runs Lens in their own browser and sends the page to their own Landmark, so a thousand users means a thousand small Landmarks, not one busy server. And because it checks the page the browser already shows, it works on any site, React apps and pages behind a login included, with nothing scraped." |
| 4:00 | M | The report opens. Scroll to **Fix these first**. | "Instead of 300 problems in a row, it ranks them by what they block, like checkout or sign-in. That ranking is SIE's GLiClass model." |
| 4:10 | M | **Try it live** → **An HTML file** → **Sports shop** → **Check my page**. Show the fixes, tick them, approve. | "For a site's own HTML file, Landmark goes further and writes the fixes. Here's that same shop page. It found the bottle described as a cap, and the two nameless buttons. Each fix has a tickbox. I approve them, and a fresh browser checks every fix before anything is saved." |
| 4:40 | M | Stay on the result. | "Fixes are for HTML today, where we can prove which line made each element. React is next: our plugin tags every element with the line that made it. On an open-source React app, 96% of elements traced to a source line, 60% to the exact line. It's in our repo." |
| 5:00 | M | Claude Code, with one question ready: "Check web/samples/sports-shop.html with landmark and explain the first problem." | "It also runs where code is written. A coding agent calls Landmark over MCP. The agent can't approve its own change; a person does. And Landmark also runs in GitHub Actions on every pull request, with one-click fixes." |
| 5:25 | M | Stay on the answer. | "That's our path to more users: the Action today, one file per repo; then the GitHub App, one click per team, covering every repo; then Lens connected to our hosted service, for teams that don't want to install anything." |
| 5:40 | A | **Evaluation** tab: the scores table | "Does it work? Tests 1 and 2 use answers we didn't write: W3C's test pages and Bootstrap's own code. Finding problems: F1 96%. Fixing labels: 95%, with 100% precision, so zero wrong fixes. And on 21 real websites we never tuned on, 94% of its flags were real problems." |
| 6:00 | A | Scroll to **What Superlinked SIE adds** | "SIE makes it smarter: on 67 real bug reports, it put the right past fix first 70% of the time. Keyword search: 57%." |
| 6:10 | A | Scroll to **What other checkers don't do** | "And three things other checkers don't do. It writes the fix and proves it: 132 labels fixed, 0 wrong. It checks that words are true: it caught 91 of 135 descriptions that belonged to another picture. And it knows when to stop: 12 of 12 forms where the right fix can't be known were left for a person." |
| 6:40 | A | Slide 6: close | "Before a page ships, Landmark uses it the way 1.3 billion people do, and proves every fix. Our ask: launch it with Superlinked as an SIE reference agent, credits to deploy the hosted service, and introductions to two or three teams who'll run it on real releases. Thank you." |
| 7:05 | | | 25 seconds spare, for pages loading. |

**If you're running late:** cut the GitHub Actions sentence at 5:00, then the line on what SIE adds at 6:10. Don't cut the closing.

**The deck needs 6 slides:** 1 title, 2 the problem, 3 five things, 4 the eight SIE models (one slide, every model and its job), 5 safety and standards, 6 the close. The demo and the Evaluation tab are shown live between slides 5 and 6.

If Wi-Fi or SIE fails, open the saved runs under **Past checks** and say so plainly: "This is a run we saved earlier." If amazon.com blocks or is slow, use the saved Amazon run.

## If asked

- **Did you deploy it?** No. It's ready to deploy on Cloud Run: the Docker image, the Cloud Run script and the GitHub App code are written and tested locally.
- **How do you know it works?** Open the **Evaluation** tab. Three tests, each with its counts, its scores and a command to repeat it. Tests 1 and 2 use answers set by W3C and Bootstrap, not us. Test 3 is 21 real websites we never tuned on, with every flag checked by hand on the live site: 331 of 353 were real. Real sites have no answer key, so that test measures precision only.
- **Does it work on pages you didn't tune on?** On 21 real sites we hadn't tuned on, 331 of 353 flags were real problems, checked by hand. On new W3C test pages, our sound and language checks raised false alarms. Those two are our weakest checks, and we're working on them.
- **Why is the picture check's F1 only 76%?** It misses about a third of the wrong descriptions (recall 67%), mostly where two pictures look alike. When it does flag one, it's right 87% of the time. A person confirms every change.
- **Has the GitHub Action or App run on GitHub?** The Action has, on our test repository: pull request #3 at aakanksha-singh-hub/landmark-action-test shows it. It needs `runs-on: ubuntu-24.04`, because Playwright can't install Chromium on Ubuntu 26.04 yet. The App hasn't: it's tested locally with signed GitHub events, and needs the hosted service deployed first.
- **Can Lens send pages to the hosted service?** Not yet, and it's our next step. Today Lens sends the page to the person's own Landmark on their computer, so no key is needed. The hosted service is shared, so every request carries an API key (`Authorization: Bearer <key>`, made with `landmark.service keys create NAME`). The key says which team sent the check and keeps each team's results apart, caps it at 200 new checks an hour, and can be turned off if it's misused. That side is built. To connect Lens, we'll add a key box to its settings and send pages to the hosted address (`/v1/captures`) instead of the local one (`/api/captures`).
- **What if a worker crashes mid-check?** The job stays in Postgres. After 5 minutes it goes back in the queue for another worker, up to three tries. After three, it's marked failed with a reason.
- **Did you try Lens on amazon.com?** Lens has been tested only by script, on our own test page. Say this before trying it live.
- **What if SIE is down?** Every SIE step has a fallback, or Landmark stops and says so. It never guesses.
- **Does it change sites it only visits?** No. Forms are sent empty with submission cancelled, and the sandbox blocks every request that isn't a read.
- **Can the AI write code?** The certain fixes are rules, not AI. AI drafts words, such as a picture description, for a person to confirm.
- **What's the false-alarm rate on the picture check?** 14 of 218 untouched pictures were flagged. We checked each one: 10 were real mistakes, 2 vague, 2 false alarms.
- **Why SIE, and not one big chat model?** Each decision needs a score we can set a threshold on and measure. SigLIP gives a number for how well a picture fits its words; a chat model gives an opinion. Small models, each doing one job, are quick enough to run on every release. SIE gives us all eight behind one key, with no GPUs to run.
- **What did you learn about SIE?** Serverless says "busy" when we send many calls at once, so we send encodes one at a time and at most three reranks at once. Every step has a fallback, or Landmark stops and says so. The gliguard model rated prompt injections "safe", so we use GLiNER2.5-Decide for that instead. We're happy to share all of this with the SIE team.
- **Why not links and headings too?** We tried. On the swap test they flagged too many correct names, so they're off by default.
