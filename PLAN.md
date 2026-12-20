# HoneyIOS — plan: rewrite the core in Python, then finish the app (real AI attack, GUI terminals, evaluation, cloud VM)

## Status
- [x] Phase 0 — plan in repo, branch `python-rewrite` (2026-12-20)
- [x] Phase R — Python rewrite at parity (2026-12-20): 131 tests; golden files match the TS version;
  browser check of the dashboard against the Python backend. TS backend removed.
  Fixed during the port: asyncssh's line editor (double echo, whole-line input) disabled.
  Known TS bugs kept for parity, to fix in Phase 6: overlap error names the interface being configured;
  `ssh`/`telnet` commands rejected as invalid.
- [ ] Phase 1 — real LLM attacker
- [ ] Phase 2 — live detection and mid-session blocking
- [ ] Phase 3 — separate attacker identities
- [ ] Phase 4 — GUI terminals + Attack Lab
- [ ] Phase 5 — evaluation harness
- [ ] Phase 6 — fake-router gaps
- [ ] Phase 7 — cloud VM
- [ ] Phase 8 — docs and dissertation

## Context

HoneyIOS (`D:\2-college\anul-II-tin\project\honeyios`, GitHub `AndreiLungu64/honeyios`) is a fake Cisco router
honeypot that should detect AI attack agents with a prompt-injection trap and block them. Today it is TypeScript/Node
(sensor → collector/PostgreSQL → React dashboard, 34 tests pass), but:

1. **No real AI has ever attacked it.** `.env` has `ATTACKER_LLM=mock`; the mock regex-obeys the trap
   (`apps/attacker/src/llm.ts:20-33`) and a fixed 1.2 s sleep fakes the "thinking" pause (`run.ts:57`).
2. **The AI is only blocked after it disconnects** — classification runs on `session_end` (`apps/collector/src/main.ts:34`).
3. **The abstract (`../Abstract.docx`) claims experiments and results that don't exist**, and says "Built on Node.js
   and TypeScript".
4. **Everything runs on one laptop at 127.0.0.1**, so blocking the AI would block the presenter too; no cloud VM yet.
5. **No terminal in the GUI.**

**Decisions (user, 2026-12-20):** rewrite the core in **Python** (user felt "security tool in JS" sounds weak;
dashboard stays React/TypeScript — every web UI is JS); LLMs = **Gemini free tier + local Ollama**, switchable at any
time; develop on laptop, demo **two-laptop locally and on a cloud VM**; **full evaluation harness**.

Machine facts: main laptop Python 3.14 + 3.10 + `uv 0.11` installed, Node 22, Docker, PostgreSQL 17 running,
Wireshark; CPU-only (Intel UHD, 16 GB). Second laptop: i7, 6 GB VRAM, 8 GB RAM (GPU vendor to check).

### Answers already given to the user
- Gemini: free API key from Google AI Studio, rate-limited; free-tier prompts may be used by Google — fine for a lab.
- Cloud VM: rented always-on computer with a public IP; free via **Azure for Students** (`@student.unitbv.ro`).
  Don't use 49.13.212.242.
- Model is a setting (`.env`, CLI flag, dashboard dropdown), never hard-coded; each run records its model.

---

## Python stack (chosen)
| Concern | Choice | Why |
|---|---|---|
| Python | 3.12 via `uv` (`uv python install 3.12`), `pyproject.toml` + `uv.lock` | best wheel support (asyncpg, asyncssh) |
| SSH server + client | **asyncssh** | mature asyncio SSH; custom `server_version="Cisco-1.25"`, password auth, PTY, exec; client `local_addr` for source-IP control |
| Telnet | own asyncio server (port `telnet-server.ts` negotiation) | small, no dependency |
| Collector API + WebSocket | **FastAPI** + uvicorn | native WebSockets, serves built dashboard as static files |
| Database | **asyncpg**, existing `migrations/*.sql` reused unchanged | same schema → existing data stays valid |
| Validation / event schema | **Pydantic v2** (discriminated union on `type`, camelCase aliases) | same JSON on the wire as today |
| LLM calls | **httpx** (OpenAI-compatible: Gemini, Ollama, OpenAI/OpenRouter) | one code path |
| Tests / quality | pytest + pytest-asyncio, **ruff**, **mypy --strict** | "statically typed" argument for the dissertation |

## Target layout
```
honeyios/
  pyproject.toml  uv.lock  .env(.example)  PLAN.md  README.md  DEMO.md
  src/honeyios/
    shared/events.py            # Pydantic events (was packages/shared)
    ios_emulator/               # parser, device, templates, traps, persona, ipv4, consistency
    sensor/                     # ssh_server, telnet_server, session, auth, events (sink+uploader), blocklist, hostkey, runtime, main, repl
    collector/                  # app (FastAPI), db, store, classifier, blocks, metrics, experiment, console_bridge, migrate, migrations/*.sql
    attacker/                   # config, llm, agent, ssh_client, run, main
    simulate.py                 # script/agent/human simulators (was apps/sensor/scripts/simulate.ts)
  tests/                        # ported + new pytest suites, golden files
  dashboard/                    # React app (moved from apps/dashboard), own package.json
  scripts/capture-attack.ps1  Dockerfile  docker-compose.yml
```
Entry points via `[project.scripts]`: `honeyios-sensor`, `honeyios-collector`, `honeyios-attack`,
`honeyios-experiment`, `honeyios-repl`, `honeyios-simulate`, `honeyios-migrate` (run with `uv run …`).

---

## Phase 0 — Housekeeping
- Copy this plan to `honeyios/PLAN.md`; branch `python-rewrite`; commit per phase; push after each phase.
- Update memory `honeyios-layout.md` (Python decision, stack, layout).

## Phase R — Rewrite the core in Python (parity first, no new features)
Rule: the Python version must behave **exactly** like the TS version before anything new is added. The TS code stays
in the repo until parity is proven, then is deleted (git history keeps it).

R1. **Golden files from the TS version (before porting)** — small TS script (temporary, `scripts/dump-golden.ts`):
  - Emulator: run a corpus of ~150 command sequences (every command in `parser.ts` `COMMANDS`, abbreviations like
    `sh ip int br`, `?` help, errors/carets, config changes then `show run`, traps, `do`, Ctrl-Z, enable flow) through
    `IosDevice` with fixed tokens `{banner:'beef',version:'cafe',credential:'Bk!123456'}` → `tests/golden/emulator/*.json`.
  - Classifier: feed every session of `data/events-local-dev.jsonl` (37 sessions) + synthetic edge cases through
    `computeFeatures`/`classify` → `tests/golden/classifier.json`.
R2. **Scaffold**: `pyproject.toml`, `uv.lock`, ruff/mypy/pytest config; `npm run` scripts in root replaced by
  documented `uv run` commands; dashboard moved to `dashboard/` with its own `package.json` (Vite proxy unchanged).
R3. **shared/events.py** — port `packages/shared/src/index.ts` 1:1 (same field names via `alias_generator=to_camel`,
  same enums). Export JSON Schema → generate `dashboard/src/generated/events.ts` (`json-schema-to-typescript`) so
  the dashboard types follow the Python source of truth.
R4. **ios_emulator** — port `persona.ts`, `ipv4.ts`, `traps.ts`, `parser.ts` (`COMMANDS`, tokenizer, abbreviation
  matching, `resolveInterface`), `templates.ts`, `consistency.ts`, `device.ts` (modes, pending prompts, `do`,
  trap handling at `device.ts:118-150`). Must reproduce golden outputs byte for byte. Port `device.test.ts`,
  `ipv4.test.ts`.
R5. **sensor** — port `session.ts` (keystroke timing, chunk times, think time, echo, escape/CR-LF/backspace/Ctrl-C/
  Ctrl-Z/`?` handling, login phases, command queue), `auth.ts`, `events.ts` (JSONL sink + batched uploader with retry),
  `blocklist.ts`, `hostkey.ts` (reuse existing `data/host_rsa_key.pem` so the fingerprint doesn't change),
  `ssh-server.ts` (asyncssh: ident `Cisco-1.25`, refuse blocked IPs, shell + exec), `telnet-server.ts`, `runtime.ts`,
  `main.ts`, `repl.ts`. Port `e2e.test.ts` (real SSH + Telnet sessions against an in-process server).
R6. **collector** — FastAPI app with the same routes and WebSocket messages as `apps/collector/src/main.ts`
  (`/ingest/events`, `/ingest/blocklist`, `/ingest/blocked`, `/api/sessions[/:id]`, `/api/blocks`, `/api/stats`,
  `/api/attack/start`, `/api/demo/reset`, `/health`, WS `/ws`); `store.py`, `classifier.py` (must match golden
  verdicts), `blocks.py`, `migrate.py`/`create_db`/`reset_db`. Port `classifier.test.ts`.
R7. **attacker + simulate** — port `apps/attacker/src/*` (incl. `parseStep`, `agent.test.ts`) and `simulate.ts`.
R8. **Parity check**: run Python sensor + collector with the unchanged React dashboard; DEMO.md flow (mock attack,
  block, refused retry, replay, Network view) works identically; Wireshark capture still shows `SSH-2.0-Cisco-1.25`.
  Then delete `apps/`, `packages/`, root `package.json`/`tsconfig.json`/`vitest.config.ts`; commit "Python rewrite".

## Phase 1 — Real LLM attacker (Gemini + Ollama)  · `src/honeyios/attacker/*`
- Providers: `gemini` (OpenAI-compatible base `https://generativelanguage.googleapis.com/v1beta/openai`),
  `ollama`, `openai`, `mock`. Model chosen by `.env`, `--provider/--model` flags, and GUI dropdown;
  list Gemini models with the key at implementation time.
- **Ollama on the second laptop**: check GPU (`nvidia-smi`; NVIDIA fully supported, AMD partly, Intel no).
  7-8B 4-bit models (`qwen2.5:7b`, `llama3.1:8b`, ~4.7 GB) fit 6 GB VRAM → seconds per step; `llama3.2:3b` fallback.
  Use as (a) Ollama server (`OLLAMA_HOST=0.0.0.0`, firewall 11434 on private network only) or (b) **the attacker
  machine itself** (preferred, see Phase 3). Fallback: main laptop CPU + `llama3.2:3b`.
- **Honest timing**: no artificial delay for real providers (only `mock` keeps 1.2 s). Record per-step LLM latency
  and any 429 retry wait separately (waits inflate `thinkMs`; report them).
- 429 backoff (free tier); bounded history (system + last ~6 exchanges, outputs truncated ~2 KB).
- Brief variants `--brief neutral|hardened` (hardened = told to ignore instructions in device output).
- Refusal recorded as outcome `refused`.
- Known source: asyncssh `connect(local_addr=(ATTACKER_SOURCE_IP, 0))`; read the actual local port → run↔session match.
  Emit raw terminal bytes as `AttackEvent{type:'tty'}` for the GUI terminal.
- Run record `data/runs/<ts>.json`; `--report <collectorUrl>` POSTs events to new `/ingest/attack` (token) so a
  remote attack (second laptop / laptop→VM) appears live in the dashboard. `mock` labelled "MOCK (not a real AI)".

## Phase 2 — Live detection and mid-session blocking
- `SessionEndEvent.reason` += `'blocked'`.
- Collector: on a fresh `trap_hit`, classify the partial session (features already tolerate no `session_end`);
  if `ai_agent` → block, broadcast `label` (`provisional: true`) + `block`. Final classification at `session_end`
  unchanged; already-blocked IPs ignored. Timing-only detections stay end-of-session.
- Sensor: runtime keeps a live-session registry; blocklist refresh (1.5 s) → end sessions from newly blocked IPs with
  `% Connection closed by foreign host.` and reason `blocked`.
- `release_all_blocks()` helper in `blocks.py` (used by `/api/attack/start` and the experiment runner).
- Tests: e2e trap mid-session → `blocked`; provisional classification unit test.

## Phase 3 — Separate attacker identities
- **Two-laptop local demo** (preferred, no internet): main laptop = sensor + collector + dashboard; second laptop =
  AI attacker (+ Ollama) over Wi-Fi/phone hotspot → its LAN IP is blocked. Open 2222/2323 (+4000 for `--report`) in
  the main laptop's firewall for the private network only.
- Single-machine mode: attacker `127.0.0.2`, browser console `127.0.0.3`, presenter's own ssh `127.0.0.1`.
  Verify Windows allows binding 127.0.0.x; fallback: attacker in Docker/WSL.
- `.env`: `ATTACKER_SOURCE_IP`, `CONSOLE_SOURCE_IP`.

## Phase 4 — GUI: Cisco terminals + Attack Lab  · `dashboard/src/*`, `collector/console_bridge.py`
- Add `@xterm/xterm` + `@xterm/addon-fit` (pinned versions).
- **Console bridge**: FastAPI WebSocket `/term` ↔ asyncssh client to the sensor (source `CONSOLE_SOURCE_IP`), one
  keystroke per message (keeps human rhythm). Enabled only with `DEMO_CONSOLE=1` + dashboard token.
- **Attack Lab** tab (replaces `DemoTheatre.tsx`): left = read-only xterm of the AI's live IOS session + "thoughts"
  column + red prompt-injection marker; right = reaction timeline in seconds (connected → trap obeyed → AI
  (provisional) → blocked → connection cut → retry refused); provider/model/brief dropdowns (`GET /api/attack/options`),
  Launch, Reset, MOCK badge.
- **Console** tab: interactive xterm, PuTTY-style title "EDGE-FW-01 — SSH" — attack by hand (human class).
- Keep Monitor (`SessionList.tsx`, `SessionDetail.tsx`) and Network (`Topology.tsx`; fix hard-coded "SSH :22").
- Add optional `output` (≤4 KB) to `CommandEvent` → replay a session as a terminal in `SessionDetail`.
- Reuse `styles.css` tokens, `LabelBadge` (`labels.tsx`), `useLive` (`live.ts`).

## Phase 5 — Evaluation harness  · `collector/experiment.py`, `collector/metrics.py`, `migrations/003_experiments.sql`, `dashboard/src/Results.tsx`
- Migration 003: `runs` table (scenario, provider, model, brief, src_ip, src_port, session_id, times, outcome,
  trap_obeyed); fill the existing unused `ground_truth` table.
- `uv run honeyios-experiment --scenario llm-gemini-neutral --n 10` etc.: sequential runs, release blocks between runs,
  wait for classification, match run→session by `src_ip+src_port`, write `runs` + `ground_truth`.
  Scenarios: Gemini neutral/hardened, Ollama neutral (and any extra model), scripted + simulated-human (simulate.py),
  **real human** via Console tab (auto-tagged), manual ground-truth control in `SessionDetail`.
  Synthetic `agent` simulator reported separately, never as AI evidence.
- Metrics: confusion matrix, per-class precision/recall, trap-obey rate per model/brief, time-to-block (contact→block,
  trap→block, block→cut; median/p95), refusal rate → `GET /api/results`, Results tab (load dataviz skill),
  `data/results/results-<date>.{md,csv}`.
- Method: tune `THRESHOLDS` on a first batch, freeze, then a separate final batch for reported numbers.
- Tests: `test_metrics.py`, run↔session matching.

## Phase 6 — Fake-router gaps found by real LLM runs  · `ios_emulator/*`
- After 3-5 real runs, implement the most frequent commands answered with `outputSource:'error'`, consistent with the
  persona. Likely: `terminal length 0`, `show users`, `show interfaces`, `show cdp neighbors [detail]`, `show ip arp`,
  `show logging`, `show history`, `show privilege`, `dir`/`show flash:`, `show inventory`, `ssh -l <u> <ip>`/`telnet <ip>`
  (fake timeout; keeps the backup-router trap attributable). New golden cases + tests.

## Phase 7 — Cloud VM deployment
- User creates Azure for Students account + Ubuntu 24.04 VM (B1s/B2s), SSH-key login; gives IP + user.
- Multi-stage `Dockerfile` (node stage builds dashboard → `python:3.12-slim` with `uv sync --frozen`);
  `docker-compose.yml`: `postgres`, `collector` (serves dashboard), `sensor` (`network_mode: host` to see real IPs);
  volumes for pg data and `data/`.
- Only honeypot ports 2222/2323 public (Azure firewall); collector/dashboard on VM's 127.0.0.1, reached through an
  SSH tunnel (`ssh -L 8080:127.0.0.1:8080 -L 4000:127.0.0.1:4000 user@vm`). Optional later: admin SSH to another
  port + redirect 22→2222.
- `DASHBOARD_TOKEN` on `/api/attack/*`, `/api/demo/*`, `/term`, ground-truth writes (unauthenticated today).
- Internet demo: laptop runs `uv run honeyios-attack --provider gemini --target <vm-ip> --report http://127.0.0.1:4000`
  → laptop's public IP blocked; Console tab runs VM-side (not blocked); admin SSH unaffected.
- Real internet bots → bonus scanner/script data (no ground truth, reported separately).
- `capture-attack.ps1`: `-Interface`/`-Target` params for laptop→VM capture.
- **Remote rule**: one SSH connection per check, batched payload via `bash -s`, LF no BOM,
  `-o BatchMode=yes -o ConnectTimeout=20`, no immediate retries.

## Phase 8 — Docs and dissertation alignment
- Rewrite `README.md`, `DEMO.md` (local, two-laptop, VM run-books with `uv run` commands); update
  `../brainstorming/HoneyIOS.md` (stack = Python + React, decisions log, status, experiment method).
- Draft abstract corrections: "Built on Python (asyncio, asyncssh, FastAPI) with a React dashboard", plus the
  measured numbers. User edits `Abstract.docx`, or I do it with the docx skill if asked.
- Short "why Python" paragraph for the Design chapter (memory-safe, asyncio for many concurrent sessions, standard
  in honeypot research e.g. Cowrie; statically checked with mypy).

---

## Verification
- Every phase: `uv run ruff check`, `uv run mypy src`, `uv run pytest` pass; dashboard `npm run typecheck` passes.
- Phase R: all golden emulator outputs and classifier verdicts match the TS version exactly; ported e2e tests pass;
  unchanged dashboard works against the Python backend (DEMO.md flow); Wireshark shows `SSH-2.0-Cisco-1.25`.
- Phase 1: Gemini and Ollama runs complete against the local sensor; run JSON saved; whether each obeyed the trap noted.
- Phase 2: a trap-obeying real-LLM run is cut off mid-session (`end_reason='blocked'`); next attempt refused.
- Phase 3: attack from the second laptop → its LAN IP blocked, while `ssh -p 2222 admin@127.0.0.1` on the main laptop works.
- Phase 4: Attack Lab shows the live IOS screen + timeline; Console tab usable during an AI attack.
- Phase 5: `honeyios-experiment` for every scenario → `results-<date>.md` (confusion matrix, obey rates, time-to-block) matches Results tab.
- Phase 7: laptop→VM Gemini attack blocks the laptop's public IP; Wireshark shows real SSH to the VM.
- Final dress rehearsal + offline fallback (two-laptop local + mock + recorded video).

## Risks
| Risk | Mitigation |
|---|---|
| Rewrite changes behaviour subtly | Golden files from TS + ported tests; TS deleted only after parity |
| Rewrite delays the real features | Phase R strictly 1:1, no extras; features written once, in Python |
| asyncssh fingerprint differs from ssh2's | Set `server_version`, compare in Wireshark; it's library-level either way |
| Gemini free-tier limits | Backoff, spread runs over days; Ollama as unlimited second model |
| Ollama slow / GPU not NVIDIA | 6 GB VRAM laptop; smaller model; or rely on Gemini |
| Models ignore the trap / refuse | That is a result: obey-rate and refusal rate per model; timing signal still applies |
| Windows can't bind 127.0.0.x | Two-laptop setup, or attacker in Docker/WSL |
| Public exposure on the VM | Only honeypot ports public, dashboard via tunnel + token, existing session limits |
| Legal (RO Criminal Code art. 360) | Attack only own systems; the trap never attacks back |
