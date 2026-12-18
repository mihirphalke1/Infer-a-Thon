# Source tracing for React (experiment)

Landmark writes fixes for plain HTML because what the browser shows is the file, line for line. A React
app is different: one component can draw 40 buttons, and the browser can't say which line of `.tsx`
made an element. This experiment tests a way round that.

`landmark-stamp.mjs` is a Vite plugin for test builds. While the app is built, it adds two attributes
to each JSX tag:

- `data-lm-src`: the file and line of the tag itself, when it's a plain HTML tag written in the app;
- `data-lm-use`: the file and line where a component was used, when the tag is inside a library.

Landmark can then find a problem in the browser, read which line made the element, and point there.

## Result

On [shadcn-admin](https://github.com/satnaing/shadcn-admin) (MIT, commit `de00d9a`), 21 pages, from
the production build at 1280 by 900:

| Elements on screen | Traced to a source line | To the exact line with the tag |
| ---: | ---: | ---: |
| 2,788 | 2,677 (96%) | 1,673 (60%) |

The rest come from libraries with no source line in the app. Saved in
[evaluation/stamp-trace.json](../../evaluation/stamp-trace.json).

**Limits.** One app. Only what shows on load: menus and dialogs that open on a click aren't counted.
Landmark doesn't yet use these lines to write React fixes. That, with a rebuild to prove each fix, is
the next step.

## Repeat it

Keep the copy of the app outside this repository.

```
git clone https://github.com/satnaing/shadcn-admin app && cd app
git checkout de00d9aecf83d50a2aba9770fdf25c4811b39281
pnpm install && pnpm add -D @babel/parser
cp PATH/TO/Infer-a-Thon/experiments/stamp/landmark-stamp.mjs .
# in vite.config.ts: import { stamp } from './landmark-stamp.mjs' and put stamp() first in plugins
npx vite build && npx vite preview --port 5199
```

Then, from this repository:

```
.venv/bin/python experiments/stamp/measure.py --base http://localhost:5199 --out evaluation/stamp-trace.json
```
