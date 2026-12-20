# HoneyIOS

Fake Cisco routers that record attackers and tell humans, scripts and AI agents apart.
Full specification: `../brainstorming/HoneyIOS.md`.

## Layout

| Path | What it is |
|---|---|
| `packages/shared` | Event formats (Zod schemas) shared by every part |
| `packages/ios-emulator` | The fake router: IOS modes, command parser, output templates, traps, consistency checker |
| `apps/sensor` | SSH and Telnet listeners, terminal handling, event file + upload to the collector |
| `apps/collector` | Event ingestion (PostgreSQL), classifier, read API, WebSocket for the dashboard |
| `apps/dashboard` | React dashboard: sessions by label, blocked attackers, verdict and replay of each session |
| `apps/attacker` | An LLM-driven attacker for demos, run only against your own honeypot (`DEMO.md`) |

For a full attack-and-defend walkthrough, see `DEMO.md`.

## Commands

```bash
npm install
npm test             # all tests
npm run typecheck
npm run repl         # talk to the fake router in this terminal
npm run sensor       # SSH on SSH_PORT (2222), Telnet on TELNET_PORT (2323)
npm run migrate      # create the database tables (needs DATABASE_URL)
npm run collector    # ingestion API on COLLECTOR_PORT (4000)
npm run dashboard    # http://localhost:5173 (talks to the collector through a proxy)
```

`http://localhost:5173/?session=<id>` opens one session's replay directly.

Configuration lives in `.env` (copy `.env.example`).

Try it locally:

```bash
ssh -p 2222 admin@127.0.0.1       # password: admin
telnet 127.0.0.1 2323             # needs a telnet client
```

Every session is written to `data/events-<sensor>.jsonl`, and uploaded to the collector when `COLLECTOR_URL` is set.
