"""
Data Models for Coaching Mini App.
"""
import datetime
import uuid
from sqlalchemy import (
    Column, Integer, BigInteger, String, ForeignKey, DateTime, Boolean, Table, UniqueConstraint, Index
)
from sqlalchemy.orm import relationship
from database import Base


def new_id():
    return uuid.uuid4().hex[:12]


# Many-to-Many association table: which batches a student has access to
student_batch_access = Table(
    "student_batch_access",
    Base.metadata,
    Column("student_id", String(32), ForeignKey("students.id", ondelete="CASCADE"), primary_key=True),
    Column("batch_id", String(32), ForeignKey("batches.id", ondelete="CASCADE"), primary_key=True),
)


class Admin(Base):
    __tablename__ = "admins"
    id = Column(String(32), primary_key=True, default=new_id)
    name = Column(String(100), nullable=False)
    username = Column(String(50), unique=True, nullable=False, index=True)
    telegram_id = Column(String(50), unique=True, nullable=True, index=True)  # Bound upon first login/claim
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_active_at = Column(DateTime, nullable=True)

    coachings = relationship("Coaching", back_populates="admin", cascade="all, delete-orphan")
    students = relationship("Student", back_populates="admin", cascade="all, delete-orphan")


class Coaching(Base):
    __tablename__ = "coachings"
    id = Column(String(32), primary_key=True, default=new_id)
    admin_id = Column(String(32), ForeignKey("admins.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    category = Column(String(100), nullable=True)  # e.g., NEET / JEE / UPSC / Coding
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    admin = relationship("Admin", back_populates="coachings")
    batches = relationship("Batch", back_populates="coaching", cascade="all, delete-orphan")


class Batch(Base):
    __tablename__ = "batches"
    id = Column(String(32), primary_key=True, default=new_id)
    coaching_id = Column(String(32), ForeignKey("coachings.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    channel_ref = Column(String(100), nullable=False, index=True)  # @channel_username or chat_id (-100...)
    backfilled = Column(Boolean, default=False)
    last_sync_error = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    coaching = relationship("Coaching", back_populates="batches")
    content_items = relationship("ContentItem", back_populates="batch", cascade="all, delete-orphan")
    students = relationship("Student", secondary=student_batch_access, back_populates="batches")



class ContentItem(Base):
    __tablename__ = "content_items"
    __table_args__ = (
        UniqueConstraint("batch_id", "tg_message_id", name="uq_batch_tg_msg"),
        Index("idx_batch_content", "batch_id", "created_at"),
    )

    id = Column(String(32), primary_key=True, default=new_id)
    batch_id = Column(String(32), ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)  # "video" | "pdf"
    title = Column(String(255), nullable=False)
    duration_seconds = Column(Integer, nullable=True)
    file_size = Column(BigInteger, nullable=True)  # In bytes, critical for HTTP 206 Partial Content
    mime_type = Column(String(50), nullable=True)
    tg_chat_id = Column(String(50), nullable=False)
    tg_message_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    batch = relationship("Batch", back_populates="content_items")


class Student(Base):
    __tablename__ = "students"
    id = Column(String(32), primary_key=True, default=new_id)
    admin_id = Column(String(32), ForeignKey("admins.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    username = Column(String(50), unique=True, nullable=False, index=True)
    telegram_id = Column(String(50), unique=True, nullable=True, index=True)  # Bound upon first login
    active_session_token = Column(String(64), nullable=True, index=True)  # Single active session token
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_active_at = Column(DateTime, nullable=True)

    admin = relationship("Admin", back_populates="students")
    batches = relationship("Batch", secondary=student_batch_access, back_populates="students")
