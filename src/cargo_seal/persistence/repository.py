from datetime import datetime, timezone
from decimal import Decimal, localcontext

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from cargo_seal.domain import Declaration
from cargo_seal.persistence.models import BillRecord, InsuranceRequest, SourceWorkbook


def utc_stamp(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def find_hash(session: Session, digest: str) -> InsuranceRequest | None:
    return session.scalar(
        select(InsuranceRequest).where(InsuranceRequest.sha256 == digest)
    )


def insert_request(
    session: Session,
    declaration: Declaration,
    digest: str,
    filename: str,
    data: bytes,
    now: datetime,
) -> InsuranceRequest:
    request = InsuranceRequest(
        sha256=digest,
        filename=filename,
        received_at=utc_stamp(now),
        form_version=declaration.form_version,
        deal_number=declaration.summary.get("deal_number"),
        vessel_imo=declaration.summary["imo"],
        operator=declaration.operator,
        summary=declaration.summary,
        warnings=list(declaration.warnings),
        source=SourceWorkbook(content=data),
        bills=[
            BillRecord(
                source_row=b.source_row,
                number=b.number,
                date=b.date,
                product=b.product,
                weight_mt=format(b.weight_mt, "f"),
                value_usd_100=format(b.value_usd_100, "f"),
                volume_bbl=(
                    format(b.volume_bbl, "f")
                    if b.volume_bbl is not None
                    else None
                ),
            )
            for b in declaration.bills
        ],
    )
    session.add(request)
    session.flush()
    return request


def get_request(session: Session, request_id: int) -> InsuranceRequest | None:
    return session.scalar(
        select(InsuranceRequest)
        .options(selectinload(InsuranceRequest.bills))
        .where(InsuranceRequest.id == request_id)
    )


def list_requests(
    session: Session,
    *,
    after_id: int = 0,
    limit: int = 100,
    deal_number: str | None = None,
    imo: str | None = None,
):
    query = select(InsuranceRequest).where(InsuranceRequest.id > after_id)
    if deal_number is not None:
        query = query.where(InsuranceRequest.deal_number == deal_number)
    if imo is not None:
        query = query.where(InsuranceRequest.vessel_imo == imo)
    return list(
        session.scalars(query.order_by(InsuranceRequest.id).limit(limit))
    )


def requests_between(session: Session, start: datetime, end: datetime):
    return session.scalars(
        select(InsuranceRequest)
        .options(selectinload(InsuranceRequest.bills))
        .where(
            InsuranceRequest.received_at >= utc_stamp(start),
            InsuranceRequest.received_at < utc_stamp(end),
        )
        .order_by(InsuranceRequest.id)
    ).all()


def describe(request: InsuranceRequest, *, detail: bool = False) -> dict:
    result = {
        "id": request.id,
        "sha256": request.sha256,
        "filename": request.filename,
        "received_at": request.received_at,
        "form_version": request.form_version,
        "deal_number": request.deal_number,
        "vessel_imo": request.vessel_imo,
        "operator": request.operator,
        "summary": request.summary,
        "warnings": request.warnings,
    }
    if detail:
        result["bills"] = [
            {
                "source_row": b.source_row,
                "number": b.number,
                "date": b.date.isoformat(),
                "product": b.product,
                "weight_mt": b.weight_mt,
                "value_usd_100": b.value_usd_100,
                "volume_bbl": b.volume_bbl,
            }
            for b in request.bills
        ]
        with localcontext() as ctx:
            ctx.prec = 50
            result["total_weight_mt"] = format(
                sum((Decimal(b.weight_mt) for b in request.bills), Decimal(0)),
                "f",
            )
            result["total_value_usd_100"] = format(
                sum(
                    (Decimal(b.value_usd_100) for b in request.bills),
                    Decimal(0),
                ),
                "f",
            )
    return result
