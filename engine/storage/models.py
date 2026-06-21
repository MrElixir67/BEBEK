from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Operator(Base):
    __tablename__ = "operators"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fingerprint: Mapped[str] = mapped_column(String(256), unique=True, index=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    domain_count: Mapped[int] = mapped_column(Integer, default=0)
    hosting_pattern: Mapped[str] = mapped_column(Text, default="")
    nameservers: Mapped[str] = mapped_column(Text, default="")
    shared_banks: Mapped[str | None] = mapped_column(Text, nullable=True, default="")
    shared_phones: Mapped[str | None] = mapped_column(Text, nullable=True, default="")
    total_bank_accounts: Mapped[int] = mapped_column(Integer, default=0)
    total_phones: Mapped[int] = mapped_column(Integer, default=0)

    domains: Mapped[list["Domain"]] = relationship("Domain", back_populates="operator")


class Domain(Base):
    __tablename__ = "domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(String(2048), unique=True, index=True)
    token: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("operators.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    submission_email: Mapped[str] = mapped_column(String(255), default="")
    submission_ip: Mapped[str] = mapped_column(String(45), default="")
    first_seen: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_active: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    stages_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_report: Mapped[str | None] = mapped_column(Text, nullable=True)
    forensics: Mapped[str | None] = mapped_column(Text, nullable=True)

    operator: Mapped[Operator | None] = relationship("Operator", back_populates="domains")
    evidences: Mapped[list["Evidence"]] = relationship("Evidence", back_populates="domain")
    reports: Mapped[list["Report"]] = relationship("Report", back_populates="domain")
    forensic_evidences: Mapped[list["ForensicEvidence"]] = relationship(
        "ForensicEvidence", back_populates="domain"
    )


class Evidence(Base):
    __tablename__ = "evidences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"))
    type: Mapped[str] = mapped_column(String(50))
    path: Mapped[str] = mapped_column(String(1024))
    sha256: Mapped[str] = mapped_column(String(64))
    captured_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    domain: Mapped[Domain] = relationship("Domain", back_populates="evidences")


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"))
    channel: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    reported_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    domain: Mapped[Domain] = relationship("Domain", back_populates="reports")


class ForensicEvidence(Base):
    """Extracted PII evidence — bank accounts, phones, Telegram, emails.

    Stored separately from raw Evidence to enable operator clustering
    and intelligence queries. PII values are encrypted at rest.
    """

    __tablename__ = "forensic_evidences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"))
    evidence_type: Mapped[str] = mapped_column(String(30), index=True)
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    value: Mapped[str] = mapped_column(String(512), index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.8)
    source: Mapped[str] = mapped_column(String(50), default="extractor")
    captured_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    extra: Mapped[str | None] = mapped_column(Text, nullable=True)

    domain: Mapped[Domain] = relationship("Domain", back_populates="forensic_evidences")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "domain_id": self.domain_id,
            "evidence_type": self.evidence_type,
            "label": self.label,
            "value": self.value,
            "confidence": self.confidence,
            "source": self.source,
            "captured_at": self.captured_at.isoformat() if self.captured_at else None,
            "extra": self.extra,
        }
