"""Agent 学习进度追踪 - FastAPI 后端。

- 学习路线内容来自 phases.py（静态）
- 用户进度（勾选 / 备注）存数据库：云端用 FastAPI Cloud 提供的 Postgres，
  本地开发没有 DATABASE_URL 时自动回退到 SQLite。
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from phases import GENERAL_RESOURCES, PHASES

BASE_DIR = Path(__file__).resolve().parent


def _database_url() -> str:
    """云端读 DATABASE_URL（集成注入），本地回退到 SQLite。"""
    url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
    if not url:
        return f"sqlite:///{BASE_DIR / 'local.db'}"
    # 统一成 SQLAlchemy 的 psycopg3 驱动形式
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


engine = create_engine(_database_url(), pool_pre_ping=True, future=True)


class Base(DeclarativeBase):
    pass


class Progress(Base):
    __tablename__ = "progress"

    item_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Agent 学习进度追踪", lifespan=lifespan)


class ProgressIn(BaseModel):
    done: bool = False
    note: str = Field(default="", max_length=2000)


@app.get("/api/state")
def get_state():
    with Session(engine) as session:
        rows = session.execute(select(Progress)).scalars().all()
    progress = {
        r.item_id: {
            "done": r.done,
            "note": r.note,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    }
    return {
        "phases": PHASES,
        "general_resources": GENERAL_RESOURCES,
        "progress": progress,
    }


@app.put("/api/progress/{item_id}")
def save_progress(item_id: str, payload: ProgressIn):
    with Session(engine) as session:
        row = session.get(Progress, item_id)
        if row is None:
            row = Progress(item_id=item_id)
            session.add(row)
        row.done = payload.done
        row.note = payload.note
        row.updated_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(row)
        return {
            "item_id": row.item_id,
            "done": row.done,
            "note": row.note,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")
