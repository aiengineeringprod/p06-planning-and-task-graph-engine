"""Durable run records in PostgreSQL.

One row per accepted run. The unique (tenant, idempotency key) constraint makes replay safe:
the same key with the same payload returns the stored record, and a different payload is a
409. A row still `running` past the stale window means the process stopped mid-run; it is
reconciled to unknown_outcome so it is never reported as success.

The goal text is not stored, only its SHA-256 and length. Task titles and outputs are kept
for the audit trail; retention rules are deferred (see docs/architecture.md).
"""
from __future__ import annotations  # defers annotations: a class in this module defines a method named list

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, String, UniqueConstraint, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .contracts import DomainError, ErrorInfo, RunRecord


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "planning_runs"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key", name="uq_run_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    record: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Store:
    def __init__(self, database_url: str, stale_after_seconds: float):
        self.engine: AsyncEngine = create_async_engine(database_url, pool_pre_ping=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.stale_after = timedelta(seconds=stale_after_seconds)

    async def initialize(self) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        await self._reconcile_stale()

    async def close(self) -> None:
        await self.engine.dispose()

    async def ready(self) -> None:
        async with self.sessions() as session:
            await session.execute(text("SELECT 1"))

    async def begin(self, record: RunRecord, fingerprint: str) -> tuple[RunRecord, bool]:
        row = RunRow(
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            fingerprint=fingerprint,
            status=record.status,
            created_at=record.created_at,
            record=record.model_dump(mode="json"),
        )
        async with self.sessions() as session:
            try:
                session.add(row)
                await session.commit()
                return record, True
            except IntegrityError:
                await session.rollback()
        async with self.sessions() as session:
            existing = await session.scalar(
                select(RunRow).where(
                    RunRow.tenant_id == record.tenant_id, RunRow.idempotency_key == record.idempotency_key
                )
            )
            if existing is None:
                raise DomainError(409, "IDEMPOTENCY_CONFLICT", "Idempotency key is in use; retry")
            if existing.fingerprint != fingerprint:
                raise DomainError(409, "IDEMPOTENCY_CONFLICT", "Idempotency key was used with a different payload")
            return RunRecord.model_validate(existing.record), False

    async def save(self, record: RunRecord) -> None:
        async with self.sessions() as session:
            row = await session.scalar(
                select(RunRow).where(RunRow.id == record.id, RunRow.tenant_id == record.tenant_id)
            )
            if row is None:
                raise DomainError(404, "RUN_NOT_FOUND", "Run not found")
            row.status = record.status
            row.record = record.model_dump(mode="json")
            await session.commit()

    async def get(self, run_id: str, tenant_id: str) -> RunRecord:
        async with self.sessions() as session:
            row = await session.scalar(select(RunRow).where(RunRow.id == run_id, RunRow.tenant_id == tenant_id))
        if row is None:
            raise DomainError(404, "RUN_NOT_FOUND", "Run not found in this tenant")
        return RunRecord.model_validate(row.record)

    async def list(self, tenant_id: str, limit: int = 50) -> list[RunRecord]:
        async with self.sessions() as session:
            rows = await session.scalars(
                select(RunRow).where(RunRow.tenant_id == tenant_id).order_by(RunRow.created_at.desc()).limit(limit)
            )
            return [RunRecord.model_validate(row.record) for row in rows]

    async def _reconcile_stale(self) -> None:
        cutoff = datetime.now(UTC) - self.stale_after
        async with self.sessions() as session:
            rows = await session.scalars(select(RunRow).where(RunRow.status == "running", RunRow.created_at < cutoff))
            for row in rows:
                record = RunRecord.model_validate(row.record)
                record.status = "unknown_outcome"
                record.error = ErrorInfo(
                    category="unknown_remote_outcome",
                    code="UNKNOWN_REMOTE_OUTCOME",
                    message="The process stopped before this run reached a terminal state.",
                )
                record.completed_at = datetime.now(UTC)
                row.status = record.status
                row.record = record.model_dump(mode="json")
            await session.commit()
