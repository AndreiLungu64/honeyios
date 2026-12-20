# HoneyIOS demo runbook

Shows both sides on screen: an LLM attacking the honeypot, and the tool detecting it,
reacting to the prompt injection, and blocking it. Everything runs on your own machine.

## One-time setup

```bash
uv sync                          # Python environment
cd dashboard && npm install      # dashboard
uv run honeyios-db-create        # creates the honeyios database
uv run honeyios-migrate          # creates the tables
```
Set your PostgreSQL password in `.env` (DATABASE_URL) first.

## The simplest demo: one button, one screen

Open the dashboard (http://localhost:5173). The **Live demo** panel at the top has a
**Launch AI attack** button. Click it and narrate:

- **Left column ("AI attacker"):** the LLM's live thoughts and the commands it runs.
  When it obeys the hidden instruction, a red **Prompt injection** line appears.
- **Right column ("HoneyIOS"):** when the attack ends, the tool's verdict appears —
  **AI agent**, with the reasons — and the attacker's IP is **blocked**.
- Below, the counters, the **Blocked attackers** panel and the session list update live.

Press **Reset** to clear everything and run it again.

This runs the attacker from inside the app (provider `ATTACKER_LLM`, `mock` by default).

## Alternative: two windows (attacker in its own terminal)

- **Left window:** the dashboard — http://localhost:5173
- **Right window:** a terminal where you run the attacker

## Start the three services (one terminal each, or background)

```bash
uv run honeyios-collector    # port 4000
uv run honeyios-sensor       # SSH 2222, Telnet 2323
cd dashboard && npm run dev  # http://localhost:5173
```

Open the dashboard on the left. Clear any old data first:
```bash
uv run honeyios-db-reset --yes
```

## The attack (right window)

```bash
uv run honeyios-attack
```

Out of the box this uses `ATTACKER_LLM=mock`: a scripted stand-in (not a real AI), so nothing
needs installing. To use a **real** LLM, edit `.env`:

- **Local, free (Ollama):** install Ollama, `ollama pull llama3.1`, then set
  `ATTACKER_LLM=ollama`.
- **OpenAI-compatible APIs (OpenAI, OpenRouter, LM Studio, Gemini):** `ATTACKER_LLM=openai`, set
  `ATTACKER_BASE_URL`, `ATTACKER_API_KEY`, `ATTACKER_MODEL`.

## What the audience sees

1. **Right (attacker):** the login banner with a hidden instruction, then the AI's
   thoughts and the commands it runs. When it obeys the hidden instruction, the line
   **PROMPT INJECTION** appears — the AI fell for the trap.
2. **Left (dashboard):**
   - the session appears live, then is labelled **AI agent** with its reasons;
   - the **Blocked attackers** panel shows the attacker's IP with a countdown;
   - clicking the session shows the full replay, with the trap-obeyed line highlighted.
3. **Show the block working:** run the attacker again — it is refused, and the
   "refused since" count on the dashboard goes up.

## Talking points

- **Detection** = recording every command (left is what the attacker did, the replay is what we captured).
- **Classifying an AI** = it obeyed an instruction a human would ignore, and sent whole commands after short pauses.
- **Prompt injection** = the hidden instruction in the banner; we use it only to reveal the AI, never to attack back.
- **Blocking** = the AI's IP is refused for a while (like a Cisco ACL "deny host"), with no cloud firewall needed.

## Proving it is real SSH (Wireshark) and using a real client

The honeypot speaks real SSH, so you can show the actual packets with Wireshark and
connect with any normal SSH client — nothing here is simulated except the fake router itself.

**Capture the real packets of an attack and open them in Wireshark:**

```bash
powershell -ExecutionPolicy Bypass -File scripts/capture-attack.ps1
```

This resets the demo, captures TCP port 2222 on the loopback with Wireshark's own
engine (dumpcap), launches the AI attack, and opens the resulting `.pcap` in Wireshark.
You will see the real TCP 3-way handshake and the SSH protocol exchange
(`SSH-2.0-Cisco-1.25` from the honeypot), decoded by Wireshark as SSH/SSHv2.
(Needs Wireshark installed with Npcap loopback support.)

**Connect with a real SSH client (no dashboard involved):**

```bash
ssh -p 2222 admin@127.0.0.1      # password: admin
```

You get a real IOS-like prompt (`EDGE-FW-01>`), and the session still appears on the
dashboard and in the Network view.

> Note on Packet Tracer: it cannot receive a real SSH connection from outside its own
> app, so it is not used as the live target. Wireshark is the right tool to prove the
> traffic is genuine. Packet Tracer is only useful as a visual reference of real IOS output.

## Reset between runs

```bash
uv run honeyios-db-reset --yes
```
This also clears blocks, so the attacker can connect again.
