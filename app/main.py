from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path

import httpx
from telegram import Bot

from .bot import build_bot
from .config import Config, ConfigError
from .monitor import Monitor
from .notify import NotificationService
from .scraper import SIIAUScraper
from .state import load_state, save_state


async def run_once(config: Config, dry_run: bool) -> int:
    client = httpx.AsyncClient(
        headers={"User-Agent": "Mozilla/5.0 (compatible; SIIAU-Sniper/1.0)"},
        timeout=15,
    )
    scraper = SIIAUScraper(
        client,
        config.siiau_ciclo,
        config.siiau_centro,
        config.jitter_min_seconds,
        config.jitter_max_seconds,
    )
    try:
        if dry_run:
            for clave in config.siiau_claves:
                registros = await scraper.fetch_clave(clave)
                print(f"Clave {clave}: {len(registros)} registros")
                print("NRC | CLAVE | MATERIA | SEC | CR | CUP | DIS | PROFESOR")
                for r in registros:
                    print(
                        f"{r.nrc} | {r.clave} | {r.materia} | {r.sec} | "
                        f"{r.cr} | {r.cup_total} | {r.dis} | {r.profesor or '-'}"
                    )
            return 0

        state_path = Path(os.getenv("STATE_PATH", "/app/data/state.json"))
        state, corrupt = load_state(state_path)
        bot = Bot(config.telegram_bot_token)
        notifier = NotificationService(bot, config.telegram_chat_id, config.ntfy_url, config.healthcheck_url)
        monitor = Monitor(config, state, state_path, notifier, client)
        if not state.claves:
            state.claves = list(config.siiau_claves)
        result = await monitor.run_cycle()
        print(result)
        return 0
    finally:
        await client.aclose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    require_telegram = not args.dry_run
    try:
        config = Config.from_env(require_telegram=require_telegram)
    except ConfigError as exc:
        logging.error("Configuracion invalida: %s", exc)
        return 2

    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    if args.once:
        return asyncio.run(run_once(config, args.dry_run))

    state_path = Path(os.getenv("STATE_PATH", "/app/data/state.json"))
    state, corrupt = load_state(state_path)
    if not state.claves:
        state.claves = list(config.siiau_claves)

    client = httpx.AsyncClient(
        headers={"User-Agent": "Mozilla/5.0 (compatible; SIIAU-Sniper/1.0)"},
        timeout=15,
    )
    bot = Bot(config.telegram_bot_token)
    notifier = NotificationService(
        bot,
        config.telegram_chat_id,
        config.ntfy_url,
        config.healthcheck_url,
    )
    monitor = Monitor(config, state, state_path, notifier, client)
    application = build_bot(config, state, monitor, state_path, notifier)
    application.bot_data["httpx_client"] = client
    application.bot_data["corrupt_state"] = corrupt
    application.run_polling(allowed_updates=["message"], drop_pending_updates=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
