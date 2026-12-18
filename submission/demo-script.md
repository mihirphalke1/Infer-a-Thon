# Landmark: script for the final (20 December, Google Meet)

About 7 minutes of talking plus a 3-minute live demo, then questions. The slides are in [landmark-final.pptx](landmark-final.pptx). Each slide's speaker notes give the same words. Mihir drives the laptop for the demo. Aakanksha narrates.

The older [demo.mp4](demo.mp4) shows the round-2 build. Use it only if nothing else works.

## Before the call

Set these up in one window with large fonts, and share only that window.

| What | How | Check |
| --- | --- | --- |
| Landmark app | `set -a; . ./.env; set +a; make dev`, then open http://127.0.0.1:4173 | The header chip says **Live SIE Serverless** |
| Our test shop page | In the app, **Try it live** → **An HTML file** → **Sports shop** → **Check my page** | The page shows four products: a shoe, a bottle, a cap and a backpack. The bottle and cap descriptions are swapped on purpose. |
| Landmark Lens | Chrome → `chrome://extensions` → turn on **Developer mode** → **Load unpacked** → choose `extension/`. Pin it from the puzzle-piece menu. No key needed: it talks to the app on 4173. | Click it on the test shop: the report opens in the app |
| Claude Code | `claude mcp add landmark -- .venv/bin/python -m landmark.mcp_server` in this folder | `/mcp` lists landmark with 13 tools |
| Backups | A saved run of the shop page and of one real site, under **Past checks** on Try it live. The **Evaluation** tab, for questions about numbers. These slides. | Open each one once before the call |

Practise Lens on one site the judges might name, such as amazon.com, before the call.

## Talk

| Time | Slide | Who | Say |
| --- | --- | --- | --- |
| 0:00 | 1 | Aakanksha | Play five seconds of **Hear the whole page** on the shop page. Then: "This is a checkout page, as a blind shopper hears it. Button, button, link, image. Which one is Pay? The page looks perfect to the team that built it. That's the problem we work on." |
| 0:40 | 2 | Aakanksha | "One in six people lives with a disability. 95.9% of the top million home pages have failures a tool can find, and they ship anyway, because the page looks fine to the people who built it. It costs businesses too: 2,045 lawsuits in the US in six months, and a quarter of those sites already had an overlay widget. The Racket example is real: Decathlon's site describes a photo of running tights as 'Racket'. We found it with our own test." |
| 1:25 | 3 | Mihir | "Teams have three options today, and each stops short. Scanners find part of it and hand you a list of 300 things. Overlay widgets don't change the code at all; the FTC made accessiBe pay a million dollars. AI fixers write code nobody has checked. What's missing is a check you can run before every release." |
| 2:00 | 4 | Mihir | "Landmark does five things. It uses the page the way disabled people do: it tabs through every control, shrinks the page to a phone, widens the text spacing, turns on reduce motion and sends forms empty without submitting them. It checks that names are true, which no scanner does. It says what to fix first. It writes the fixes that are certain, a person approves each one, and a fresh browser proves it. And it runs wherever code ships. Rules do what rules can. Every judgement that needs a model, like whether a description is true or which problem blocks checkout, goes to Superlinked SIE." |
| 2:40 | 5 | Both | The live demo, below. |
| 5:40 | 6 | Aakanksha | "Superlinked SIE is the engine under every judgement Landmark makes. One key gives us eight models across all four SIE jobs, and each model makes exactly one decision. Encode: SigLIP checks a picture against its description. That's how we caught 91 of 135 wrong ones. Generate: Qwen3.8 drafts a better description, and we keep it only if SigLIP agrees. Score: Arctic and the Qwen3 reranker find the team's past fix, first time 70% of the time, against 57% for keyword search. Extract: GLiClass ranks what blocks checkout, GLiNER screens page text for hidden instructions, and a PII model cleans reports. Kokoro reads the page aloud. Every step has a fallback. Where a model didn't help, like a guard model that called injections safe, we measured it and left it out." |
| 6:30 | 7 | Aakanksha | "This is the part no scanner does, and SIE is what makes it possible. Scanners ask whether a picture has a description. We ask whether it's true. Nobody has a labelled set of wrong descriptions, so we built a test without writing any answers: we took real descriptions from 24 sites and swapped them. It caught 50 of 85 descriptions swapped within a page, and 41 of 50 taken from another website. That's 91 of 135, the number on our Evaluation tab. Then we looked at every untouched picture it flagged: 10 of 14 were real mistakes on those live sites, like IKEA's shoe rack described as a storage unit. Two were false alarms. We publish the whole curve. The link and heading checks failed this test, so we switched them off." |
| 7:15 | 8 | Mihir | "Every number here has a command in the README that repeats it, and where we could, someone else set the answers. No wrong label fixes. It holds back on every unclear form. SIE finds the real past fix 70% of the time, against 57% for keyword search. The Evaluation tab scores our three tests the standard way: F1 is 96% for finding problems and 95% for fixing labels, and on 21 real websites we never tuned on, 94% of its flags were real problems. What this doesn't show: we tuned on the W3C cases, the picture check still misses about a third of wrong descriptions, and the new keyboard, zoom and motion tests don't have a public benchmark yet." |
| 7:50 | 9 | Mihir | "You asked about scale. The same Docker image runs the API and the workers. Workers take jobs from Postgres, so adding workers adds speed: 13 pages a minute with one, 27 with two, 47 with four, with no failures, measured in containers on one laptop. Testing this found two real bugs, which we fixed. It's ready to deploy on Cloud Run: the script is checked with a dry run, and we haven't run it on Google Cloud yet. We'd rather say that than pretend." |
| 8:30 | 10 | Aakanksha | "Front-end teams and developers with coding agents use it, and that part is free and open source, so it spreads. Agencies with many client sites and design-system teams pay for the hosted service, history, the GitHub App and conformance drafts. A price per site per month is our plan; we haven't tested it yet. Analysts put the market at about 0.9 billion dollars this year. For Superlinked, Landmark is a working reference agent that uses every SIE job, each one measured." |
| 9:10 | 11 | Mihir | "Before a page ships, Landmark uses it the way 1.3 billion people do, and proves every fix. Our ask: launch it with Superlinked as an SIE reference agent, so any SIE customer can see all four jobs working in one real product, credits to deploy the hosted service, and introductions to two or three teams who'll run it on real releases. Thank you." |

## Live demo (slide 5, about 3 minutes)

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | Ask a judge for a site. Open it in Chrome, click the Lens icon, then **Check this page**. | "Give us a site you use. Lens checks the tab we're on, in our own browser, so there's nothing to get round. Landmark then uses the page the way a keyboard or screen-reader user would." |
| 0:30 | Scroll to **Fix these first**. | "It doesn't give you 300 problems in a row. SIE's GLiClass model reads where each one is, such as checkout, sign-in or search, and ranks them by how badly they stop someone finishing what they came to do." |
| 1:00 | The line that says how many problems share a cause, and its list. | "Many problems come from one component. Fix it once and they all go." |
| 1:15 | Open the Sports shop run from **Past checks**. Point to **An image's description doesn't match the picture**. | "The bottle is described as a black baseball cap. Other checkers pass it, because a description exists. SIE's SigLIP model says the picture fits another description better, Qwen drafts a new one, and SigLIP checks the draft. A person still confirms it." |
| 1:35 | Press **Hear the whole page**, then **Hear it after the fix**. | "The voice is Kokoro, running on SIE. This is the same page before and after the fixes. You can hear the difference." |
| 1:45 | Open **See it**, choose **Screen reader only**, then **Red-green colour blind**. | "This is the shop for a blind visitor: button, image, button. And this is how someone with red-green colour blindness sees it. These are simulations, not a replacement for testing with people." |
| 1:55 | Open a page behind a sign-in, or the shop page, in Chrome. Click the Lens icon again. | "Because Lens runs in your own browser, it works on pages behind a login too. It shows the same ranking." |
| 2:15 | The report opens in Landmark. Point to **Download the report (.md)** and **Draft conformance report**. | "A draft conformance report, which a person must review, and a report for the team. In CI the same check writes SARIF for GitHub code scanning." |
| 2:30 | In Claude Code: "Check web/samples/sports-shop.html with landmark and explain the first problem." (Give it the file: `check_url` refuses addresses on this computer, on purpose.) | "Coding agents can call Landmark over MCP. SIE's GLiNER model screens page text for hidden instructions before the agent sees it, and the agent can't approve its own change." |

If Wi-Fi or SIE fails, open the saved runs in History and say so plainly: "This is a run we saved earlier."

## If asked

- **Did you deploy it?** No. It's ready to deploy on Cloud Run: the Docker image, the Cloud Run script and the GitHub App code are written and tested locally.
- **How do you know it works?** Open the **Evaluation** tab. Three tests, each with its counts, its scores and a command to repeat it. Tests 1 and 2 use answers set by W3C and Bootstrap, not us. Test 3 is 21 real websites we never tuned on, with every flag checked by hand on the live site: 331 of 353 were real. Real sites have no answer key, so that test measures precision only.
- **Does it work on pages you didn't tune on?** On 21 real sites we hadn't tuned on, 331 of 353 flags were real problems, checked by hand. On new W3C test pages, our sound and language checks raised false alarms. Those two are our weakest checks, and we're working on them.
- **Why is the picture check's F1 only 76%?** It misses about a third of the wrong descriptions (recall 67%), mostly where two pictures look alike. When it does flag one, it's right 87% of the time. A person confirms every change.
- **Has the GitHub Action or App run on GitHub?** Not yet. Both are tested locally against GitHub's documented formats, with signed test events.
- **Did you try Lens on amazon.com?** Lens has been tested only by script, on our own test page. Say this before trying it live.
- **What if SIE is down?** Every SIE step has a fallback, or Landmark stops and says so. It never guesses.
- **Does it change sites it only visits?** No. Forms are sent empty with submission cancelled, and the sandbox blocks every request that isn't a read.
- **Can the AI write code?** The certain fixes are rules, not AI. AI drafts words, such as a picture description, for a person to confirm.
- **What's the false-alarm rate on the picture check?** 14 of 218 untouched pictures were flagged. We checked each one: 10 were real mistakes, 2 vague, 2 false alarms.
- **Why SIE, and not one big chat model?** Each decision needs a score we can set a threshold on and measure. SigLIP gives a number for how well a picture fits its words; a chat model gives an opinion. Small models, each doing one job, are quick enough to run on every release. SIE gives us all eight behind one key, with no GPUs to run.
- **What did you learn about SIE?** Serverless says "busy" when we send many calls at once, so we send encodes one at a time and at most three reranks at once. Every step has a fallback, or Landmark stops and says so. The gliguard model rated prompt injections "safe", so we use GLiNER2.5-Decide for that instead. We're happy to share all of this with the SIE team.
- **Why not links and headings too?** We tried. On the swap test they flagged too many correct names, so they're off by default.
