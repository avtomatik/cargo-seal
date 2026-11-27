"""Application services for explicit shipment grouping and vessel evidence."""

from datetime import date, datetime, timezone
from enum import StrEnum
from hashlib import sha256
from pathlib import PurePosixPath
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from cargo_seal.ingestion.excel import validate_imo
from cargo_seal.persistence.models import (
    InsuranceRequest,
    Shipment,
    ShipmentChain,
    Vessel,
    VesselDocument,
)
from cargo_seal.persistence.repository import utc_stamp


class NotFound(ValueError):
    pass


class Conflict(ValueError):
    pass


class Category(StrEnum):
    PI = "pi_policy"
    HM = "hm_policy"
    CLASS = "class_certificate"
    CLASS_REPORT = "class_report"
    Q88 = "q88"


REQUIRED = (Category.PI, Category.CLASS)


def stamp():
    return utc_stamp(datetime.now(timezone.utc))


def observe_vessel(session, summary):
    """First observation only. Later submissions never silently overwrite registry data."""
    imo = summary["imo"]
    if session.get(Vessel, imo) is None:
        try:
            with session.begin_nested():
                session.add(
                    Vessel(
                        imo=imo,
                        name=summary.get("vessel"),
                        date_built=(
                            date.fromisoformat(summary["date_built"])
                            if summary.get("date_built")
                            else None
                        ),
                    )
                )
                session.flush()
        except IntegrityError:
            if session.get(Vessel, imo) is None:
                raise


def shipment_view(row):
    return {
        "id": row.id,
        "chain_id": row.chain_id,
        "request_id": row.request_id,
        "status": row.status,
        "created_at": row.created_at,
    }


def create_shipment(sessions, request_id: int, chain_id: str | None = None):
    """Promote an existing workbook submission; never create another ingestion route."""
    requested_chain = chain_id
    try:
        with sessions.begin() as s:
            if s.get(InsuranceRequest, request_id) is None:
                raise NotFound("Request not found")
            existing = s.scalar(
                select(Shipment).where(Shipment.request_id == request_id)
            )
            if existing:
                if chain_id and chain_id != existing.chain_id:
                    raise Conflict("Request already assigned to another chain")
                return shipment_view(existing)
            if chain_id:
                chain = s.get(ShipmentChain, chain_id)
                if chain is None:
                    raise NotFound("Chain not found")
                if chain.status != "OPEN":
                    raise Conflict("Chain is not open")
            else:
                chain_id = str(uuid4())
                s.add(
                    ShipmentChain(
                        id=chain_id, created_at=stamp(), status="OPEN"
                    )
                )
                s.flush()
            row = Shipment(
                id=str(uuid4()),
                request_id=request_id,
                chain_id=chain_id,
                created_at=stamp(),
                status="DRAFT",
            )
            s.add(row)
            s.flush()
            return shipment_view(row)
    except IntegrityError as exc:
        with sessions() as s:
            row = s.scalar(
                select(Shipment).where(Shipment.request_id == request_id)
            )
            if row and (
                requested_chain is None or row.chain_id == requested_chain
            ):
                return shipment_view(row)
        raise Conflict(
            "Concurrent shipment assignment; review existing assignment"
        ) from exc


def document_view(row, as_of: date):
    if row.issued_on and row.issued_on > as_of:
        status = "not_yet_valid"
    elif row.expires_on is None:
        status = "expiry_unknown"
    elif row.expires_on < as_of:
        status = "expired"
    else:
        status = "within_dates"  # not authenticity, eligibility or approval
    return {
        "id": row.id,
        "vessel_imo": row.vessel_imo,
        "category": row.category,
        "provider": row.provider,
        "number": row.number,
        "issued_on": row.issued_on,
        "expires_on": row.expires_on,
        "received_at": row.received_at,
        "filename": row.filename,
        "sha256": row.sha256,
        "date_status": status,
    }


def register_document(
    sessions,
    imo,
    category,
    data,
    filename,
    *,
    provider=None,
    number=None,
    issued_on=None,
    expires_on=None,
    max_bytes=10 * 1024**2,
):
    imo = validate_imo(imo)
    category = Category(category)
    filename = PurePosixPath(filename.replace("\\", "/")).name
    if (
        not filename.lower().endswith(".pdf")
        or len(filename) > 255
        or any(ord(c) < 32 for c in filename)
        or not data.startswith(b"%PDF-")
    ):
        raise ValueError("Expected PDF evidence (signature check only)")
    if len(data) > max_bytes:
        raise ValueError("Document exceeds upload limit")
    if any(
        v is not None and (not isinstance(v, str) or len(v) > 4096)
        for v in (provider, number)
    ):
        raise ValueError(
            "Provider and document number must be strings of at most 4096 characters"
        )
    if issued_on and expires_on and expires_on < issued_on:
        raise ValueError("Expiry precedes issue date")
    digest = sha256(data).hexdigest()

    def existing(s):
        return s.scalar(
            select(VesselDocument).where(
                VesselDocument.vessel_imo == imo,
                VesselDocument.category == category.value,
                VesselDocument.sha256 == digest,
            )
        )

    def checked(row):
        if (row.provider, row.number, row.issued_on, row.expires_on) != (
            provider,
            number,
            issued_on,
            expires_on,
        ):
            raise Conflict(
                "Same document bytes already registered with different metadata"
            )
        return document_view(row, datetime.now(timezone.utc).date())

    try:
        with sessions.begin() as s:
            if s.get(Vessel, imo) is None:
                raise NotFound(
                    "Vessel not found; ingest declaration first or register vessel"
                )
            if row := existing(s):
                return checked(row)
            row = VesselDocument(
                vessel_imo=imo,
                category=category.value,
                provider=provider,
                number=number,
                issued_on=issued_on,
                expires_on=expires_on,
                received_at=stamp(),
                filename=filename,
                sha256=digest,
                content=data,
            )
            s.add(row)
            s.flush()
            return document_view(row, datetime.now(timezone.utc).date())
    except IntegrityError:
        with sessions() as s:
            if row := existing(s):
                return checked(row)
        raise


def evidence(s, imo, as_of, agreed_class_providers=()):
    vessel = s.get(Vessel, imo)
    if vessel is None:
        raise NotFound("Vessel not found")
    rows = [
        document_view(r, as_of)
        for r in s.scalars(
            select(VesselDocument)
            .where(VesselDocument.vessel_imo == imo)
            .order_by(VesselDocument.id)
        )
    ]
    reviewed_names = {
        " ".join(n.split()).casefold() for n in agreed_class_providers
    }
    for row in rows:
        row["provider_on_configured_class_list"] = (
            " ".join(row["provider"].split()).casefold() in reviewed_names
            if reviewed_names
            and row["provider"]
            and row["category"] == Category.CLASS.value
            else None
        )
    return {
        "imo": imo,
        "name": vessel.name,
        "date_built": vessel.date_built,
        "vessel_type": vessel.vessel_type,
        "gross_tonnage": vessel.gross_tonnage,
        "deadweight": vessel.deadweight,
        "as_of": as_of,
        "documents": rows,
        "missing_required_categories": [
            c.value
            for c in REQUIRED
            if not any(r["category"] == c for r in rows)
        ],
        "required_categories_without_in_date_evidence": [
            c.value
            for c in REQUIRED
            if not any(
                r["category"] == c and r["date_status"] == "within_dates"
                for r in rows
            )
        ],
    }
