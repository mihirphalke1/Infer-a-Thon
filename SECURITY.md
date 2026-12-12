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

## What it doesn't protect against

- **A browser bug that breaks out of Chromium's sandbox.** Landmark narrows what such code could reach but isn't a
  virtual machine. For hostile pages, run Landmark inside one.
- **Someone already using your computer.** The local server has no login.
- **Instructions hidden in a web page.** Landmark uses no language model on page checks, but an AI agent reading a
  report over MCP could be misled by the page's text. Treat that text as data.

`LANDMARK_CHROMIUM_SANDBOX=0` turns Chromium's sandbox off. Use it only inside a container.
