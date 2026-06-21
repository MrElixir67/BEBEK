"""CRUD repositories for all models.

All operations available in both async and sync variants.
Sync variants use run_sync() internally or direct sync session.
"""

from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from engine.storage.models import Domain, Evidence, ForensicEvidence, Operator, Report


class DomainRepo:
    """CRUD for domains table."""

    @staticmethod
    async def create(session: AsyncSession, url: str, **kwargs: Any) -> Domain:
        domain = Domain(url=url, **kwargs)
        session.add(domain)
        await session.commit()
        await session.refresh(domain)
        return domain

    @staticmethod
    async def get(session: AsyncSession, domain_id: int) -> Domain | None:
        return await session.get(Domain, domain_id)

    @staticmethod
    async def get_by_url(session: AsyncSession, url: str) -> Domain | None:
        stmt = select(Domain).where(Domain.url == url)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def search(session: AsyncSession, q: str, limit: int = 50) -> list[Domain]:
        stmt = select(Domain).where(Domain.url.ilike(f"%{q}%")).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_recent(session: AsyncSession, limit: int = 20) -> list[Domain]:
        stmt = select(Domain).order_by(Domain.first_seen.desc()).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_stats(session: AsyncSession) -> dict[str, int]:
        total = await session.scalar(select(func.count(Domain.id)))
        gambling = await session.scalar(
            select(func.count(Domain.id)).where(Domain.status == "gambling")
        )
        not_gambling = await session.scalar(
            select(func.count(Domain.id)).where(Domain.status == "not_gambling")
        )
        pending = await session.scalar(
            select(func.count(Domain.id)).where(Domain.status == "pending")
        )
        return {
            "total": total or 0,
            "gambling": gambling or 0,
            "not_gambling": not_gambling or 0,
            "pending": pending or 0,
        }

    @staticmethod
    async def get_active_shame(session: AsyncSession, limit: int = 100) -> list[Domain]:
        stmt = (
            select(Domain)
            .where(Domain.status == "gambling")
            .order_by(Domain.last_active.desc().nullslast())
            .limit(limit)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def update_status(
        session: AsyncSession, domain_id: int, status: str, confidence: float = 0.0
    ) -> Domain | None:
        stmt = (
            update(Domain)
            .where(Domain.id == domain_id)
            .values(status=status, confidence_score=confidence)
        )
        await session.execute(stmt)
        await session.commit()
        return await session.get(Domain, domain_id)

    @staticmethod
    async def upsert(session: AsyncSession, url: str, **kwargs: Any) -> Domain:
        existing = await DomainRepo.get_by_url(session, url)
        if existing:
            for k, v in kwargs.items():
                setattr(existing, k, v)
            await session.commit()
            await session.refresh(existing)
            return existing
        return await DomainRepo.create(session, url, **kwargs)


class OperatorRepo:
    @staticmethod
    async def create(session: AsyncSession, fingerprint: str, **kwargs: Any) -> Operator:
        op = Operator(fingerprint=fingerprint, **kwargs)
        session.add(op)
        await session.commit()
        await session.refresh(op)
        return op

    @staticmethod
    async def get(session: AsyncSession, operator_id: int) -> Operator | None:
        return await session.get(Operator, operator_id)

    @staticmethod
    async def get_by_fingerprint(session: AsyncSession, fingerprint: str) -> Operator | None:
        stmt = select(Operator).where(Operator.fingerprint == fingerprint)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def upsert(session: AsyncSession, fingerprint: str, **kwargs: Any) -> Operator:
        existing = await OperatorRepo.get_by_fingerprint(session, fingerprint)
        if existing:
            for k, v in kwargs.items():
                setattr(existing, k, v)
            await session.commit()
            await session.refresh(existing)
            return existing
        return await OperatorRepo.create(session, fingerprint, **kwargs)


class EvidenceRepo:
    @staticmethod
    async def create(session: AsyncSession, domain_id: int, type_: str, path: str, sha256: str) -> Evidence:
        ev = Evidence(domain_id=domain_id, type=type_, path=path, sha256=sha256)
        session.add(ev)
        await session.commit()
        await session.refresh(ev)
        return ev

    @staticmethod
    async def get_by_domain(session: AsyncSession, domain_id: int) -> list[Evidence]:
        stmt = select(Evidence).where(Evidence.domain_id == domain_id)
        result = await session.execute(stmt)
        return list(result.scalars().all())


class ForensicEvidenceRepo:
    @staticmethod
    async def create(
        session: AsyncSession,
        domain_id: int,
        evidence_type: str,
        value: str,
        label: str | None = None,
        confidence: float = 0.8,
        source: str = "extractor",
        extra: str | None = None,
    ) -> ForensicEvidence:
        fe = ForensicEvidence(
            domain_id=domain_id,
            evidence_type=evidence_type,
            value=value,
            label=label,
            confidence=confidence,
            source=source,
            extra=extra,
        )
        session.add(fe)
        await session.commit()
        await session.refresh(fe)
        return fe

    @staticmethod
    async def bulk_create(
        session: AsyncSession, items: list[ForensicEvidence]
    ) -> list[ForensicEvidence]:
        for item in items:
            session.add(item)
        await session.commit()
        for item in items:
            await session.refresh(item)
        return items

    @staticmethod
    async def get_by_domain(session: AsyncSession, domain_id: int) -> list[ForensicEvidence]:
        stmt = select(ForensicEvidence).where(ForensicEvidence.domain_id == domain_id)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def search_by_value(session: AsyncSession, value: str) -> list[ForensicEvidence]:
        stmt = select(ForensicEvidence).where(ForensicEvidence.value.ilike(f"%{value}%"))
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def get_by_domain_and_type(
        session: AsyncSession, domain_id: int, evidence_type: str
    ) -> list[ForensicEvidence]:
        stmt = (
            select(ForensicEvidence)
            .where(ForensicEvidence.domain_id == domain_id)
            .where(ForensicEvidence.evidence_type == evidence_type)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


class ReportRepo:
    @staticmethod
    async def create(session: AsyncSession, domain_id: int, channel: str, status: str = "pending") -> Report:
        r = Report(domain_id=domain_id, channel=channel, status=status)
        session.add(r)
        await session.commit()
        await session.refresh(r)
        return r

    @staticmethod
    async def get_by_domain(session: AsyncSession, domain_id: int) -> list[Report]:
        stmt = select(Report).where(Report.domain_id == domain_id)
        result = await session.execute(stmt)
        return list(result.scalars().all())
