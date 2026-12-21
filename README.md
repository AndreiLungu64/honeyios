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

