# Sample pages

Real-site copies were made on 2026-12-12: scripts, frames and event handlers removed, stylesheets copied in, nothing
else changed. Each file starts with a comment naming its source. To save another page:
`python -m scripts.snapshot_page out.html --url https://example.com --license "…"`. Only add pages whose licence allows it.

- `newsletter.html`: made up for this project.
- `bootstrap-checkout.html`: https://getbootstrap.com/docs/5.2/examples/checkout/ (Bootstrap docs, MIT licence).
  The v5.2 page still has the missing main title that Bootstrap fixed for v5.3 in pull request #40619.
- `semantic-ui-forms.html`: https://semantic-ui.com/collections/form.html (Semantic UI docs, MIT licence).
- `gov-uk.html`: https://www.gov.uk/. Contains public sector information licensed under the Open Government Licence v3.0.
- `aakanksha-portfolio.html`: https://www.aakankshasingh.tech/, the author's own site, rendered in Chromium first
  because it builds its HTML with JavaScript.
