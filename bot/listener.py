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

import re
from telethon import events
from telegram_client import client, ensure_connected
from ingest import ingest_message
from database import SessionLocal
from models import Batch


async def resolve_channel_entity(target_ref: str):
    """
    Robust entity resolver supporting:
    - https://t.me/c/1234567890/123 (private post links)
    - https://t.me/channel_name
    - @channel_name
    - -1001234567890 or 1234567890 (numeric IDs)
    - Invite links (t.me/+... / t.me/joinchat/...)
    """
    ref = str(target_ref).strip()
    
    # 1. Message link: https://t.me/c/1234567890/...
    m_c = re.search(r"t\.me/c/(\d+)", ref)
    if m_c:
        cid = int(f"-100{m_c.group(1)}")
        return await client.get_entity(cid)
    
    # 2. Public link: https://t.me/username
    m_pub = re.search(r"t\.me/([a-zA-Z0-9_]+)/?$", ref)
    if m_pub and not ref.startswith("t.me/+"):
        return await client.get_entity(m_pub.group(1))

    # 3. Numeric ID: -1001234567890 or 1234567890
    if ref.startswith("-100") and ref[4:].isdigit():
        return await client.get_entity(int(ref))
    if ref.lstrip("-").isdigit():
        try:
            return await client.get_entity(int(ref))
        except Exception:
            return await client.get_entity(int(f"-100{ref.lstrip('-')}"))

    # 4. Join invite link hash if t.me/+...
    if "+" in ref or "joinchat" in ref:
        invite_hash = ref.split("+")[-1].split("/")[-1]
        try:
            from telethon.tl.functions.messages import ImportChatInviteRequest, CheckChatInviteRequest
            try:
                updates = await client(ImportChatInviteRequest(invite_hash))
                return updates.chats[0]
            except Exception:
                check = await client(CheckChatInviteRequest(invite_hash))
                return getattr(check, "chat", None)
        except Exception as e:
            logger.warning(f"Could not join invite link {ref}: {e}")

    # 5. Direct username or raw entity
    return await client.get_entity(ref)


async def backfill_channel(channel_ref: str, batch_id: str = None):
    """
    Scans full historical messages from Telegram channel/group and imports into database.
    Safe for background task execution.
    """
    logger.info(f"Starting channel backfill for: {channel_ref} (batch_id={batch_id})")
    await ensure_connected()
    added, skipped = 0, 0

    try:
        # Resolve target channel/entity
        entity = await resolve_channel_entity(channel_ref)
        async for message in client.iter_messages(entity, limit=500):
            if not message.media:
                continue
            res = ingest_message(message, channel_ref, batch_id=batch_id)
            if res == "added":
                added += 1
            elif res == "skipped_duplicate":
                skipped += 1


        db = SessionLocal()
        try:
            if batch_id:
                db.query(Batch).filter(Batch.id == batch_id).update({"backfilled": True, "last_sync_error": None})
            else:
                db.query(Batch).filter(Batch.channel_ref == str(channel_ref)).update({"backfilled": True, "last_sync_error": None})
            db.commit()
        finally:
            db.close()

        logger.info(f"Backfill finished for {channel_ref}: Added {added}, Skipped {skipped}")
        return {"status": "success", "added": added, "skipped": skipped}
    except Exception as e:
        err_msg = str(e)
        logger.error(f"Error during backfill for {channel_ref}: {err_msg}")
        db = SessionLocal()
        try:
            if batch_id:
                db.query(Batch).filter(Batch.id == batch_id).update({"backfilled": False, "last_sync_error": err_msg[:250]})
                db.commit()
        except Exception:
            pass
        finally:
            db.close()
        return {"status": "error", "message": err_msg, "added": added, "skipped": skipped}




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
