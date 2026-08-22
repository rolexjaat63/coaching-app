"""
Telegram Bot Worker: Live Sync Listener & Channel Backfill.
Runs 24/7 as worker process on Render/Heroku.
"""
import asyncio
import logging
import os
import sys
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("bot.listener")

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from telethon import events
from telegram_client import client, ensure_connected
from ingest import ingest_message
from database import SessionLocal
from models import Batch


async def backfill_channel(channel_ref: str):
    """
    Scans full historical messages from Telegram channel/group and imports into database.
    Safe for background task execution.
    """
    logger.info(f"Starting channel backfill for: {channel_ref}")
    await ensure_connected()
    added, skipped = 0, 0

    try:
        # Resolve target channel/entity
        entity = await client.get_entity(channel_ref)
        async for message in client.iter_messages(entity, reverse=True):
            if not (message.video or message.document):
                continue
            res = ingest_message(message, channel_ref)
            if res == "added":
                added += 1
            elif res == "skipped_duplicate":
                skipped += 1

        db = SessionLocal()
        try:
            db.query(Batch).filter(Batch.channel_ref == str(channel_ref)).update({"backfilled": True})
            db.commit()
        finally:
            db.close()

        logger.info(f"Backfill finished for {channel_ref}: Added {added}, Skipped {skipped}")
        return {"status": "success", "added": added, "skipped": skipped}
    except Exception as e:
        logger.error(f"Error during backfill for {channel_ref}: {e}")
        return {"status": "error", "message": str(e), "added": added, "skipped": skipped}


async def run_live_listener():
    """Starts live event listener for incoming messages."""
    await ensure_connected()
    me = await client.get_me()
    logger.info(f"Connected as Telegram user/bot: {getattr(me, 'first_name', '')} (@{getattr(me, 'username', '')})")

    @client.on(events.NewMessage())
    async def handler(event):
        if not (event.message.video or event.message.document):
            return
        try:
            chat = await event.get_chat()
            channel_ref = getattr(chat, "username", None)
            if channel_ref:
                channel_ref = f"@{channel_ref}"
            else:
                channel_ref = str(event.chat_id)

            logger.info(f"New incoming media in {channel_ref} (Message ID: {event.message.id})")
            ingest_message(event.message, channel_ref)
        except Exception as e:
            logger.error(f"Error processing new message event: {e}")

    logger.info("Live Telegram sync listener active. Ready to ingest posts.")
    while True:
        try:
            await client.run_until_disconnected()
        except Exception as e:
            logger.warning(f"Connection dropped ({e}), reconnecting in 5 seconds...")
            await asyncio.sleep(5)
            await ensure_connected()


if __name__ == "__main__":
    asyncio.run(run_live_listener())
