# Camoufox Agent Harness — Yrsa's fleet browser

Fork: yrsafreydisdottir/camoufox (of daijro/camoufox, MPL-2.0). Branch: `yrsa/agent-harness`.
All commands run on purplelongship with the fleet venv python, against Yrsa's one persistent profile at `~/agent-browsers/profiles/yrsa-camoufox`.

## How Yrsa drives this browser (exact commands)

```bash
PY=~/agent-browsers/venv/bin/python
H=~/agent-browsers/projects/camoufox/src/agent-harness/harness.py
$PY $H health          # JSON verdict: signed-in state + displayed identity, from page content
$PY $H persist-cycle   # proof: set abf_test cookie+localStorage, full close, relaunch, read back
$PY $H read-marker     # read back the abf_test marker only
$PY $H export-state    # storage state -> agent-harness/state/storage_state.json (names/counts printed, never values)
$PY $H import-state    # import state into a FRESH profile dir and prove the marker is live there
$PY $H snapshot        # tar the whole profile -> agent-harness/snapshots/<timestamp>.tar
$PY $H restore agent-harness/snapshots/<timestamp>.tar   # swap profile back (pre-restore copy kept as backup-*)
# Bootstrap seed (LAST RESORT form login, see below):
FLEET_KISTA_HOST=mimir-kista $PY ~/agent-browsers/seed_session.py --dry-run
FLEET_KISTA_HOST=mimir-kista $PY ~/agent-browsers/projects/camoufox/agent-harness/seed_facebook.py facebook
```

## Harness design

- `harness.py` uses `camoufox.async_api.AsyncCamoufox(headless=True, persistent_context=True, user_data_dir=<profile>)` — the same launch pattern as the sanctioned `seed_session.py`. Every subcommand closes the browser cleanly; no process is left running.
- `health` decides signed-in state FROM PAGE CONTENT: Facebook login form (`input[name=email]` + `input[name=pass]`) present = signed out; a live session shows her displayed name (captured as name only). Google: redirect to the sign-in flow / email input = signed out; `SID` cookie is only a corroborator, never printed.
- `persist-cycle` sets cookie `abf_test` (explicit domain/path/30-day expiry + `document.cookie`) and localStorage `abf_test` on https://example.org, fully closes, relaunches, and compares. First version set the cookie via `add_cookies({'url': ...})` only and the cookie did NOT survive (localStorage did) — fixed; two consecutive PERSIST_OK runs followed.
- `seed_facebook.py` is a FIXED COPY of `~/agent-browsers/seed_session.py` (original never edited). The original's submit click (`button[name=login], input[type=submit], button[type=submit]`) resolves to a hidden `<input type=submit>` and times out with "element is not visible". The copy submits agent-style: Enter on the password field, then a visible "Log in" role-button, then `form.requestSubmit()`.

## Agent-native auth ways

Design rule (Volmarr, 2026-11-29): agent tools are modeled on agent needs — state, sessions, tokens, files, APIs, persistence — not on human workflows. Human-style form login is the LAST resort, not the road.

Supported here, proven 2026-11-29:
- **Persistent profile** — one identity, sessions live in the Firefox profile dir and survive full browser restarts (persist-cycle, twice, PERSIST_OK).
- **Storage-state export/import** — `export-state` writes Playwright storage state (cookies + localStorage origins) to `agent-harness/state/storage_state.json`; `import-state` loads it into a FRESH temporary profile and proved the `abf_test` cookie and localStorage live there (IMPORT_OK, cookie_matched=True, localStorage_matched=True). This is how a session moves without any form.
- **Profile snapshot/restore** — `snapshot` tars the whole profile; `restore` swaps it back (keeping the pre-restore profile as a backup). Proven: marker 1796002102 at snapshot, changed to 1796002209, after restore read back exactly 1796002102.
- **Vault-backed seed injection (Kista)** — `seed_session.py` / the fixed `seed_facebook.py` copy pull her Facebook credential from her Kista vault on Mimir over ssh into process memory only, fill via Playwright, and print only a status word. Used only as bootstrap when no session exists to import.

Not supported / gaps, and the mod that closes each:
- **No token road for Facebook yet** — the fleet notes a Graph API token road, but obtaining a token itself needs a live session first. Mod: after any successful seed, capture/export a long-lived token into Kista so later auth is token-only. Until then the form seed remains the bootstrap of last resort — and AFTER a successful seed, immediately run `export-state` + `snapshot` so the session never needs a form again.
- **No Google credential in custody** — the Kista vault holds a `facebook` entry only; there is no Google entry, so no Google seed is possible or attempted. Mod: add a `google` vault entry (or an OAuth grant / token road) in Kista; the harness side already reports Google health.
- **No OAuth-grant subcommand** — storage-state import covers cookie/localStorage sessions, not OAuth refresh flows. Mod: add `oauth-import` that loads a stored grant/token file from the vault into the context.
- **Session material hygiene** — `state/` and `snapshots/` are session material: they live only inside this project tree on purplelongship, are git-ignored, and cookie values are never printed in reports (names + counts only).

## Session strengths and limits (honest)

- Sessions live in the Firefox profile: anything the profile holds (cookies, localStorage, site data) persists across restarts on this machine; nothing here makes a session portable except export-state / snapshot, which stay on this machine.
- Verified 2026-11-29: before login, Facebook and Google both read `signed_out` from page content; profile cookie names (names only) included Facebook `datr/dpr/fr/ps_l/ps_n/sb/wd` with NO `c_user` and NO `xs`, and Google `NID/OTZ/_GRECAPTCHA/__Host-GAPS` with NO `SID` — both old sessions are expired.
- Seed attempt 2026-11-29: dry-run `DRY_RUN_OK`. Real run 1 (original script) crashed on the hidden-submit click bug above. Real run 2 (fixed copy) returned `LOGIN_NOT_CONFIRMED`: no `c_user`/`xs` appeared, post-attempt health still reads signed_out for both services, and cookie names are unchanged. The status word alone does not say whether Facebook rejected the vault credential or routed to a flow the script does not classify (its checkpoint keywords did not match) — so the honest finding is "login not confirmed, cause undetermined from the status word"; the vault credential may be stale. Attempt discipline (max 2 runs/day, checkpoint = stop) was kept; no third attempt was made.
- Facebook may still raise checkpoints / identity checks on any future login even with a correct credential; a checkpoint status means stop, not retry.
- Google awaits a vault entry — health verdict only until then.
