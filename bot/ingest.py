"""
Ingestion logic: processes a single Telegram message into ContentItem record.
"""
import os
import sys
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy.exc import IntegrityError
from database import SessionLocal
from models import Batch, ContentItem
from caption_parser import parse_caption, extract_media_info

logger = logging.getLogger("ingest")


def ingest_message(message, channel_ref: str, batch_id: str = None) -> str:
    """
    Analyzes message and persists valid lecture video/PDF to database.
    Returns: 'added' | 'skipped_duplicate' | 'ignored'
    """
    kind, duration, size, mime = extract_media_info(message)
    if kind is None:
        return "ignored"

    raw_text = getattr(message, "raw_text", None) or getattr(message, "message", "") or ""
    batch_name, title = parse_caption(raw_text)

    # If title wasn't in caption, fall back to file name or default
    if not title:
        doc = getattr(message, "document", None)
        if doc and hasattr(doc, "attributes"):
            for attr in doc.attributes:
                if hasattr(attr, "file_name") and attr.file_name:
                    title = attr.file_name
                    break
        if not title:
            title = f"{kind.capitalize()} - {message.id}"

    db = SessionLocal()
    try:
        batch = None
        if batch_id:
            batch = db.query(Batch).filter(Batch.id == batch_id).first()

        if not batch:
            query = db.query(Batch).filter(Batch.channel_ref == str(channel_ref))
            if batch_name:
                matched = query.filter(Batch.name.ilike(batch_name)).first()
                batch = matched or query.first()
            else:
                batch = query.first()

        if not batch:
            # Try chat_id matching if channel_ref format differs
            chat_id_str = str(getattr(message, "chat_id", ""))
            batch = db.query(Batch).filter(Batch.channel_ref == chat_id_str).first()
            if not batch:
                return "ignored"


        chat_id_val = getattr(message, "chat_id", None)
        if chat_id_val is None and hasattr(message, "peer_id"):
            chat_id_val = getattr(message.peer_id, "channel_id", getattr(message.peer_id, "chat_id", None))
        if chat_id_val is None:
            chat_id_val = 0

        item = ContentItem(
            batch_id=batch.id,
            kind=kind,
            title=title or f"Content #{message.id}",
            duration_seconds=duration,
            file_size=size or 0,
            mime_type=mime or "video/mp4",
            tg_chat_id=str(chat_id_val),
            tg_message_id=message.id,
        )
        db.add(item)
        db.commit()
        logger.info(f"Ingested item: {item.title} ({kind}) for batch {batch.name}")
        return "added"

    except IntegrityError:
        db.rollback()
        return "skipped_duplicate"
    except Exception as e:
        db.rollback()
        logger.error(f"Error ingesting message {message.id}: {e}")
        return "error"
    finally:
        db.close()
