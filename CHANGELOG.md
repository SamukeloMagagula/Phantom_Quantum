# Changelog

## v5 — Learner Edition (teacher mode removed)

### Teacher mode → admin console
- Teacher signup code removed entirely; signup is always a player.
- Constant admin login seeded at startup: `PhantomSupport` / `QuantumPhysics`
  (password overridable with `QB_ADMIN_PASSWORD`, re-synced on every boot;
  the username is reserved and blocked at signup).
- Admin sees LOGS + STATS only: 10 stat cards, XP top-10, filterable event
  log (last 200, auto-refresh 5s), live lab data peek, and the reset button.
- New `app_log` table + `log_event()` helper; events logged: signup, login,
  role_join, lab_switch, msg_send (all Lab-1 types + RSA), rsa_factor,
  qkd_start, qkd_complete, mission_complete, daily_complete, reset.

### Solo campaign (new)
- `static/campaign/missions.js` + `campaign.js`: 9 client-side missions with
  bot Alice/Bob/Eve, per-mission debrief screens, scored 0-100.
  - SYMMETRIC: FIRST CRACK, SPEED BREAKER (90s ×3), EMOJI SMOKESCREEN.
  - ASYMMETRIC: KEYMAKER (build a keypair by hand), THE FACTOR ATTACK,
    THE SCALE WALL (try factoring RSA-640 — the give-up IS the lesson).
  - QUANTUM: CLEAN CHANNEL, SPY HUNT (judge hidden Eve from QBER, 3 rounds),
    ONE-TIME PAD (XOR-encrypt with the sifted quantum key).
- XP economy: first clear pays mission XP (20-40), replays pay 5, daily pays
  25 once per day. Server-validated mission IDs, score clamped.
- Ranks at 0/80/180/300/450 XP; badges derived client-side (lab clears,
  full clearance, 5 dailies).
- Daily intercept: date-seeded (mulberry32), same puzzle for all players,
  sometimes emoji-alphabet. One reward per user per day.
- Leaderboard endpoint: top 10 by XP.

### Group play, self-serve
- Active lab is now PER GROUP (`group_labs` table); any group member switches
  it from a dropdown in the nav bar. Groups run different labs simultaneously.
- App-wide `active_lab` kept only as fallback default for the ungrouped.
- Lobby replaced by HOME: choose SOLO CAMPAIGN or GET MY GROUP ROLE; still
  shows the three-worlds comparison and the BB84 warm-up simulator.

### Simulator upgrades
- `qkdSimulator(opts)` gains `eveMode` ("toggle" | "on" | "off" | "hidden"),
  `onFinish(result)`, `bare` embedding, and `revealVerdict`. Hidden mode masks
  Eve's column and per-row error highlighting so SPY HUNT can't be cheated.

### Removed / replaced
- `static/views/teacher.js`, `static/views/lobby.js` removed
  (→ `admin.js`, `home.js`). Teacher-code field removed from login.
- `/api/labs/active` now serves players; `/api/dashboard`, `/api/admin/*`
  now require the admin account.

### Migration
- Existing v4 databases upgrade in place (new tables + `users.xp` column
  added automatically). Old teacher accounts lose no data but the only
  admin-capable login is PhantomSupport.


## v4.1 — Concept framing, BB84 simulator, new payload types

### The three crypto families are now explicit
- New `static/components/concept.js`: SVG key-flow diagrams in the CRT style, one per family.
  - **SYMMETRIC** (Lab 1): same key K at both ends, key must travel, Eve taps the wire.
  - **ASYMMETRIC** (Lab 2): public key travels freely, private d never moves, Eve stuck at factoring n.
  - **QUANTUM / QKD** (Lab 3): key is born from photons, measuring disturbs, QBER exposes Eve.
- Concept strip rendered at the top of all nine role pages.
- Lobby shows all three side by side ("THE THREE WORLDS OF CRYPTOGRAPHY").
- Nav retitled: `LAB 1 · SYMMETRIC`, `LAB 2 · ASYMMETRIC`, `LAB 3 · QUANTUM`.
- Lab taglines in the teacher picker now name the family.

### BB84 interactive simulator (new)
- `static/labs/qkd/sim.js`: fully client-side, no backend, no session needed.
- Fire photons one at a time (STEP) or all at once (RUN ALL) through ALICE → [EVE?] → BOB.
- EVE toggle implements intercept-resend: she measures in a random basis and
  re-emits in that basis — the exact disturbance the lesson is about.
- Live table (sift / drop / error rows), Alice-vs-Bob sifted keys, and a
  QBER meter with the 11% abort threshold marked.
- Collapsible; embedded on all three QKD role pages and in the lobby, so
  students can practise before (or without) a live session.

### QBER meter on live sessions
- `qberMeter()` added to `static/labs/qkd/shared.js`.
- Alice and Bob "SESSION COMPLETE" views now show the error-rate bar under
  the intrusion banner, with the abort line and "~25% = full intercept" scale.

### Lab 1: two new compose modes (Alice)
- **Draw** — 320×320 sketch pad (mouse + touch), five pen colours, three
  brush sizes, wipe. The sketch goes through the same 8×8 tile scramble as an
  uploaded image; sent as `type: "image"` so Bob/Eve/teacher needed zero changes.
- **Emoji** — Caesar over a public 26-emoji alphabet (`EmojiCipher` in
  `static/cipher.js`, all single-codepoint glyphs). Live "what Eve sees"
  preview and the full a→emoji legend, making the point that an exotic
  alphabet adds nothing: still 25 keys.
- Bob decrypts emoji messages; Eve can guess a key or brute-force all 25.
- Backend (`labs/classical.py`): new `emoji` message type — client encrypts,
  server stores plaintext + ciphertext (teacher sees both). Length caps 500/4000.
- Teacher dashboard renders emoji messages like text (plain + cipher).

### Files touched
- New: `static/components/concept.js`, `static/labs/qkd/sim.js`, `CHANGELOG.md`
- Modified: `static/cipher.js`, `static/styles/components.css`,
  `static/views/lobby.js`, `static/views/teacher.js`,
  `static/labs/classical/{alice,bob,eve}.js`,
  `static/labs/rsa/{alice,bob,eve}.js`,
  `static/labs/qkd/{alice,bob,eve,shared}.js`,
  `labs/classical.py`, `labs/{classical,rsa_lab,qkd_lab}.py` taglines.
- No schema changes, no new dependencies, no build step. Existing databases
  keep working.

## v4.0
- Three labs (Classical, toy RSA, BB84 QKD) behind one teacher console.
- Complete frontend rewrite: green-on-black CRT terminal SPA, hash routing.
- Shuffled-pool role allocation, strict groups of three.
