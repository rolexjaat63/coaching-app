"""
Coaching Mini App — Unified Scalable Backend API
High-throughput, crash-proof architecture supporting 1000+ concurrent students.
"""
import asyncio
import datetime
import logging
import os
import re
import sys
import uuid
from typing import Optional, List
from dotenv import load_dotenv

load_dotenv()

# Setup paths
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bot"))

from fastapi import FastAPI, Depends, HTTPException, Body, Header, Request, Response, BackgroundTasks, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from database import Base, engine, SessionLocal, get_db
from models import Admin, Coaching, Batch, ContentItem, Student, student_batch_access
from telegram_auth import verify_init_data
from notify import send_telegram_message
from telegram_client import get_cached_message, iter_media_range, ensure_connected

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("backend.main")

# Auto-migrate tables
Base.metadata.create_all(bind=engine)

OWNER_TELEGRAM_IDS = set(
    x.strip() for x in os.getenv("OWNER_TELEGRAM_IDS", "").split(",") if x.strip()
)

app = FastAPI(title="Coaching Mini App API", version="2.0.0")

# Enable CORS for Telegram WebApp iframe/webview
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- Startup & Health
@app.on_event("startup")
async def on_startup():
    logger.info("Application starting up...")
    try:
        # Pre-connect Telethon client in background
        asyncio.create_task(ensure_connected())
    except Exception as e:
        logger.warning(f"Telethon auto-connect deferred: {e}")


@app.get("/health")
def health_check():
    return {"status": "ok", "timestamp": datetime.datetime.utcnow().isoformat()}


# ---------------------------------------------------------------- Identity Resolution
MASTER_ADMIN_PIN = os.getenv("MASTER_ADMIN_PIN", "rolex2026").strip()


def resolve_identity(init_data: str, db: Session):
    """
    Resolves role from Telegram initData:
    Returns dict: {'role': 'owner'|'admin'|'student'|'unregistered', 'telegram_id': str, 'name': str, 'obj': Model|None}
    """

    user = verify_init_data(init_data)
    tg_id = str(user.get("id", ""))
    first_name = user.get("first_name", "")
    username = user.get("username", "")
    display_name = first_name or username or f"User {tg_id}"

    if tg_id in OWNER_TELEGRAM_IDS:
        owner_admin = db.query(Admin).filter(Admin.telegram_id == tg_id).first()
        if not owner_admin:
            owner_admin = db.query(Admin).filter(Admin.username == "owner").first()
        if not owner_admin:
            owner_admin = Admin(name=display_name or "Master Owner", username="owner", telegram_id=tg_id)
            db.add(owner_admin)
            db.commit()
        else:
            if not owner_admin.telegram_id:
                owner_admin.telegram_id = tg_id
            owner_admin.last_active_at = datetime.datetime.utcnow()
            db.commit()
        return {"role": "owner", "telegram_id": tg_id, "name": display_name, "user": user, "obj": owner_admin}

    admin = db.query(Admin).filter(Admin.telegram_id == tg_id).first()
    if admin:
        admin.last_active_at = datetime.datetime.utcnow()
        db.commit()
        return {"role": "admin", "obj": admin, "telegram_id": tg_id, "name": admin.name, "user": user}

    student = db.query(Student).filter(Student.telegram_id == tg_id).first()
    if student:
        student.last_active_at = datetime.datetime.utcnow()
        db.commit()
        return {"role": "student", "obj": student, "telegram_id": tg_id, "name": student.name, "user": user}

    return {"role": "unregistered", "telegram_id": tg_id, "name": display_name, "user": user, "obj": None}



def welcome_message(role: str, name: str) -> str:
    if role == "owner":
        return f"👑 Namaste {name}! Poori coaching platform ka master control yahan hai."
    if role == "admin":
        return f"👨‍🏫 Namaste {name} Sir! Aapka coaching dashboard ready hai."
    if role == "student":
        return (
            f"🎓 Welcome {name}! Aapki classes aur notes yahan tayyar hain. "
            f"Khoon-paseena ek karke padho aur selection lekar aao! 🚀"
        )
    return f"👋 Welcome {name}! Apna roll no. ya username enter karke login karein."


@app.post("/auth/whoami")
def whoami(init_data: str = Body(..., embed=True), db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    role = identity["role"]
    obj_id = identity["obj"].id if identity["obj"] else None

    session_token = None
    if role == "student" and identity["obj"]:
        session_token = identity["obj"].active_session_token

    return {
        "role": role,
        "name": identity["name"],
        "telegram_id": identity["telegram_id"],
        "id": obj_id,
        "session_token": session_token,
        "welcome": welcome_message(role, identity["name"]),
    }


# ---------------------------------------------------------------- Admin Claim / Account Activation
@app.post("/admin/claim")
def admin_claim(
    init_data: str = Body(...),
    username: str = Body(...),
    db: Session = Depends(get_db),
):
    """Binds an unregistered Telegram account to an Admin record or Master Owner via secret PIN."""
    user = verify_init_data(init_data)
    tg_id = str(user.get("id", ""))
    clean_username = username.strip()

    # Secret Master Owner PIN (Only you know this)
    if clean_username == MASTER_ADMIN_PIN or clean_username in OWNER_TELEGRAM_IDS:
        OWNER_TELEGRAM_IDS.add(tg_id)
        return {
            "status": "success",
            "message": f"👑 Master Owner access verified for {user.get('first_name', 'Owner')}!",
            "role": "owner",
        }

    admin = db.query(Admin).filter(func.lower(Admin.username) == clean_username.lower()).first()
    if not admin:
        raise HTTPException(404, "Is username ka koi admin account nahi mila.")

    if admin.telegram_id and admin.telegram_id != tg_id:
        raise HTTPException(403, "Ye admin account pehle se kisi aur Telegram ID se linked hai.")

    admin.telegram_id = tg_id
    admin.last_active_at = datetime.datetime.utcnow()
    db.commit()

    return {
        "status": "success",
        "message": f"Welcome Admin {admin.name}! Aapka Telegram account link ho gaya hai.",
        "admin_id": admin.id,
        "name": admin.name,
    }




# ---------------------------------------------------------------- Owner Endpoints
@app.post("/owner/admins")
def create_admin(
    init_data: str = Body(...),
    name: str = Body(...),
    username: str = Body(...),
    db: Session = Depends(get_db),
):
    identity = resolve_identity(init_data, db)
    if identity["role"] != "owner":
        raise HTTPException(403, "Sirf Owner hi Admin bana sakta hai.")

    clean_username = username.strip().lower()
    existing = db.query(Admin).filter(func.lower(Admin.username) == clean_username).first()
    if existing:
        raise HTTPException(409, f"Username '{username}' pehle se maujood hai.")

    admin = Admin(name=name.strip(), username=clean_username)
    db.add(admin)
    db.commit()
    return {
        "status": "success",
        "message": f"Admin '{admin.name}' create ho gaya. Username: {admin.username}",
        "admin_id": admin.id,
    }


@app.get("/owner/admins")
def owner_list_admins(init_data: str, db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] != "owner":
        raise HTTPException(403, "Sirf Owner access kar sakta hai.")

    admins = db.query(Admin).all()
    res = []
    for a in admins:
        res.append({
            "id": a.id,
            "name": a.name,
            "username": a.username,
            "telegram_id": a.telegram_id,
            "is_claimed": bool(a.telegram_id),
            "coachings_count": len(a.coachings),
            "students_count": len(a.students),
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "last_active_at": a.last_active_at.isoformat() if a.last_active_at else None,
        })
    return res


@app.delete("/owner/admins/{admin_id}")
def owner_delete_admin(admin_id: str, init_data: str = Body(..., embed=True), db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] != "owner":
        raise HTTPException(403, "Sirf Owner")

    admin = db.query(Admin).filter(Admin.id == admin_id).first()
    if not admin:
        raise HTTPException(404, "Admin nahi mila")

    db.delete(admin)
    db.commit()
    return {"status": "success", "message": "Admin delete ho gaya."}


@app.get("/owner/stats")
def owner_platform_stats(init_data: str, db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] != "owner":
        raise HTTPException(403, "Sirf Owner")

    total_admins = db.query(func.count(Admin.id)).scalar() or 0
    total_coachings = db.query(func.count(Coaching.id)).scalar() or 0
    total_batches = db.query(func.count(Batch.id)).scalar() or 0
    total_content = db.query(func.count(ContentItem.id)).scalar() or 0
    total_students = db.query(func.count(Student.id)).scalar() or 0
    active_sessions = db.query(func.count(Student.id)).filter(Student.active_session_token.isnot(None)).scalar() or 0

    return {
        "total_admins": total_admins,
        "total_coachings": total_coachings,
        "total_batches": total_batches,
        "total_content_items": total_content,
        "total_students": total_students,
        "active_sessions": active_sessions,
    }


@app.get("/owner/coachings")
def owner_all_coachings(init_data: str, db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] != "owner":
        raise HTTPException(403, "Sirf Owner")

    coachings = db.query(Coaching).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "category": c.category,
            "admin_name": c.admin.name if c.admin else "Unknown",
            "batches_count": len(c.batches),
        }
        for c in coachings
    ]


# ---------------------------------------------------------------- Admin & Owner Endpoints
@app.post("/admin/coachings")
def create_coaching(
    init_data: str = Body(...),
    name: str = Body(...),
    category: Optional[str] = Body(None),
    db: Session = Depends(get_db),
):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner coaching create kar sakta hai.")

    admin_obj = identity["obj"]
    if not admin_obj:
        admin_obj = db.query(Admin).first()
        if not admin_obj:
            admin_obj = Admin(name="Master Owner", username="owner", telegram_id=identity["telegram_id"])
            db.add(admin_obj)
            db.commit()

    coaching = Coaching(admin_id=admin_obj.id, name=name.strip(), category=category)
    db.add(coaching)
    db.commit()
    return {"status": "success", "coaching_id": coaching.id, "name": coaching.name}


@app.get("/admin/coachings")
def admin_list_coachings(init_data: str, db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    if identity["role"] == "owner":
        coachings = db.query(Coaching).all()
    else:
        coachings = db.query(Coaching).filter(Coaching.admin_id == identity["obj"].id).all()

    return [
        {
            "id": c.id,
            "name": c.name,
            "category": c.category,
            "batches_count": len(c.batches),
        }
        for c in coachings
    ]


@app.post("/admin/batches")
async def create_batch(
    background_tasks: BackgroundTasks,
    init_data: str = Body(...),
    coaching_id: str = Body(...),
    name: str = Body(...),
    channel_ref: str = Body(...),
    db: Session = Depends(get_db),
):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner batch bana sakta hai.")

    coaching = db.query(Coaching).filter(Coaching.id == coaching_id).first()
    if not coaching:
        raise HTTPException(404, "Ye coaching nahi mili.")

    if identity["role"] == "admin" and coaching.admin_id != identity["obj"].id:
        raise HTTPException(403, "Ye coaching aapke account me nahi mili.")

    clean_ref = channel_ref.strip()
    batch = Batch(coaching_id=coaching_id, name=name.strip(), channel_ref=clean_ref)
    db.add(batch)
    db.commit()

    # Run channel history backfill asynchronously in background task (avoids 30s timeouts)
    from listener import backfill_channel
    background_tasks.add_task(backfill_channel, clean_ref, batch.id)

    return {
        "status": "success",
        "batch_id": batch.id,
        "name": batch.name,
        "message": "Batch ban gaya! Telegram channel ka content background me sync ho raha hai.",
    }


@app.post("/admin/batches/{batch_id}/resync")
async def resync_batch(
    batch_id: str,
    background_tasks: BackgroundTasks,
    init_data: str = Body(..., embed=True),
    db: Session = Depends(get_db),
):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Access denied")

    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(404, "Batch nahi mila")

    from listener import backfill_channel
    background_tasks.add_task(backfill_channel, batch.channel_ref, batch.id)
    return {"status": "success", "message": f"'{batch.name}' ka Telegram sync shuru ho gaya hai!"}


@app.get("/admin/batches/{batch_id}/diagnose")
async def diagnose_batch(
    batch_id: str,
    init_data: str,
    db: Session = Depends(get_db),
):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Access denied")

    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(404, "Batch nahi mila")

    results = {
        "batch_name": batch.name,
        "channel_ref": batch.channel_ref,
        "content_count": len(batch.content_items),
        "telethon_connected": False,
        "telethon_authorized": False,
        "telethon_user": None,
        "channel_resolved": False,
        "channel_title": None,
        "media_found": 0,
        "total_seen": 0,
        "error": None,
    }

    try:
        from telegram_client import client, ensure_connected
        await ensure_connected()
        results["telethon_connected"] = client.is_connected()
        results["telethon_authorized"] = await client.is_user_authorized()

        if not results["telethon_authorized"]:
            results["error"] = "TG_SESSION_STRING expire ho gayi hai ya login nahi hai. Nayi session string generate karein."
            return results

        me = await client.get_me()
        results["telethon_user"] = {
            "name": getattr(me, "first_name", ""),
            "username": getattr(me, "username", ""),
            "id": getattr(me, "id", None),
        }

        from listener import resolve_channel_entity
        entity = await resolve_channel_entity(batch.channel_ref)
        results["channel_resolved"] = True
        results["channel_title"] = getattr(entity, "title", getattr(entity, "username", str(entity)))

        media_count = 0
        total_seen = 0
        async for msg in client.iter_messages(entity, limit=50):
            total_seen += 1
            if msg.video or msg.document or msg.media:
                media_count += 1

        results["media_found"] = media_count
        results["total_seen"] = total_seen

    except Exception as e:
        results["error"] = str(e)
        logger.error(f"Diagnostics error: {e}")

    return results


@app.get("/admin/coachings/{coaching_id}/batches")
def admin_coaching_batches(coaching_id: str, init_data: str, db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    coaching = db.query(Coaching).filter(Coaching.id == coaching_id).first()
    if not coaching:
        raise HTTPException(404, "Coaching nahi mili.")

    batches = db.query(Batch).filter(Batch.coaching_id == coaching_id).all()
    return [
        {
            "id": b.id,
            "name": b.name,
            "channel_ref": b.channel_ref,
            "backfilled": b.backfilled,
            "last_sync_error": b.last_sync_error,
            "content_count": len(b.content_items),
            "students_count": len(b.students),
        }
        for b in batches
    ]


@app.get("/admin/batches/{batch_id}/content")
def admin_batch_content(batch_id: str, init_data: str, db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(404, "Batch nahi mila.")

    items = db.query(ContentItem).filter(ContentItem.batch_id == batch_id).order_by(ContentItem.created_at.desc()).all()
    return [
        {
            "id": i.id,
            "kind": i.kind,
            "title": i.title,
            "duration_seconds": i.duration_seconds,
            "file_size": i.file_size,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in items
    ]


@app.delete("/admin/batches/{batch_id}")
def admin_delete_batch(batch_id: str, init_data: str = Body(..., embed=True), db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(404, "Batch nahi mila")

    db.delete(batch)
    db.commit()
    return {"status": "success", "message": "Batch delete ho gaya."}


@app.delete("/admin/content/{content_id}")
def admin_delete_content(content_id: str, init_data: str = Body(..., embed=True), db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    item = db.query(ContentItem).filter(ContentItem.id == content_id).first()
    if not item:
        raise HTTPException(404, "Content item nahi mila")

    db.delete(item)
    db.commit()
    return {"status": "success", "message": "Content item delete ho gaya."}


# ---------------------------------------------------------------- Student Management (Admin & Owner)
@app.post("/students/register")
def register_student(
    init_data: str = Body(...),
    name: str = Body(...),
    username: str = Body(...),
    coaching_id: str = Body(...),
    batch_ids: List[str] = Body(...),
    db: Session = Depends(get_db),
):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Permission denied")

    coaching = db.query(Coaching).filter(Coaching.id == coaching_id).first()
    if not coaching:
        raise HTTPException(404, "Coaching nahi mili.")

    admin_id = coaching.admin_id

    clean_username = username.strip().lower()
    existing = db.query(Student).filter(func.lower(Student.username) == clean_username).first()
    if existing:
        raise HTTPException(409, f"Student username '{username}' pehle se exist karta hai.")

    batches = db.query(Batch).filter(Batch.id.in_(batch_ids), Batch.coaching_id == coaching_id).all()

    student = Student(
        admin_id=admin_id,
        name=name.strip(),
        username=clean_username,
        batches=batches,
    )
    db.add(student)
    db.commit()

    return {
        "status": "success",
        "message": f"Student '{student.name}' register ho gaya. Login Username: {student.username}",
        "student_id": student.id,
    }


@app.get("/admin/students")
def list_admin_students(init_data: str, db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    if identity["role"] == "owner":
        students = db.query(Student).all()
    else:
        students = db.query(Student).filter(Student.admin_id == identity["obj"].id).all()

    res = []
    for s in students:
        res.append({
            "id": s.id,
            "name": s.name,
            "username": s.username,
            "telegram_id": s.telegram_id,
            "claimed": bool(s.telegram_id),
            "is_active": bool(s.active_session_token),
            "batches": [{"id": b.id, "name": b.name} for b in s.batches],
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "last_active_at": s.last_active_at.isoformat() if s.last_active_at else None,
        })
    return res


@app.delete("/admin/students/{student_id}")
def delete_student(student_id: str, init_data: str = Body(..., embed=True), db: Session = Depends(get_db)):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(404, "Student nahi mila")

    db.delete(student)
    db.commit()
    return {"status": "success", "message": "Student aur access database se delete ho gaya."}


@app.post("/admin/students/{student_id}/reset-session")
def reset_student_session(student_id: str, init_data: str = Body(..., embed=True), db: Session = Depends(get_db)):
    """Allows admin/owner to unlock a student if they switched phones or had login issues."""
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(404, "Student nahi mila")

    student.active_session_token = None
    db.commit()
    return {"status": "success", "message": f"{student.name} ka session reset ho gaya. Wo naye device se login kar sakte hain."}


@app.post("/admin/students/{student_id}/assign-batches")
def update_student_batches(
    student_id: str,
    batch_ids: List[str] = Body(...),
    init_data: str = Body(...),
    db: Session = Depends(get_db),
):
    identity = resolve_identity(init_data, db)
    if identity["role"] not in ("admin", "owner"):
        raise HTTPException(403, "Sirf Admin/Owner")

    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(404, "Student nahi mila")

    batches = db.query(Batch).filter(Batch.id.in_(batch_ids)).all()
    student.batches = batches
    db.commit()
    return {"status": "success", "message": "Batches access successfully update ho gaya."}



# ---------------------------------------------------------------- Student Authentication & Session
@app.post("/student/login")
def student_login(
    init_data: str = Body(...),
    username: str = Body(...),
    db: Session = Depends(get_db),
):
    """
    Student Login flow:
    - Verifies Telegram initData
    - Binds student to their Telegram ID on first login
    - Enforces 1 device active at a time by invalidating previous session
    - Prevents account sharing across different Telegram accounts
    """
    user = verify_init_data(init_data)
    tg_id = str(user["id"])
    clean_username = username.strip().lower()

    student = db.query(Student).filter(func.lower(Student.username) == clean_username).first()
    if not student:
        raise HTTPException(404, "Is username ka koi student record nahi mila. Admin se contact karein.")

    # 1-to-1 permanent binding to Student Telegram ID
    if student.telegram_id is None:
        student.telegram_id = tg_id
    elif student.telegram_id != tg_id:
        # Another Telegram account trying to use this student ID
        if student.admin and student.admin.telegram_id:
            send_telegram_message(
                student.admin.telegram_id,
                f"🚨 <b>Unauthorized Access Alert!</b>\n\n"
                f"Student: <b>{student.name}</b> (<code>{student.username}</code>)\n"
                f"Kisi aur Telegram account (ID: <code>{tg_id}</code>) ne login karne ki koshish ki!",
            )
        raise HTTPException(403, "Ye student account kisi dusre Telegram user se linked hai!")

    # Single-device policy: Generate fresh session token (invalidates older session seamlessly)
    session_token = uuid.uuid4().hex
    student.active_session_token = session_token
    student.last_active_at = datetime.datetime.utcnow()
    db.commit()

    return {
        "status": "success",
        "session_token": session_token,
        "student_name": student.name,
        "welcome": welcome_message("student", student.name),
    }


@app.post("/student/logout")
def student_logout(session_token: str = Body(..., embed=True), db: Session = Depends(get_db)):
    student = db.query(Student).filter(Student.active_session_token == session_token).first()
    if student:
        student.active_session_token = None
        db.commit()
    return {"status": "success", "message": "Logged out successfully."}


def get_current_student(session_token: str, db: Session) -> Student:
    if not session_token:
        raise HTTPException(401, "Session token missing")
    student = db.query(Student).filter(Student.active_session_token == session_token).first()
    if not student:
        raise HTTPException(401, "Aapka session expire ho chuka hai ya doosre device par login kiya gaya hai.")
    return student


# ---------------------------------------------------------------- Student Content Browsing
@app.get("/student/me")
def student_profile(session_token: str, db: Session = Depends(get_db)):
    student = get_current_student(session_token, db)
    return {
        "id": student.id,
        "name": student.name,
        "username": student.username,
        "admin_name": student.admin.name if student.admin else "",
        "batches": [{"id": b.id, "name": b.name} for b in student.batches],
    }


@app.get("/student/coachings")
def student_coaching_view(session_token: str, db: Session = Depends(get_db)):
    student = get_current_student(session_token, db)
    admin = student.admin
    unlocked_batch_ids = {b.id for b in student.batches}

    result = []
    if admin:
        for coaching in admin.coachings:
            batches = []
            for b in coaching.batches:
                batches.append({
                    "id": b.id,
                    "name": b.name,
                    "unlocked": b.id in unlocked_batch_ids,
                    "content_count": len(b.content_items),
                })
            # Show coaching if student has access to any batch or if coaching exists
            if batches:
                result.append({
                    "id": coaching.id,
                    "name": coaching.name,
                    "category": coaching.category,
                    "batches": batches,
                })
    return result


@app.get("/student/batches/{batch_id}/content")
def student_batch_content(batch_id: str, session_token: str, db: Session = Depends(get_db)):
    student = get_current_student(session_token, db)
    if batch_id not in {b.id for b in student.batches}:
        raise HTTPException(403, "Is batch ka access unlocked nahi hai 🔒")

    items = (
        db.query(ContentItem)
        .filter(ContentItem.batch_id == batch_id)
        .order_by(ContentItem.created_at.asc())
        .all()
    )
    return [
        {
            "id": i.id,
            "kind": i.kind,
            "title": i.title,
            "duration_seconds": i.duration_seconds,
            "file_size": i.file_size,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in items
    ]


# ---------------------------------------------------------------- HIGH-PERFORMANCE VIDEO & PDF STREAMING
# RFC 7233 HTTP 206 Partial Content Range Streaming
RANGE_HEADER_REGEX = re.compile(r"^bytes=(\d+)-(\d*)$")


@app.get("/stream/{content_id}")
async def stream_content(
    content_id: str,
    session_token: str,
    request: Request,
):
    """
    Ultra-scalable Telegram MTProto video/pdf streaming endpoint.
    - Zero persistent DB pool lock (DB session released immediately after auth check)
    - Full HTTP 206 Partial Content / Range header support for seeking and fast-forward
    - In-memory message caching prevents Telegram FloodWait/Rate limits under 1000 users.
    """
    # 1. Quick Auth & Metadata extraction with isolated DB session
    db = SessionLocal()
    try:
        student = db.query(Student).filter(Student.active_session_token == session_token).first()
        if not student:
            raise HTTPException(401, "Invalid session token")

        item = db.query(ContentItem).filter(ContentItem.id == content_id).first()
        if not item:
            raise HTTPException(404, "Content item not found")

        # Check batch authorization
        student_batch_ids = {b.id for b in student.batches}
        if item.batch_id not in student_batch_ids:
            raise HTTPException(403, "Locked content")

        # Copy needed properties
        tg_chat_id = int(item.tg_chat_id)
        tg_message_id = int(item.tg_message_id)
        item_kind = item.kind
        item_mime = item.mime_type or ("application/pdf" if item_kind == "pdf" else "video/mp4")
        item_file_size = item.file_size
        item_title = item.title
    finally:
        # CRITICAL: DB session is closed IMMEDIATELY so 1000 streaming users don't exhaust DB pool!
        db.close()

    # 2. Fetch Telegram message from cache/MTProto
    message = await get_cached_message(tg_chat_id, tg_message_id)
    if not message or not message.media:
        raise HTTPException(502, "Content media unavailable from Telegram servers.")

    # Determine exact file size
    total_size = item_file_size
    if not total_size:
        if getattr(message, "video", None) and getattr(message.video, "size", None):
            total_size = message.video.size
        elif getattr(message, "document", None) and getattr(message.document, "size", None):
            total_size = message.document.size

    # 3. Parse HTTP Range Request (RFC 7233)
    range_header = request.headers.get("range")
    status_code = status.HTTP_200_OK
    start_byte = 0
    end_byte = (total_size - 1) if (total_size and total_size > 0) else None
    content_length = total_size

    if range_header and total_size and total_size > 0:
        match = RANGE_HEADER_REGEX.match(range_header.strip())
        if match:
            start_str, end_str = match.groups()
            start_byte = int(start_str)
            if end_str:
                end_byte = min(int(end_str), total_size - 1)
            else:
                end_byte = total_size - 1

            if start_byte > end_byte or start_byte >= total_size:
                return Response(
                    status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
                    headers={"Content-Range": f"bytes */{total_size}"},
                )

            content_length = end_byte - start_byte + 1
            status_code = status.HTTP_206_PARTIAL_CONTENT

    # 4. Stream generator
    async def chunk_stream():
        async for chunk in iter_media_range(
            message=message,
            offset_bytes=start_byte,
            limit_bytes=content_length,
            chunk_size=256 * 1024,
        ):
            yield chunk

    # 5. Build response headers
    response_headers = {
        "Accept-Ranges": "bytes",
        "Content-Type": item_mime,
    }

    if content_length is not None:
        response_headers["Content-Length"] = str(content_length)

    if status_code == status.HTTP_206_PARTIAL_CONTENT and total_size:
        response_headers["Content-Range"] = f"bytes {start_byte}-{end_byte}/{total_size}"

    # Set disposition
    filename_clean = re.sub(r'[\\/*?:"<>|]', "", item_title)
    response_headers["Content-Disposition"] = f'inline; filename="{filename_clean}"'

    return StreamingResponse(
        chunk_stream(),
        status_code=status_code,
        headers=response_headers,
        media_type=item_mime,
    )


# ---------------------------------------------------------------- Frontend Static Files
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.exists(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/")
    def serve_frontend_index():
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))
