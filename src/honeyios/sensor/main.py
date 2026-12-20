import asyncio
import contextlib
import logging
from dataclasses import asdict

from .hostkey import load_host_key
from .runtime import create_runtime
from .ssh_server import start_ssh_server
from .telnet_server import start_telnet_server


async def run() -> None:
    rt = create_runtime()
    cfg = rt.config
    print(f"[sensor] {cfg.sensor_id} ({cfg.region})", flush=True)
    print(f"[sensor] trap tokens: {asdict(rt.tokens)}", flush=True)
    print(f"[sensor] collector: {cfg.collector_url or 'none (local file only)'}", flush=True)

    rt.blocklist.start()
    ssh = await start_ssh_server(cfg.ssh_port, load_host_key(), rt.create_session, rt)
    print(f"[ssh] listening on port {cfg.ssh_port}", flush=True)
    telnet = await start_telnet_server(cfg.telnet_port, rt.create_session, rt)
    print(f"[telnet] listening on port {cfg.telnet_port}", flush=True)
    try:
        await asyncio.Event().wait()
    finally:
        print("[sensor] shutting down", flush=True)
        rt.blocklist.stop()
        ssh.close()
        telnet.close()
        await rt.sink.flush()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run())


if __name__ == "__main__":
    main()
