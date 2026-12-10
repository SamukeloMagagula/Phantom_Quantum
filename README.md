# Quantum Breach Labs — v5 · Learner Edition

A cryptography game for self-driven learners. Play solo missions against bots,
or grab two friends for live group play. No teacher required.

## What's in v5

- **Teacher mode is gone.** Learners run the whole game themselves.
- **Solo campaign** — 9 missions against bot Alice, Bob, and Eve:
  crack Caesar under a timer, break RSA by factoring, hit the scale wall
  on a real 193-digit challenge number, hunt hidden quantum spies by QBER,
  and finish by encrypting with a key you built from photons.
- **XP, ranks, badges** — SCRIPT KIDDIE → CODEBREAKER → KEYMASTER →
  CIPHERPUNK → QUANTUM OPERATIVE. First clear pays full XP, replays pay 5.
- **Daily intercept** — one seeded puzzle per day, identical for every
  player, +25 XP. The reason to come back tomorrow.
- **Leaderboard** — top 10 operatives by XP, visible to all players.
- **Group play stays** — same groups of three (Alice/Bob/Eve), now
  self-serve: any group member switches the group's lab from the nav bar.
  Each group picks its own lab independently.
- **Admin console** — log in as `PhantomSupport` (password must be set via
  the `QB_ADMIN_PASSWORD` env var; the server refuses to start without it)
  to see app stats and the
  full event log: signups, logins, messages, QKD sessions, mission clears,
  lab switches. This account sees ONLY logs + stats — it does not run the game.

See CHANGELOG.md for the full history.


## What's in v4.1

- **The three families, named and drawn.** Every role page opens with a key-flow
  diagram: Lab 1 = SYMMETRIC (one shared key), Lab 2 = ASYMMETRIC (public/private
  pair), Lab 3 = QUANTUM (QKD/BB84). The lobby shows all three side by side.
- **BB84 simulator.** A client-side, step-through photon simulator on every QKD
  page and in the lobby: toggle Eve, fire photons, watch the QBER meter cross
  the 11% abort line. No session or backend required — perfect for pre-teaching.
- **QBER meter** on live QKD session results for Alice and Bob.
- **Two new payload types in Lab 1:** a Draw sketch pad (tile-scrambled like an
  image) and an Emoji cipher (Caesar over a public 26-emoji alphabet — proving
  fancy symbols still leave only 25 keys).

See CHANGELOG.md for details.


## What's in v4

**Three labs** (in v5, each group switches its own lab):

1. **Classical Ciphers** — Caesar text + 8×8 image scramble. Lesson: 25 keys is trivial. (This is what v3 was.)
2. **Public-Key Crypto (toy RSA)** — Each player generates a keypair. Alice encrypts with Bob's PUBLIC key. Eve can read everything but can't decrypt — unless she factors n. With toy primes she can. Lesson: HTTPS works because real n can't be factored.
3. **Quantum Key Distribution (BB84)** — Alice prepares polarised photons with random bits and bases. Bob measures with random bases. If Eve intervenes, her measurements disturb the photons and ~25% of the sifted key bits won't match — they catch her. Lesson: physics > math when it comes to detecting eavesdroppers.

**New shell**: complete frontend rewrite. Green-on-black CRT terminal aesthetic, JetBrains Mono everywhere, ASCII panel labels, single-page app with hash routing, no animations (deliberately — functional + fast).

**Same role structure**: shuffled-pool allocation, strict groups of three (one Alice, one Bob, one Eve per group).

## Quick start (laptop, Windows)

1. Unzip somewhere convenient (your Desktop is fine).
2. Right-click `allow-firewall.bat` → **Run as administrator** (one-time, opens TCP 8000).
3. Double-click `start.bat`. First run installs dependencies (~30s).
4. The terminal shows two URLs:
   - `http://localhost:8000` — that's you, the host.
   - `http://<your-LAN-IP>:8000` — that's what students type. A QR code appears on screen.
5. Players sign up with any name. From HOME, either **ENTER SOLO CAMPAIGN**
   (works alone, immediately) or **GET MY GROUP ROLE** for live 3-player games.
   First three joiners become Group 1; next three become Group 2; etc.
6. Grouped players switch their group's lab from the dropdown in the top bar.
7. Admin console: log in as `PhantomSupport` / `QuantumPhysics` for logs + stats.

## Quick start (Raspberry Pi)

```bash
unzip quantum-breach-v5.zip -d quantum-breach
cd quantum-breach
sudo bash install.sh
```

When it's done, students go to `http://<pi-ip>` (no port — Apache proxies port 80 to the app). The service is called `quantum-breach`; use standard systemd commands to manage it.

```bash
systemctl status quantum-breach
journalctl -u quantum-breach -f
```

To change the admin password, edit `/etc/systemd/system/quantum-breach.service`, set a `QB_ADMIN_PASSWORD` env line, then `sudo systemctl daemon-reload && sudo systemctl restart quantum-breach`.

## The admin console

Log in with username `PhantomSupport`, password `QuantumPhysics` (constant).
This account sees app stats (players, XP, messages, sessions, mission clears)
and the filterable event log. Nothing else — it cannot play.

To override the password at runtime:

```bash
# Linux / Mac
QB_ADMIN_PASSWORD=YourSecret python3 app.py

# Windows (PowerShell)
$env:QB_ADMIN_PASSWORD="YourSecret"; python app.py
```

The password is re-synced to the database on every server start.

## A good learning path

**Solo (any time):** run the campaign top to bottom - Lab 1 missions teach why
key size matters, Lab 2 missions make you BUILD and then BREAK RSA, Lab 3
missions turn you into a quantum spy-catcher. Come back daily for the intercept.

**Group session (3 players, ~45 min):**

1. (10 min) Lab 1 - SYMMETRIC. Alice sends text, a sketch, or emoji; Bob decrypts; Eve cracks it with "Crack 25." The point lands fast.
2. (15 min) Switch the group lab to ASYMMETRIC. Bob shares his public key, Alice encrypts with it, Eve factors n and reads it anyway. Ask: "what if n was 600 digits?" (The solo SCALE WALL mission answers that.)
3. (15 min) Switch to QUANTUM. Round one, Eve stands down - clean key. Round two she intercepts - the QBER meter goes red. Physics catches her where math could not.
4. (5 min) Compare notes: what did each role see, and which lab would each of you trust with a real secret?

## Architecture (for your reference)

```
app.py                      Flask shell - auth, sessions, role allocation, lab routing
cipher.py                   Server-side crypto (Caesar, toy RSA, BB84)
labs/
    classical.py            Lab 1 backend
    rsa_lab.py              Lab 2 backend
    qkd_lab.py              Lab 3 backend
static/
    index.html              SPA entry point
    app.js                  Router (hash-based)
    api.js                  Typed API wrapper
    store.js                Tiny reactive store + DOM helpers
    cipher.js               Browser-side crypto (Caesar, ImageCipher, RSA modPow)
    styles/                 tokens.css, base.css, components.css
    components/nav.js
    views/                  login, home, admin
    campaign/               solo missions + campaign hub
    labs/                   classical/{alice,bob,eve}.js
                            rsa/{alice,bob,eve}.js
                            qkd/{alice,bob,eve,shared}.js
```

Each lab module exposes `init_db()`, `register_routes()`, `dashboard_view()`, `reset()` — to add a Lab 4, drop a new file in `labs/` and add it to the `LABS` dict in `app.py`. The frontend follows: add `static/labs/<labid>/{alice,bob,eve}.js` and register them in `app.js`'s `ROLE_LOADERS`.

## File layout in the zip

```
quantum-breach-v4/
    app.py
    cipher.py
    labs/...
    static/...
    start.bat           Windows launcher
    allow-firewall.bat  Windows firewall opener (run as admin once)
    install.sh          Raspberry Pi installer
    README.md           This file
```

## Tech

Python 3.10+ · Flask · Waitress · SQLite · vanilla ES modules · no build step · no npm.
