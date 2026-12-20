# Third-party notices

Landmark's own code is under the [MIT License](LICENSE). These parts belong to other people and keep their own licences.

| What | Where | Licence |
| --- | --- | --- |
| axe-core 4.10.3, © 2015–2025 Deque Systems, Inc. Unmodified. | `landmark/vendor/axe.min.js` | [MPL 2.0](landmark/vendor/axe-LICENSE). Source: https://github.com/dequelabs/axe-core/tree/v4.10.3 |
| ACT Rules test cases, W3C ACT Rules Community Group | `benchmark/act-cases.json` | W3C Software and Document licence, below |
| Bootstrap pages and excerpts, © 2011–2026 The Bootstrap Authors | `benchmark/pages/`, `cases/` | Code [MIT](cases/BOOTSTRAP-LICENSE), documentation [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| Bootstrap issue and pull request text, from GitHub | `evidence/history/` | Belongs to its authors. Used for search and comparison. |
| Playfair Display, Inter, JetBrains Mono | `web/fonts/` | [SIL Open Font License 1.1](web/fonts/LICENSE.md) |
| cobe 0.6.4 (globe) and phenomenon 1.6.0, © their authors | `web/vendor/` | [MIT](web/vendor/LICENSE.md) |
| Short quotes of picture descriptions from 14 public websites, with what each picture shows | `evaluation/swap-review.json` | Quoted to report our test. No pages or pictures are included. |

## Used, not included

- **The models Landmark calls through Superlinked SIE** (listed in the [README](README.md#superlinked-sie)) run on
  Superlinked's service or your own SIE server. None is in this repository. Their own licences apply.
- **The service extra** (`pip install ".[service]"`) installs psycopg 3 (LGPL-3.0) and PyJWT with cryptography (MIT,
  Apache-2.0 or BSD). The Docker image installs them on Microsoft's Playwright image (Apache-2.0), which contains
  Chromium.

Saved pages had their scripts, frames and event handlers removed and their stylesheets copied in. Each one names its
source in its first lines.

## W3C Software and Document licence

This software includes material copied from [ACT Rules test cases](https://act-rules.github.io/testcases.json).
Copyright © 2026 W3C® (MIT, ERCIM, Keio, Beihang). The test pages are unchanged. Only the cases for the seven rules
Landmark covers were copied, into one JSON file.

> This work is being provided by the copyright holders under the following license.
>
> By obtaining and/or copying this work, you (the licensee) agree that you have read, understood, and will comply with
> the following terms and conditions.
>
> Permission to copy, modify, and distribute this work, with or without modification, for any purpose and without fee
> or royalty is hereby granted, provided that you include the following on ALL copies of the work or portions thereof,
> including modifications:
>
> - The full text of this NOTICE in a location viewable to users of the redistributed or derivative work.
> - Any pre-existing intellectual property disclaimers, notices, or terms and conditions. If none exist, the W3C
>   Software and Document Short Notice should be included.
> - Notice of any changes or modifications, through a copyright statement on the new code or document such as "This
>   software or document includes material copied from or derived from [title and URI of the W3C document]. Copyright ©
>   [YEAR] W3C® (MIT, ERCIM, Keio, Beihang)."
>
> This work is provided "AS IS," and copyright holders make no representations or warranties, express or implied,
> including but not limited to, warranties of merchantability or fitness for any particular purpose or that the use of
> the software or document will not infringe any third party patents, copyrights, trademarks or other rights.
>
> Copyright holders will not be liable for any direct, indirect, special or consequential damages arising out of any
> use of the software or document.
>
> The name and trademarks of copyright holders may NOT be used in advertising or publicity pertaining to the work
> without specific, written prior permission. Title to copyright in this work will at all times remain with copyright
> holders.

Full licence: https://www.w3.org/copyright/software-license-2023/
