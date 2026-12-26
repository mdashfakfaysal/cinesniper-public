"""Standalone headless monitoring daemon — runs completely independently of the dashboard."""
from __future__ import annotations

import asyncio
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import load_settings
from app.main import CineSniperRuntime


async def main() -> None:
    settings = load_settings()
    settings.auto_start_monitor = True
    runtime = CineSniperRuntime(settings, acquire_lock=True)
    stop_event = asyncio.Event()

    def _handle_stop(*_: object) -> None:
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_stop)
        except (ValueError, OSError):
            pass

    await runtime.startup()
    print(f"CineSniper headless daemon running (provider={settings.provider}, db={settings.resolved_db_path})")
    print("Closing the dashboard does NOT stop this daemon. Press Ctrl+C to stop.")
    try:
        await stop_event.wait()
    finally:
        await runtime.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
