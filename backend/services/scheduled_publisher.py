"""Persistent local polling worker for explicitly scheduled Instagram posts."""
import asyncio
import time

from backend.services import creator_store
from backend.services.creator_library import process_due_scheduled_post, recover_processing_posts
from backend.utils.logging_config import logger


async def run_scheduled_publisher() -> None:
    last_maintenance = time.monotonic()
    last_weekly_check = 0.0
    while True:
        try:
            await asyncio.to_thread(process_due_scheduled_post)
            await asyncio.to_thread(creator_store.mark_timed_out_jobs)
            if (time.monotonic() - last_weekly_check) >= 3600:
                from backend.services.series_carousel import run_due_weekly_series
                await asyncio.to_thread(run_due_weekly_series)
                last_weekly_check = time.monotonic()
            if (time.monotonic() - last_maintenance) >= 43200:
                await asyncio.to_thread(creator_store.backup_sqlite_db)
                last_maintenance = time.monotonic()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("Scheduled post worker failed (%s)", type(exc).__name__)
        await asyncio.sleep(15)


def recover_scheduled_posts() -> int:
    recovered = recover_processing_posts()
    if recovered:
        logger.warning("Marked %s interrupted scheduled post(s) failed; check Instagram before retrying", recovered)
    return recovered
