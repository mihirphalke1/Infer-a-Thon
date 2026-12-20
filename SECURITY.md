# Security

Please report a vulnerability privately through **Security → Report a vulnerability** on the GitHub repository. Don't
open a public issue. Include the steps to reproduce it.

## What Landmark protects against

- **Opening a stranger's website.** The page runs in a separate process with none of your environment variables, a
  temporary home folder, and Chromium's own sandbox on. Its only way out is a proxy that refuses private, local and
  reserved addresses and connects to the exact address it checked. Only read requests are allowed. Downloads, pop-ups
  and sockets are off, and time, data and connections are limited. The folder is deleted afterwards.
- **Checking a saved page.** Scripts never run, and the browser is offline.
- **Changing code without permission.** Approval is tied to a fingerprint of the exact change. Landmark writes only
  inside its own data folder. An agent using MCP can't approve unless the person starts it with `--allow-approve`.
- **Other sites using your local server.** It listens on 127.0.0.1 only and refuses requests from other origins.
- **Testing a site's forms.** Forms are tried empty with the page's own submission cancelled, and the sandbox aborts
  every request that isn't GET, HEAD or OPTIONS, so nothing is submitted.
- **Page text steering an AI agent.** Before text from a page reaches an agent over MCP, Landmark screens it with
  patterns and SIE's GLiNER2.5-Decide model and withholds anything that reads like instructions to the agent.
- **Visitors' personal details in reports.** Reports on live sites from the hosted service have email addresses, phone
  numbers and street addresses removed (SIE's pii-redact model, with patterns as the fallback).

## The hosted service

- **API keys** are stored only as SHA-256 hashes, each with an hourly limit on new checks. Keys travel in the
  `Authorization` header, never a cookie, so the API can allow any origin.
- **Websites** are opened by workers in the same sandbox as the local app, and private addresses are refused before a
  job is queued.
- **GitHub App webhooks** are accepted only with a valid `X-Hub-Signature-256` for the configured secret. GitHub sets
  that algorithm. The App asks only for deployments (read) and commit statuses (write). It never sees code.
- **Reports from the App** have no key: each is readable by anyone with its link, a random id (122 bits) posted on the
  commit. Don't use the App on a repository whose preview pages are secret.
- **Site history** is readable only with the key that made the checks. Page addresses are stored without their query
  string or fragment, where tokens often sit. The public badge uses only pages the service fetched itself, never Lens
  captures, which can come from signed-in pages.
- **Containers** run Chromium with `LANDMARK_CHROMIUM_SANDBOX=0`, because containers don't grant the privileges its
  sandbox needs; the container is the boundary. The API listens on all interfaces inside the container.

## Landmark Lens (browser extension)

Lens sends the page you are looking at (its HTML, styles and pictures) to the Landmark app on your computer
(`http://127.0.0.1:4173`, or another address you set). It has no API key and talks to no hosted service. The local app accepts a
request from a browser extension's origin only on `/api/captures`, which makes a report and changes nothing; every
other change still has to come from the app's own page. A web page can't claim an extension's origin. If you're signed in, that includes what you can see, such as your name or order. Point it only at a
Landmark you run yourself. It runs only when you click it (`activeTab`), and it fetches styles and pictures without your
cookies.

## Check with Landmark (bookmark)

The bookmark runs on the page you're on only when you click it. It opens the Landmark app on your computer and sends
the page's HTML, styles and up to eight pictures to that window by `postMessage`, aimed at the app's own origin. The
app accepts a page only from the window that opened it, only when the page's address matches the sender, and checks
nothing until you press **Check this page**. Styles and pictures are fetched without your cookies. If you're signed in,
the HTML includes what you can see, and it goes only to Landmark on your computer. If the window can't be reached,
the bookmark saves the page as a file on your computer instead.

A page's own rules can stop the bookmark reading stylesheets kept on another server. Landmark then asks for those
same public stylesheet files once, from this computer, without cookies: only `http` and `https` addresses on normal
ports that resolve to public addresses, at most 40 files, 3 MB each and 12 MB in all, with no retries. A file a
server refuses stays missing, and the report says colors weren't checked.

## See it

The **See it** view shows a checked page inside the app. The page is served with its own policy
(`Content-Security-Policy: sandbox; default-src 'none'`, with only inline and `https:` styles, pictures and fonts)
and framed with an empty `sandbox` attribute, so its scripts, forms and plugins don't run and it can't reach the app.

## What it doesn't protect against

- **A browser bug that breaks out of Chromium's sandbox.** Landmark narrows what such code could reach but isn't a
  virtual machine. For hostile pages, run Landmark inside one.
- **Someone already using your computer.** The local server has no login.
- **Every hidden instruction.** The screen catches common phrasings, not all of them, and reports and the workbench
  still show page text to people. An agent should still treat page text as data. The one language model Landmark
  calls on a page (SIE's vision model, to draft a picture description) only returns text that a person checks.

`LANDMARK_CHROMIUM_SANDBOX=0` turns Chromium's sandbox off. Use it only inside a container.
