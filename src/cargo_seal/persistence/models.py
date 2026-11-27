"""Relational intake ledger. Observations remain scoped to the source submission."""

from datetime import date

from sqlalchemy import JSON, Date, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class InsuranceRequest(Base):
    __tablename__ = "insurance_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    # UTC ISO timestamp with fixed microseconds; portable and lexically sortable.
    received_at: Mapped[str] = mapped_column(String(32), index=True)
    form_version: Mapped[str] = mapped_column(String(16))
    deal_number: Mapped[str | None] = mapped_column(String(128), index=True)
    vessel_imo: Mapped[str] = mapped_column(String(7), index=True)
    operator: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict] = mapped_column(JSON)
    warnings: Mapped[list] = mapped_column(JSON)
    source: Mapped["SourceWorkbook"] = relationship(
        back_populates="request", cascade="all, delete-orphan", uselist=False
    )
    bills: Mapped[list["BillRecord"]] = relationship(
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="BillRecord.source_row",
    )


class SourceWorkbook(Base):
    __tablename__ = "source_workbooks"

    request_id: Mapped[int] = mapped_column(
        ForeignKey("insurance_requests.id", ondelete="CASCADE"),
        primary_key=True,
    )
    content: Mapped[bytes] = mapped_column(LargeBinary)
    request: Mapped[InsuranceRequest] = relationship(back_populates="source")


class BillRecord(Base):
    __tablename__ = "bills_of_lading"

    __table_args__ = (
        UniqueConstraint(
            "request_id", "source_row", name="uq_bill_source_row"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("insurance_requests.id", ondelete="CASCADE"), index=True
    )
    source_row: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(Text)
    date: Mapped[date] = mapped_column(Date)
    product: Mapped[str] = mapped_column(Text)
    # Exact decimal text avoids SQLite's lossy REAL coercion. Parse with Decimal.
    weight_mt: Mapped[str] = mapped_column(String(64))
    value_usd_100: Mapped[str] = mapped_column(String(64))
    volume_bbl: Mapped[str | None] = mapped_column(String(64))
    request: Mapped[InsuranceRequest] = relationship(back_populates="bills")


class Vessel(Base):
    """Identity by IMO; names and build dates in declarations remain observations."""

    __tablename__ = "vessels"

    imo: Mapped[str] = mapped_column(String(7), primary_key=True)
    name: Mapped[str | None] = mapped_column(Text)
    date_built: Mapped[date | None] = mapped_column(Date)
    vessel_type: Mapped[str | None] = mapped_column(Text)
    gross_tonnage: Mapped[str | None] = mapped_column(String(64))
    deadweight: Mapped[str | None] = mapped_column(String(64))


class VesselDocument(Base):
    __tablename__ = "vessel_documents"

    __table_args__ = (
        UniqueConstraint(
            "vessel_imo", "category", "sha256", name="uq_vessel_document"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    vessel_imo: Mapped[str] = mapped_column(
        ForeignKey("vessels.imo"), index=True
    )
    category: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str | None] = mapped_column(Text)
    number: Mapped[str | None] = mapped_column(Text)
    issued_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    received_at: Mapped[str] = mapped_column(String(32))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)


class ShipmentChain(Base):
    __tablename__ = "shipment_chains"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))


class Shipment(Base):
    __tablename__ = "shipments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    chain_id: Mapped[str] = mapped_column(
        ForeignKey("shipment_chains.id"), index=True
    )
    request_id: Mapped[int] = mapped_column(
        ForeignKey("insurance_requests.id"), unique=True
    )
    created_at: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))


class DocumentDraft(Base):
    __tablename__ = "document_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("insurance_requests.id"), index=True
    )
    created_at: Mapped[str] = mapped_column(String(32))
    template_sha256: Mapped[str] = mapped_column(String(64))
    output_sha256: Mapped[str] = mapped_column(String(64))
    context: Mapped[dict] = mapped_column(JSON)
    template: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
