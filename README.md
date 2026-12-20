# HoneyIOS

Fake Cisco routers that record attackers and tell humans, scripts and AI agents apart.
Full specification: `../brainstorming/HoneyIOS.md`. Work plan: `PLAN.md`.

Python 3.12 (asyncio, asyncssh, FastAPI, asyncpg, Pydantic) with a React dashboard.

## Layout

| Path | What it is |
|---|---|
| `src/honeyios/shared` | Event formats (Pydantic), the single source of truth; the dashboard's types are generated from them |
| `src/honeyios/ios_emulator` | The fake router: IOS modes, command parser, output templates, traps, consistency checker |
| `src/honeyios/sensor` | SSH and Telnet listeners, terminal handling, event file + upload to the collector |
| `src/honeyios/collector` | Event ingestion (PostgreSQL), classifier, blocking, read API, WebSocket for the dashboard |
| `src/honeyios/attacker` | An LLM-driven attacker for demos, run only against your own honeypot (`DEMO.md`) |
| `src/honeyios/simulate.py` | Scripted, agent-like and human-like simulated attackers |
| `dashboard/` | React dashboard: sessions by label, blocked attackers, verdict and replay of each session |
| `tests/` | pytest suites; `tests/golden/` holds the behaviour recorded from the original TypeScript version |

## Setup

```bash
uv sync                      # Python 3.12 environment from uv.lock
cd dashboard && npm install  # dashboard dependencies
```

Configuration lives in `.env` (copy `.env.example`).

## Commands

```bash
uv run pytest                # all tests
uv run ruff check src tests  # lint
uv run mypy                  # strict type check
uv run honeyios-repl         # talk to the fake router in this terminal
uv run honeyios-sensor       # SSH on SSH_PORT (2222), Telnet on TELNET_PORT (2323)
uv run honeyios-db-create    # create the database named in DATABASE_URL
uv run honeyios-migrate      # create the tables
uv run honeyios-collector    # ingestion API on COLLECTOR_PORT (4000)
uv run honeyios-attack       # the LLM attacker (provider from ATTACKER_LLM)
uv run honeyios-simulate script|agent|human
cd dashboard && npm run dev  # http://localhost:5173 (talks to the collector through a proxy)
```

After changing `src/honeyios/shared/events.py`: `uv run honeyios-schema`, then `npm run gen:types` in `dashboard/`.

`http://localhost:5173/?session=<id>` opens one session's replay directly.

Try it locally:

```bash
ssh -p 2222 admin@127.0.0.1       # password: admin
telnet 127.0.0.1 2323             # needs a telnet client
```

Every session is written to `data/events-<sensor>.jsonl`, and uploaded to the collector when `COLLECTOR_URL` is set.
