# gh-466 build — group 3 (Webapp and tracked bundle)

## Changed files
- `webapp/src/components/session/SessionTimeline.tsx` — `read_image` -> `explore_workspace` in `KNOWN_TOOL_NAMES`, `friendlyToolName` (`explore_workspace: "Explore"`), `categorizeTool` `read` list, and the `inspectedImages` gallery filter. Gallery condition unchanged (`result.path` + `result.mime_type`), so text reads (string `result`) never qualify.
- `webapp/src/components/session/ToolResult.tsx` — removed `ReadImageToolResult` and its branch; removed the helpers it alone used (`FileImageIcon` import, `KV_CLASSES`, `formatBytes`). `explore_workspace` uses the generic card.
- `webapp/src/components/settings/ModelProfileModal.tsx` — option `{ id: "read", label: "Read", description: "Read files, search workspace content, and view images." }`.
- `webapp/src/components/settings/ModelProfilesSettingsSection.tsx` — label map key `read: "Read"`.
- Tests:
  - `webapp/src/components/session/SessionTimeline.test.tsx` — all `read_image` fixtures -> `explore_workspace`, "Inspect image" row labels -> "Explore". The mixed tool-card test now checks the image read on the generic card (`"mime_type": "image/jpeg"` JSON) instead of the removed "2.0 KB" description. Two new tests: an `explore_workspace` image result (`arguments { pattern, target: "read" }`, `result { path, mime_type, byte_count }`) shows a thumbnail in the "Inspected images (1)" listbox, and an `explore_workspace` text result (string `result`) shows no gallery. Added `within` to the import.
  - `webapp/src/components/settings/SettingsPage.test.tsx` — `read-image` -> `read`, "Read image" -> "Read".
  - `webapp/src/sessionTimelineProjection.test.ts`, `webapp/src/components/session/SessionPage.test.tsx`, `webapp/src/hooks/useLiveSessionEvents.test.tsx` — fixture renames.
- `src/pbi_agent/web/static/app/**` — rebuilt bundle: `index.html` changed; chunks BoardPage, DashboardPage, RunDetailModal, SessionPage, SettingsPage, index (js and css) got new hashes, and the old files were removed by the build. The CSS hash changed because the classes only `KV_CLASSES` used are gone.

## Deviations from the plan
- The plan mentions existing `SessionTimeline.test.tsx` gallery tests. None existed that use `inspectedImages` (gallery behavior was covered only by `ToolImageGallery.test.tsx`), and no test asserted "Ready for model context". So I added the image-in-gallery test along with the planned text-result case. Nothing else differs from the plan.

## Bun version for the bundle
- Local `bun --version` = 1.4.5, so the build was run through `bunx bun@1.4.4`.
- `bunx bun@1.4.4 --version` printed `1.4.4`.
- Checked that the inner `bun` in the `web:build` script (`bun --bun vite build ...`) resolves to 1.4.4 under `bunx bun@1.4.4`:

```text
$ bunx bun@1.4.4 exec 'bun --version; which bun'
1.4.4
/home/drod/.bun/install/cache/.bunx-1000/bun@1.4.4/node_modules/.bin/bun
$ bunx bun@1.4.4 --bun -e 'console.log("runtime", Bun.version, process.execPath)'
runtime 1.4.4 /home/drod/.bun/install/cache/.bunx-1000/bun@1.4.4/node_modules/bun/bin/bun.exe
```
- So `bunx bun@1.4.4 run web:build` ran Vite under Bun 1.4.4 (`--bun`, not Node), and the plan's fallback command was not needed. `bun.lock` and `package.json` were not changed.

## Checks

```text
$ bun run test:web
 Test Files  61 passed (61)
      Tests  899 passed (899)
exit 0

$ bun run lint
$ eslint webapp/src webapp/vite.config.ts
exit 0

$ bun run typecheck
$ tsc -p webapp/tsconfig.json --noEmit
exit 0

$ bunx bun@1.4.4 run web:build
✓ built in 964ms
(only the existing >500 kB chunk-size warning)
exit 0

$ git status --short src/pbi_agent/web/static/app
 D assets/BoardPage-bEJDqA7M.js
 D assets/DashboardPage-DYMffkxf.js
 D assets/RunDetailModal-CKOdXPR5.js
 D assets/SessionPage-BmlT1Qp9.js
 D assets/SettingsPage-CVpYT0Vr.js
 D assets/index-DZy8K6tR.js
 D assets/index-DzLjULXY.css
 M index.html
?? assets/BoardPage-AO592lJw.js
?? assets/DashboardPage-yrgZYOKY.js
?? assets/RunDetailModal-LUshUGY2.js
?? assets/SessionPage-HYidZhSA.js
?? assets/SettingsPage-Cknze2uh.js
?? assets/index-C4mJGgpv.js
?? assets/index-L3VV65vi.css
(paths shortened; all under src/pbi_agent/web/static/app/. Every changed chunk is a one-for-one replacement, and no stale files remain.)

$ rg -n -i "read[_-]image" webapp/src src/pbi_agent/web/static/app
(no output, exit 1)

$ rg -l "explore_workspace" src/pbi_agent/web/static/app
src/pbi_agent/web/static/app/assets/SessionPage-HYidZhSA.js
```

## Pending for group 4
- Full repo validation. This includes a second `bunx bun@1.4.4 run web:build`, which should produce no further diff in `src/pbi_agent/web/static/app`.
- Repo-wide `read[_-]image` sweep.
- Live check, including the web gallery thumbnail, the "Explore" row label, and "Read" in the Settings profile dialog.
- The new untracked bundle files must be `git add`ed along with the deletions at commit time.

build: checks-pass
