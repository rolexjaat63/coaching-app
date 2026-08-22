"""
Caption Parser & Media Info Extractor.
Extracts Batch, Title, Duration, Size, and Mime-Type from Telegram messages.
"""
import re

BATCH_RE = re.compile(r"^(?:batch|course|subject)\s*[:=\-]\s*(.+)$", re.IGNORECASE)
TITLE_RE = re.compile(r"^(?:title|topic|lecture|chapter)\s*[:=\-]\s*(.+)$", re.IGNORECASE)


def parse_caption(caption: str):
    """
    Parses batch name and lecture title from message caption.
    Supports formats like:
        Batch: Python DSA
        Title: Lecture 1 - Introduction
    """
    if not caption:
        return None, None

    batch_name, title = None, None
    lines = [line.strip() for line in caption.splitlines() if line.strip()]

    for line in lines:
        if not batch_name:
            m_batch = BATCH_RE.match(line)
            if m_batch:
                batch_name = m_batch.group(1).strip()
                continue

        if not title:
            m_title = TITLE_RE.match(line)
            if m_title:
                title = m_title.group(1).strip()
                continue

    # Fallback if no specific prefix is used
    if not batch_name and len(lines) >= 2:
        batch_name = lines[0].strip()
        title = lines[1].strip()
    elif not title and len(lines) == 1 and not batch_name:
        title = lines[0].strip()

    return batch_name, title


def extract_media_info(message):
    """
    Returns (kind, duration_seconds, file_size, mime_type) from a Telethon message.
    Kind: 'video' | 'pdf' | None
    """
    if message.video:
        duration = getattr(message.video, "duration", None)
        size = getattr(message.video, "size", None)
        mime = getattr(message.video, "mime_type", "video/mp4")
        return "video", duration, size, mime

    if message.document:
        mime = (message.document.mime_type or "").lower()
        size = getattr(message.document, "size", None)
        name = ""
        duration = None

        for attr in getattr(message.document, "attributes", []):
            if hasattr(attr, "file_name") and attr.file_name:
                name = attr.file_name.lower()
            if hasattr(attr, "duration") and attr.duration:
                duration = attr.duration

        if mime == "application/pdf" or name.endswith(".pdf"):
            return "pdf", None, size, "application/pdf"

        if mime.startswith("video/") or name.endswith((".mp4", ".mkv", ".mov", ".webm", ".avi", ".ts", ".m4v", ".flv")):
            return "video", duration, size, mime or "video/mp4"

        # Fallback: If document has duration or video keyword, treat as video; otherwise as study PDF/doc
        if duration or "video" in mime:
            return "video", duration, size, mime or "video/mp4"
        return "pdf", None, size, mime or "application/pdf"

    if message.photo:
        return "pdf", None, 0, "image/jpeg"

    return None, None, None, None

