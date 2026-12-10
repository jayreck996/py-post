ASSET LOG — md-post monorepo
INSTRUCTION FOR AI MODEL:

ALWAYS ADD NEW ASSET ENTRIES AT THE TOP, DIRECTLY BELOW THIS HEADER.

NEVER DELETE OR EDIT PREVIOUS ASSET ENTRIES.

REQUIRED FORMAT FOR EACH ASSET ENTRY:

## ASSET:{REDWOLF|ASIS|md-post} {YYYY-MM-DD HH:MM} → {CONTENT}

Use REDWOLF or ASIS for client-specific changes, md-post for changes that affect both clients or the shared repo infrastructure.

Per-client history is also maintained in REDWOLF/ASSET-2026Q4.md and ASIS/ASSET-2026Q4.md.

####### <!-- ANCHOR MARKER - ADD ALL NEW ASSET ENTRIES DIRECTLY BELOW THIS LINE, NEVER DELETE OR EDIT PREVIOUS ASSET ENTRIES-->

## ASSET:md-post 2026-12-10 → LinkedIn cache migrated from JSONL repo to LOG repo

**Why.** The LinkedIn fetch cache lived in a dedicated single-purpose `jayreck996/JSONL` repo as one `{slug}.jsonl` file per connection, appended indefinitely. Consolidated into the shared pipeline-log repo `jayreck996/LOG` as one file per client: `LOG/PY-POST/{CLIENT}/LOG.log`. Removes a dedicated repo from the GitHub App install list and bounds the cache size.

**New format.** `LOG.log` is append-nothing/replace-latest: one compact JSON line per slug, each line carrying an injected `slug` key. `fetch_linkedin_cache.py` now reads the existing file, overwrites the entry for each slug it successfully fetched this run, and preserves the prior entry for any slug whose fetch failed — then writes the whole file back. The file therefore holds exactly one line per slug forever (bounded), never grows unbounded, and stays well under GitHub's 1 MB Contents API limit.

**Code changes (py-post).** `fetch_linkedin_cache.py` (`append_entry` → `read_log`/`write_log` merge), `gen_posts.py` and `gen_pr_body.py` (per-slug file reads → single-file `load_log_entries` dict keyed by slug), `pipeline_config.py` (required-repos set and `linkedin_cache` validation now key on `log` not `jsonl`). All four workflows (`fetch-linkedin`, `generate-content`, `generate-media`, `update-tree-mermaid`): Worker token mint `repos=…,LOG,…`, "Check out LOG" step, and fetch-linkedin's publish step now commits `LOG/PY-POST/{CLIENT}/LOG.log`.

**Cross-repo + manual step.** Both `YML/PY-POST/{CLIENT}/YML.yml` configs updated (`repositories.log`, `files.linkedin_cache`, workflow repo lists). `LOG/PY-POST/{CLIENT}/LOG.log` seeded from the last entry per slug in the old JSONL repo. REMAINING MANUAL STEP: the py-post GitHub App must be granted access to `jayreck996/LOG` (Install App → repository access) so the Worker can mint installation tokens for it; until then fetch/generate runs fail at the LOG checkout. The old JSONL repo can be retired once a LOG-based run is verified.

## ASSET:md-post 2026-12-09 → Collaborator login fixed (GitHub App made public)

**Root cause identified.** The py-post GitHub App was set to **private** (owner-only). When collaborator `reckiereck` visited the OAuth authorize URL, GitHub returned 404 — private apps block the OAuth flow entirely for non-owners. This was confirmed via the collaborator's browser network log showing `GET /login/oauth/authorize?client_id=Iv23lioTN4kIcyRcuNYz → 404`. The previously added `scope=repo` fix was correct but irrelevant until this gate was opened.

**Fix applied.** The GitHub App was made **public** via Settings → Developer Settings → GitHub Apps → py-post → Advanced → "Make public". This allows any GitHub user to reach the OAuth authorization screen. Data access remains controlled at the Worker layer: the collaborator's user token is used to call the GitHub API; if the token cannot read `jayreck996/XLS` the Worker returns a 502. Making the app public does not expose any data.

**config.js files not tracked.** `REDWOLF/config.js` and `ASIS/config.js` exist locally (each sets a client-specific `window.__MD_REDWOLF__` / `window.__MD_ASIS__` sentinel) but are not committed to git, so the collaborator's browser logs a 404 for both. The `onerror="void 0"` on the script tags suppresses the error and the app functions correctly without them — client identity is derived from the URL hash, not from these files.

## ASSET:md-post 2026-12-09 → E2E pipeline verified; OAuth scope fix; PDF.js viewer; CONTENT_REPLACE default

**E2E pipeline verified.** fetch-linkedin ran successfully for both ASIS and REDWOLF (run `48003262103`). The `workflow_run` trigger fired generate-content automatically on completion (run `48004393299`) — both clients passed including Worker token minting and Mac mini generation. A second generate-content run (`48198620399`) was triggered after the CONTENT_REPLACE fix and also passed.

**CONTENT_REPLACE default fix.** `generate-content.yml` changed `CONTENT_REPLACE: ${{ github.event.inputs.replace }}` to `${{ github.event.inputs.replace || 'true' }}`. When triggered via `workflow_run` there is no input, so the old code appended rather than replaced the week's rows. The fix makes replace the default for all trigger paths.

**PDF viewer replaced with PDF.js.** The original Google Docs Viewer iframe showed an unwanted "Save to local computer" prompt. Replaced first with a bare `<iframe src="url">`, then replaced again with PDF.js (Mozilla, v3.11.174 from cdnjs). PDF.js fetches the PDF bytes in JavaScript and renders page 1 to a `<canvas>` element — no iframe, no Google dependency, no download prompt. Falls back gracefully (canvas stays blank, download link remains) if the fetch fails.

**OAuth scope fix for collaborator login.** The Worker's `/auth/login` handler never set a `scope` parameter on the GitHub OAuth authorize redirect. Tokens issued without scope can only read public repos; `jayreck996/XLS` is private, so collaborator sessions received a 404 from GitHub that the Worker returned as a 502. Added `scope=repo` to the authorize URL. Worker redeployed as version `6ff985d9`. Existing sessions need to be cleared and re-authorised to pick up the new scope. Collaborators also require direct access to `jayreck996/XLS` (at minimum read; write for feedback submission) — IMG and PDF repos are public so no additional access is needed for media previews.

**Node.js 20 deprecation annotation.** All workflow runs show a warning that `actions/checkout@v4` and `actions/setup-python@v5` target Node.js 20, which GitHub is deprecating. Not a blocker; fix is bumping to `actions/checkout@v5` and `actions/setup-python@v6` when convenient.

## ASSET:md-post 2026-12-08 → Credential cleanup; media type validation; multiline rules support

Removed `DATA_APP_PRIVATE_KEY` (secret) and `DATA_APP_ID` (variable) from GitHub Actions — both are now dead since the Worker handles all GitHub App token minting. `HF_TOKEN` was also removed as it had no remaining workflow references. Seven secrets remain, all actively used: the per-client URL and listener shared secret pairs for ASIS and REDWOLF, plus `SERVER_SHARED_SECRET` for Worker auth.

`validate_posts()` in `gen_posts.py` now enforces batch-wide media type coverage. Added `REQUIRED_MEDIA_TYPES = {"png", "jpg", "gif", "pdf", "mp4"}` and a check that all five appear across the six posts; a batch missing any type raises `ValueError` before writing to XLS.

`fetchYmlRules` in the Worker now handles YAML block scalars (`|` or `>`). It detects the block indicator, collects the indented lines, strips the common indentation prefix, and joins them. Single-line and quoted values fall through to the original regex.

## ASSET:md-post 2026-12-08 → CF Access service token headers added to all Mac mini workflow steps

`pipeline_config.py` now emits `secret_cf_access_client_id` and `secret_cf_access_client_secret` from the `config.secrets` block of each client's YML.yml. All three Mac mini caller steps — "Fetch LinkedIn snapshots" in fetch-linkedin.yml, "Generate posts via Mac mini" in generate-content.yml, and "Generate media via Mac mini" in generate-media.yml — now pass `CF_ACCESS_CLIENT_ID` and `CF_ACCESS_CLIENT_SECRET` as env vars. Both scripts (`fetch_linkedin_cache.py` and `gen_posts.py`) already conditionally sent these headers but received empty strings because the workflow env block was missing the bindings. The fix is a no-op while the secrets are blank or absent; to activate, add `cf_access_client_id` and `cf_access_client_secret` keys to `config.secrets` in both clients' YML.yml files and set the corresponding secret values in GitHub Actions.

**Credential architecture note.** Both py-post and py-job use the same GitHub App (`DATA_APP_ID` / `DATA_APP_PRIVATE_KEY`) for cross-repo authentication. The difference is where the private key lives. py-post's Worker refactor means the key is stored only as an encrypted Cloudflare Worker secret and never enters the Actions runner environment — workflows receive a short-lived installation token via the Worker API. py-job still passes the raw private key through Actions secrets and forwards it as a plain `PULL_APP_PRIVATE_KEY` env var into Python subprocesses, which mint their own JWTs internally. The Worker pattern eliminates the exposure window where the key travels through runner memory and into subprocess environments.

## ASSET:md-post 2026-12-08 → Worker as central credential store; generate_post_rules injection pipeline; PROTO removal; workflow chaining; media type constraint

**Worker refactored as central credential store.** The Cloudflare Worker (`py-post.jayreck996.workers.dev`) now holds the GitHub App private key and mints all installation tokens server-side. `actions/create-github-app-token` was removed from all four workflows (fetch-linkedin, generate-content, generate-media, update-tree-mermaid). Each workflow now calls `GET /api/installation-token?repos=...&permission=read|write` on the Worker, authenticated by `X-Server-Secret` matching a shared secret. The Worker signs the GitHub App JWT itself using Web Crypto's `RSASSA-PKCS1-v1_5` and auto-wraps PKCS#1 PEM keys to PKCS#8 DER before import so the existing key format is accepted without conversion. App constants added to `wrangler.toml`: `APP_ID = "6038662"`, `APP_INSTALLATION_ID = "188558506"`, `GITHUB_OWNER = "jayreck996"`. New secrets required before deploy: `APP_PRIVATE_KEY` and `SERVER_SHARED_SECRET` (via `wrangler secret put`). The same `SERVER_SHARED_SECRET` must be set in GitHub Actions secrets. Once the Worker is deployed, `DATA_APP_PRIVATE_KEY` and `DATA_APP_ID` can be removed from Actions secrets/variables.

**generate_post_rules injection pipeline.** A new `generate_post_rules: ""` field was added under `config:` in both `YML/PY-POST/REDWOLF/YML.yml` and `YML/PY-POST/ASIS/YML.yml`. Both Mac mini listeners (py-asis and md-redwolf/py-redwolf) now call `GET /api/yml-rules?client={client}` on the Worker before each generation run; if the field is non-empty its value is appended to the system prompt under `## Client rules`. `gen_posts.py` sends `client` in the payload; no token is forwarded through the payload. Rule injection is a no-op while the field is blank, so it can be activated per-client with no code change.

**PROTO dependency removed.** `proto` was removed from all four workflow `repositories:` lists and from both `YML/PY-POST/{CLIENT}/YML.yml` configs. `sync_proto` was removed from `pipeline_config.py`'s STEPS set.

**fetch-linkedin → generate-content chained via workflow_run.** `generate-content.yml` now triggers automatically on `workflow_run` completion of `fetch-linkedin` (conclusion == success), replacing the Monday 20:00 UTC schedule. The 30-minute `sleep` between jobs was removed. `workflow_dispatch` is preserved for manual runs.

**Hard media type constraint added to both SKILL.md files.** Both `REDWOLF/.claude/skills/generate-post/SKILL.md` and `ASIS/.claude/skills/generate-post/SKILL.md` now require all five media types (`png`, `jpg`, `gif`, `pdf`, `mp4`) to appear at least once across the six posts per batch. A batch missing any type is flagged as invalid.


**Deployment completed (2026-12-08 18:56 NZDT).** Installed `APP_PRIVATE_KEY` and a newly generated `SERVER_SHARED_SECRET` as encrypted Cloudflare Worker secrets, retaining `GITHUB_CLIENT_SECRET`. Set the matching `SERVER_SHARED_SECRET` GitHub Actions secret. Deployed the checked-in Worker as version `3e3d49dc-68f5-4d4a-ade4-b66222884496` at `https://py-post.jayreck996.workers.dev`. The active Mac mini listeners were still running the previous code; installed the existing Worker rules integration in both listeners, retained backups, configured `WORKER_URL` and the matching shared secret in their private `.env` files, and restarted both LaunchAgents. Both services resumed listening on their existing ports (ASIS 8788; REDWOLF 8787).

**Verification.** Unauthenticated requests to both server endpoints returned HTTP 401; an unknown rules client returned HTTP 400. Authenticated Worker token minting passed for YML read, XLS write, and YML/JSON/JSONL/IMG/PDF write scopes. Verified repository contents access, confirmed the read token cannot create a branch, and created/deleted temporary branches to verify each write token's access. All verification tokens were revoked. Both clients' live rules endpoints returned an empty string, consistent with inactive rules. On the Mac mini, both deployed listener modules fetched rules successfully; a stubbed generator confirmed non-empty rules are appended to the system prompt and legacy token/client payload fields are stripped, without generating posts. GitHub Pages deployment `47985881808` passed at `fb7369e`; that deployment does not exercise the Worker. Earlier fetch-linkedin run `47970376138` and content run `47974334121` passed at `5d7826c`, before this credential-store rollout.

**Remaining limits.** A full fetch-linkedin → generate-content run was not triggered during Worker verification. The previous `DATA_APP_PRIVATE_KEY` Actions secret and `DATA_APP_ID` variable remain configured; workflow code now uses the Worker. The five-media-type requirement is present in both generation skills, but `gen_posts.py` does not enforce batch-wide coverage programmatically. The Worker currently extracts `generate_post_rules` with a single-line regular expression, so YAML block-scalar or multiline rules are not supported. This asset update is saved locally pending documentation push approval.


## ASSET:md-post 2026-12-08 → Architecture audit: py-post vs py-rss credential and runtime model

py-post and py-rss share the same CI credential pattern — GitHub App installation
tokens minted per workflow run for private repo access — but diverge at the point
where data privacy became a requirement.

py-rss is a pure pipeline. GitHub Actions fetches from public sources, commits XML
to a public repo, and GitHub Pages serves it statically. No users are present at
runtime; the GitHub App exists only to give CI write access to XML. Nothing needs
to be hidden because the output is intentionally public.

py-post adds a second runtime layer on top of an identical CI foundation: a
Cloudflare Worker that sits between the browser and GitHub. The Worker exists
because XLS is private and client-scoped. The 2026-12-03 token exposure incident
marked the architectural decision point — moving from PAT injection into public
Pages config files to a model where the Worker holds credentials and users
authenticate via GitHub OAuth to receive their own scoped token. The Worker
enforces the privacy boundary using GitHub's own access model rather than a
custom access control system.

The main architectural tension: the Worker uses each user's OAuth token to read
XLS at runtime, while the CI pipeline uses a GitHub App installation token for the
same repo. Two separate credential flows cover the same underlying data, adding
operational surface that the credential entries in this log reflect.

## ASSET:md-post 2026-12-04 → Remaining workflow PAT migration deployed

Expanded the py-post App installation to YML, JSON, JSONL, PROTO, IMG and PDF. Pipeline workflows now mint installation tokens for these repositories. The update-tree-mermaid checkout of py-post itself uses the workflow GitHub token. Removed YML_PAT, JSON_PAT, JSONL_PAT, PROTO_PAT, IMG_PAT and PDF_PAT. The final secret-name audit found no remaining *_PAT entries. Production changes were committed and pushed to main as `16fa38a`.

**Verification:** Minted installation tokens using each repository's App key. Verified py-job read access to YML. Verified py-post read access and temporary branch creation/deletion in YML, JSON, JSONL, PROTO, IMG and PDF. Deleted the temporary branches and revoked verification tokens. Workflow diffs passed whitespace checks. Full application workflows have not been executed after this cutover.

**Credential status:** App IDs remain in Actions variable `DATA_APP_ID`; private keys remain in encrypted Actions secret `DATA_APP_PRIVATE_KEY`. Removing PAT secret entries does not revoke the underlying personal tokens. Generated App PEM files remain in Windows Downloads. Worker OAuth configuration is managed separately.



## ASSET:md-post 2026-12-04 → Production GitHub App installation token migration

The fetch-linkedin, generate-content, generate-media, and update-tree-mermaid workflows now mint installation tokens scoped to XLS, with read or write permission according to the job. Removed the XLS_PAT repository secret entry. No LOG_PAT workflow dependency was found. Other repository PAT credentials remain in use. Production cutover committed and pushed to main as `868a62e`.

Each repository has its own GitHub App ID in the Actions variable `DATA_APP_ID` and its App private key in encrypted Actions secret `DATA_APP_PRIVATE_KEY`. The workflows use the pinned `actions/create-github-app-token` v2 action. The temporary rollout gate and PAT fallback were removed during cutover.

**Verification:** Successfully minted each App's installation token and read the main branch of its target data repositories. Created and deleted a temporary branch reference in each target repository to verify write access without changing data files. Revoked the verification tokens afterward. GitHub secret-name checks confirmed that neither py-job nor py-post retains XLS_PAT or LOG_PAT. Workflow diffs passed whitespace checks. Full application workflows have not been executed after cutover.

**Credential scope and remaining items:** Removing repository secret entries does not revoke the underlying personal access token, which may still support other repositories. Generated App key PEM files remain in Windows Downloads. The Worker OAuth client secret and account sign-in configuration are separate from this Actions installation-token migration.

## ASSET:md-post 2026-12-03 22:50 → GitHub App login verified for private review data

After the GitHub App client secret was saved as the Cloudflare `GITHUB_CLIENT_SECRET`, OAuth authorization completed and the public review page loaded Red Wolf rows from the private XLS repository. Cloudflare confirms the client secret is encrypted, and the Worker uses its KV namespace for server-side OAuth sessions. The browser stores only the opaque session ID in `sessionStorage`; the GitHub access token is not sent to the page.

Pages run `47079609989` completed successfully after the final code and asset-log commits (`afcdb33`, `f09399b`, `f05e82d`). The former public CSV snapshot URL returned 404. Win/Tie/Lost and comment writes are routed through the Worker with origin validation and conflict retries, but no live feedback value was changed as a write test. CSV values are escaped before rendering to prevent stored script injection. The earlier exposed `XLS_PAT` still needs separate revocation as noted in the historical entry below; other Actions workflows continue using their configured secrets for content and media tasks.

## ASSET:md-post 2026-12-03 → Private review via GitHub App OAuth

The review page now reads and writes `XLS/PY-POST/{CLIENT}/XLS.csv` on demand through the `py-post` Cloudflare Worker. The GitHub App is installed on the private XLS repository with Contents read/write permission. Its client secret is stored as an encrypted Worker secret; GitHub user access tokens and eight-hour sessions are stored in the Worker KV namespace. The browser receives only an opaque session ID in `sessionStorage`, not a GitHub token. The page escapes CSV text before rendering.

The Pages build no longer checks out XLS or publishes CSV snapshots. The former public Red Wolf snapshot URL returned 404 after deployment. GitHub OAuth sign-in was completed and private Red Wolf CSV data loaded successfully. `/api/feedback` handles Win/Tie/Lost and comment writes with origin validation and retry on concurrent CSV changes; a live feedback write was not performed during verification. The older `update-feedback.yml` workflow was removed. Other existing Actions workflows still use their own configured repository secrets for content and media generation.

Commits `afcdb33` and `f09399b` were published to `main`; Pages deployment run `47079078940` succeeded. The Worker endpoint is `https://py-post.jayreck996.workers.dev`.

## ASSET:md-post 2026-12-03 → Public XLS token exposure contained

The GitHub Pages build had injected `XLS_PAT` into `REDWOLF/config.js` and `ASIS/config.js`, exposing the token in public files. Commit `c29fbc1` removed token injection from `.github/scripts/inject_config.py` and `.github/workflows/deploy-pages.yml`. The `XLS_PAT` and `PROTO_PAT` Actions secrets were set to the replacement key also used by `py-job`. `PROTO_PAT` has read access to the private PROTO repository needed by the Pages build. Deployment run `47032492653` succeeded. Cache-busted checks confirmed neither public config contains a recognizable GitHub token or token assignment, and the review page loads.

The previously exposed XLS token was not explicitly revoked during this mitigation and must still be revoked. Public CSV reads remain available. Browser-based save and feedback updates that depended on the embedded credential are unavailable until an authenticated server-side write path is added.

## ASSET:md-post 2026-11-26 15:01 → YML-directed paths and reliable Pages artifact deployment

YML commit `0ec1a06` made the ASIS and REDWOLF pipeline files the source of truth for shared repository names, checkout directories, post tables, strategy trees, LinkedIn caches, asset logs, skills, logos, media destinations, public media URLs, and the repositories required by each workflow. The ASIS and REDWOLF media destinations are `IMG/{CLIENT}` and `PDF/{CLIENT}`. The initial YML checkout remains the bootstrap step that allows `md-post` to read this configuration.

md-post commit `e7d8e17` updated the active workflows and Python scripts to consume those YML values for reading, writing, staging, and publishing files. `pipeline_config.py` now rejects absolute paths, parent traversal, cross-client data paths, invalid repository names, invalid checkout directories, missing repository definitions, and unknown workflow repository keys. Both clients passed configuration, workflow YAML, shell, media-routing, and integration checks.

Pages runs initially uploaded a `github-pages` artifact successfully but `deploy-pages` found zero artifacts when upload and deployment ran as consecutive steps in one job. Commit `559a2f3` upgraded `upload-pages-artifact` to v4. Commit `0905cb2` separated artifact creation into a `build` job and deployment into a dependent `deploy` job. Run `45738868868` completed successfully with both jobs passing.

## ASSET:md-post 2026-11-26 14:03 → Shared repo checkouts and push retries

Commit `5467781` removed the `IMG`, `JSON`, `JSONL`, `PDF`, `XLS`, and `YML` submodules from `md-post/main`. Five Actions workflows now check out the shared repos they need directly from `main` into the same paths on the runner. The six local checkout folders were removed after checking for local changes, unpublished commits, and stashes. A normal clone or pull of `md-post` leaves those folders out.

ASIS and REDWOLF continue using dedicated paths on each shared repo's `main`. If another workflow pushes first and changes a different path, `publish-changes.sh` fetches the new tip, rebases its commit, and retries the push. If the upstream change overlaps a path being published, the job stops so it can rerun from the latest state. The script attempts up to five ordinary pushes.

Workflow YAML and shell syntax checks passed locally. A two-writer Git test confirmed that changes to separate paths both land and that an overlapping update stops without overwriting the first push.

## ASSET:md-post 2026-11-24 → browse_linkedin.py bullet fix; REDWOLF_LINKEDIN_FETCH_URL corrected

**browse_linkedin.py (Mac mini) — `_is_date_like` / `_parse_relative_date` returning 0 posts on large pages.**
LinkedIn renders dates as `'11h •'` (with trailing bullet `•`) on `/home/`-layout company pages. The existing regex `^\d+\s*(s|m|h|d|w|mo|yr|y)$` failed to match because the bullet was not stripped. Fix: added `re.sub(r"\s*[•·].*$", "", text.strip())` at the top of both functions. Navigation fix to `/posts/?feedView=all` was already applied in the same session. WorkSafe NZ confirmed returning 3 posts after the fix.

**REDWOLF_LINKEDIN_FETCH_URL secret** was set to the wrong path (missing `/fetch`) — all 10 REDWOLF slugs returned HTTP 404. Corrected to `https://redwolf.toigroup.co.nz/fetch` (same pattern as the ASIS fix applied earlier this session).

## ASSET:ASIS 2026-11-24 → new partner slugs added; CERT NZ removed; fetch + week 48 re-run

**fetch_linkedin_cache.py** — added SLUG_MAP entries for 10 new ASIS partners: RISKNZ, BDORISK, NZNWS, NZITF, NCSCNZ, ISACA, SIA, WORKSAFE, ASIAL. CERT NZ removed (LinkedIn page confirmed invalid, 0 followers — absorbed into NCSC which is already in the list).

**gen_posts.py** — ASIS `SLUG_ORDER` replaced with new partner set (removed REDWOLF hardware vendors JOHNSON/GALLAGHER/INNERRANGE/BOSCH/ICT/JACQUES which are irrelevant to this non-profit client).

**JSON/ASIS/JSON-2026Q4.json** — CERT NZ removed from partners; connections section restored to single-line inline format (SHA `012441ec`). Note: intermediate push using `json.dumps(indent=2)` triggered the same `update_tree_values.py` corruption as before — URL keys were rewritten as nested dicts. Recovery: rebuilt using custom serialiser that keeps connections on one line.

fetch-linkedin run 45371779229: 14/14 written (all new partner JSONL snapshots created). Week 48 re-run 45373909631: post-019 to post-024 generated and committed.

## ASSET:REDWOLF 2026-11-24 → fetch-linkedin re-run after URL fix; week 48 regenerated with fresh data

fetch-linkedin run 45375619471: 10/10 written (first successful REDWOLF fetch — previous runs all returned HTTP 404 due to wrong secret URL). Week 48 re-run 45376612296: post-049 to post-054 regenerated with fresh LinkedIn connection data.
## ASSET:ASIS 2026-11-24 → fetch-linkedin 404 on Mac mini; new partners missing SLUG_MAP

**fetch-linkedin run 45350028803 — 0 written, 5 skipped (all HTTP 404).**
Mac mini LinkedIn fetch endpoint returning HTTP 404 for all slugs (ASISNZ, NZSA, ASIS, NZPOLICE). Root cause not yet investigated — the `/fetch-linkedin` route on the Mac mini listener may be down or the URL has changed.

Additionally, the 10 new ASIS partners added to `JSON/ASIS/JSON-2026Q4.json` this session have no entries in `fetch_linkedin_cache.py`'s `SLUG_MAP`: Risk NZ, BDO Risk Report, World Economic Forum Risk Report, New Zealand Network for Women in Security, New Zealand Internet Task Force (NZITF), National Cyber Security Centre (NCSC), ISACA, NZSIS, IFSEC, SIA. These will be skipped with warnings until slug entries are added and corresponding JSONL seed files are created.

Week 48 content was generated without fresh LinkedIn context (JSONL snapshots dated 2026-11-16; all recentPosts fall outside the 7-day window for a Nov 24 run). Pending: fix Mac mini endpoint, add SLUG_MAP entries, re-run fetch-linkedin, then re-run week 48 with `replace=true`.

## ASSET:ASIS 2026-11-24 → JSON connections schema fix; week 48 re-run succeeded

**Root cause: `update_tree_values.py` requires single-line inline connection entries.**
Previous session wrote `JSON/ASIS/JSON-2026Q4.json` using `json.dumps(..., indent=2)` which produced multi-line connection entries. `update_tree_values.py` processes connections with line-by-line regex (`CONN_RE`): it skips lines ending with `{` (the outer `"Name": {` line) but then matches the inner `"url": "..."` and `"value": 0` lines as if they were top-level connection names, rewriting them as `{ "url": "...", "value": 0 }` nested objects — corrupting the structure on every workflow run.

Fix: rebuilt `JSON/ASIS/JSON-2026Q4.json` with single-line inline entries matching REDWOLF format: `"Name": { "url": "https://...", "value": 0 }` on one line. Pushed via GitHub API (commit `186d523b`).

Previous two re-run attempts (runs 45341299561 and 45342134865) both failed at "Generate issue body" with `TypeError: '>' not supported between instances of 'dict' and 'int'` in `gen_pr_body.py:156` — `meta.get("value", 0) > 0` received a dict because the connections structure was corrupted.

Run 45343063282 (`replace=true`, `week=48`) passed all 12 steps after the fix. Week 48 ASIS content replaced successfully.


## ASSET:md-post 2026-11-23 → py-rss scheduled cron fired (5h late); 3 new Coinbase articles

Scheduled run 45079164791 fired at 22:41 UTC (cron `30 17 * * *` — first ever `schedule` event, delayed ~5h, likely GitHub inactive-repo suppression). XML commit `d3b40297` at 22:45 UTC.

Diff vs manual trigger (21:43 UTC, commit `4d9cdff6`):

ANTHROPIC — no new articles (+1/-1 metadata only)

COINBASE — 3 new articles added, 3 old dropped (sliding window):
  + "Coinbase Powers the First Crypto-Backed, Conforming Mortgages by Better"
  + "Coinbase and PNC expand partnership to bring stablecoin payment acceptance"
  + "Building enterprise AI agents at Coinbase: engineering for trust, scale, and speed"
  - "No Compromises: The case for Coinbase as the best place for institutions"
  - "Create your own stablecoin with Coinbase"
  - "Coinbase Australia Receives AFSL Licence: A New Chapter for Crypto in Australia"

NINTENDO — no new articles (+1/-1 metadata only)

OPENAI — no new articles (+1/-1 metadata only)

## ASSET:md-post 2026-11-23 → py-rss XML feed state after manual trigger (run 45073354311)

Feed totals and new articles detected vs morning baseline (06:33 UTC commit 15de02d6):

ANTHROPIC — 1 article total; no new today. Last: "Linked billing on the Claude Platform" (17 Nov 2026)

COINBASE — 26 articles total; no new since morning. All items normalised to 22 Nov 2026 date. Latest 3: "Coinbase for Agents introduces new Agent Controls", "An Evolution of Leadership at the Coinbase Global Advisory Council", "Beyond the bot: Mapping the agentic trading stack"

NINTENDO — 24 articles total; no new since morning. All items dated 22 Nov 2026. Latest 4: "Ask the Developer Vol. 24, The Legend of Zelda: Ocarina of Time" (Chapters 1–4), "Call of Duty: Modern Warfare 4 is out now for Nintendo Switch 2", "Congrats to The Game Awards 2026 nominees"

OPENAI — 25 articles total; 1 new this evening: "Perplexity and Intelligence" (22 Nov 2026). Previous latest was "Advancing chip design with OpenAI models" (18 Nov 2026)

## ASSET:md-post 2026-11-23 → py-rss scheduled run did not trigger; manually dispatched

`jayreck996/py-rss` daily cron (`30 17 * * *` UTC = 6:30 AM NZDT) did not fire on 2026-11-23 — all prior runs were `workflow_dispatch`, not `schedule`. GitHub may suppress schedule triggers on repos with no recent cron history. Run 45073354311 triggered manually via `gh workflow run daily.yml` at ~21:40 UTC; completed successfully in 3m47s. No errors.

## ASSET:md-post 2026-11-22 → monorepo migration: md-redwolf + md-asis unified into jayreck996/md-post

**New repo `jayreck996/md-post` created:**
- Shared `index.html`, `app.js`, `app.css` — URL hash selects client (`#REDWOLF` / `#ASIS`).
- `window.__MD_CFG__` object injected per-client at Pages deploy time (`{title, tokenVar, csvPath, logo}`).
- Both clients served from `jayreck996.github.io/md-post`.
- GitHub Pages enabled via API (workflow-driven build type).

**All 5 GitHub Actions workflows migrated and unified (CLIENT matrix):**
- `fetch-linkedin.yml`, `generate-content.yml`, `generate-media.yml`, `update-feedback.yml`, `update-tree-mermaid.yml` — each accepts `client` input and runs a matrix of `[REDWOLF, ASIS]` by default.
- `deploy-pages.yml` — injects per-client `config.js` files (`REDWOLF/config.js`, `ASIS/config.js`) with `window.__MD_REDWOLF__` and `window.__MD_ASIS__` tokens at Pages build time.

**All 7 scripts migrated as CLIENT-parameterised versions:**
- `fetch_linkedin_cache.py`, `gen_posts.py`, `gen_pr_body.py`, `gen_tree_mermaid.py`, `gen_media.py`, `replace_tree_section.py`, `update_tree_values.py`.
- `gen_media.py` unified from two client-specific scripts — `MEDIA_MODE=submodule` for REDWOLF (IMG/PDF repos), `MEDIA_MODE=repo_local` for ASIS (`MAY/media/2026Q3/` served via Pages).

**`pipeline_config.py` added (new):**
- Reads `YML/{CLIENT}/YML-*.yml` `config:` block and emits GitHub Actions outputs for dynamic secret and path resolution.
- Outputs: `quarter`, `xls`, `json`, `jsonl_dir`, `submodules`, `secret_linkedin_fetch_url`, `secret_generate_content_url`, `secret_listener_shared_secret`, `skill_generate_post`, `skill_generate_media`, `logo`, `logo_mime`, `slug_order`, `media_mode`, and mode-specific media paths.
- YML bootstrap pattern in every workflow: init YML submodule first → run `pipeline_config.py` → init remaining submodules from output. Removes all hardcoded quarter strings from workflows.

**YML `config:` blocks added to both `YML/REDWOLF/YML-2026Q4.yml` and `YML/ASIS/YML-2026Q4.yml`:**
- Covers `quarter`, `files` (xls, json, jsonl_dir, skill paths, logo), `media` (mode + paths), `secrets` (per-client secret names), `schedule`, `submodules` (per-step list), `slug_order`.
- REDWOLF: `media.mode: submodule`, secrets `REDWOLF_GENERATE_CONTENT_URL` / `REDWOLF_LISTENER_SHARED_SECRET`.
- ASIS: `media.mode: repo_local`, `media.media_dir: MAY/media/2026Q3`, secrets `ASIS_GENERATE_CONTENT_URL` / `ASIS_LISTENER_SHARED_SECRET`.

**Client subdirectories populated:**
- `REDWOLF/logo.jpg`, `ASIS/logo.jpg`, `ASIS/logo.svg`.
- `REDWOLF/.claude/skills/{fetch-linkedin,generate-post,generate-media}/SKILL.md` — copied from `md-redwolf`.
- `ASIS/.claude/skills/{fetch-linkedin,generate-post,generate-media}/SKILL.md` — copied from `md-asis`.
- `REDWOLF/ASSET-2026Q3.md`, `REDWOLF/ASSET-2026Q4.md`, `REDWOLF/ISSUE-2026Q4.md` — copied from `md-redwolf`.
- `ASIS/ASSET-2026Q3.md`, `ASIS/ASSET-2026Q4.md`, `ASIS/ISSUE-2026Q4.md` — copied from `md-asis`.

**`gen_pr_body.py` path fix:**
- `ASSET = "ASSET-2026Q4.md"` → `ASSET = f"{CLIENT}/ASSET-2026Q4.md"` to prevent REDWOLF/ASIS collision at repo root.

**12 secrets set on `jayreck996/md-post`:**
- PAT secrets (all same token from `jayreck996.txt`): `JSON_PAT`, `XLS_PAT`, `YML_PAT`, `JSONL_PAT`, `IMG_PAT`, `PDF_PAT`.
- Mac mini secrets (retrieved via SSH through Cloudflare Tunnel): `REDWOLF_LINKEDIN_FETCH_URL`, `ASIS_LINKEDIN_FETCH_URL`, `REDWOLF_GENERATE_CONTENT_URL`, `ASIS_GENERATE_CONTENT_URL`, `REDWOLF_LISTENER_SHARED_SECRET`, `ASIS_LISTENER_SHARED_SECRET`.

**First test run passed:**
- `fetch-linkedin` triggered for REDWOLF (run 45002358900) — both jobs green.
- `fetch (REDWOLF)` 4m51s: YML bootstrapped, pipeline_config loaded, submodules init, LinkedIn snapshots fetched, JSONL committed.
- `refresh-values (REDWOLF)` 11s: subtype values recalculated, tree JSON committed.

## ASSET:REDWOLF 2026-11-22 → XLS rename, Pages fix, media extracted to IMG/PDF submodules

See REDWOLF/ASSET-2026Q4.md for full detail.

**`jayreck996/CSV` renamed to `jayreck996/XLS`:** files `REDWOLF/XLS-2026Q4.xls`, all 10 workflow files updated (`CSV_PAT` → `XLS_PAT`), all scripts updated.

**Pages review site fixed (`index.html`):** `OWNER` → `jayreck996`, `REPO` → `XLS`, `CSV_PATH` → `REDWOLF/XLS-2026Q4.xls`; stale Q3 path caused "Cannot read properties of undefined" crash. `deploy-pages.yml` now injects `XLS_PAT`.

**Media extracted to public submodules:** `jayreck996/IMG` (82 REDWOLF files, 62 ASIS files) and `jayreck996/PDF` (9 REDWOLF, 6 ASIS). `MAY/media/2026Q3/` removed from both org repos. Media URLs now `raw.githubusercontent.com/jayreck996/IMG|PDF/main/REDWOLF|ASIS/`.

## ASSET:REDWOLF 2026-11-22 → submodule refactor: shared data extracted into 4 private jayreck996 repos

See REDWOLF/ASSET-2026Q4.md for full detail.

**4 new submodule repos:** `jayreck996/JSON`, `jayreck996/CSV`, `jayreck996/YML`, `jayreck996/JSONL` (replaces `MAY/LOG-*.log`). Files retired from both org repos: `CAN/TREE-*.json`, `COULD/TABLE-*.csv`, `PIPE-*.yml`, `MAY/LOG-*.log`, `MIGHT/`. All 7 scripts and all 10 workflows updated to use submodule paths. 4 PAT secrets set on both org repos.

