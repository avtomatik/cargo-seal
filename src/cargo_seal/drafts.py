"""Render request-derived drafts without creating coverage or a policy."""

from hashlib import sha256
from uuid import uuid4

from mergefolio import MergeError, fields, render

from cargo_seal.persistence.models import DocumentDraft
from cargo_seal.persistence.repository import describe, get_request
from cargo_seal.workflow import NotFound, stamp

DRAFT_STATUS = "DRAFT — NOT EVIDENCE OF INSURANCE COVERAGE"


def context_for(request):
    detail = describe(request, detail=True)
    summary = request.summary
    values = {k: v for k, v in summary.items() if v is not None}
    values.update(
        {
            "draft_status": DRAFT_STATUS,
            "request_id": str(request.id),
            "total_weight_mt": detail["total_weight_mt"],
            "total_value_usd_100": detail["total_value_usd_100"],
            "year_built": summary["date_built"][:4],
            "ccy": summary["ccy"],
        }
    )
    for key in ("loadport", "disport"):
        if summary.get(key + "_locality") and summary.get(key + "_country"):
            values[key] = ", ".join(
                (summary[key + "_locality"], summary[key + "_country"])
            )
    bills = [
        {
            "bl_number": b["number"],
            "bl_date": b["date"],
            "bl_product": b["product"],
            "bl_weight_mt": b["weight_mt"],
            "bl_value_usd_100": b["value_usd_100"],
            "bl_volume_bbl": b["volume_bbl"] or "",
        }
        for b in detail["bills"]
    ]
    values["bl_number"] = "; ".join(b["bl_number"] for b in bills)
    values["bl_date"] = "; ".join(dict.fromkeys(b["bl_date"] for b in bills))
    return values, bills


def generate_draft(
    sessions, request_id, template, overrides=None, *, repeat_bills=False
):
    if overrides is not None and not isinstance(overrides, dict):
        raise ValueError("Overrides must be an object of string values")
    with sessions.begin() as s:
        request = get_request(s, request_id)
        if request is None:
            raise NotFound("Request not found")
        values, bills = context_for(request)
        overrides = overrides or {}
        if not isinstance(overrides, dict) or any(
            not isinstance(k, str) or not isinstance(v, str)
            for k, v in overrides.items()
        ):
            raise ValueError("Overrides must be an object of string values")
        if set(overrides) & (
            set(values)
            | {
                "draft_status",
                "request_id",
                "bl_number",
                "bl_date",
                "bl_product",
                "bl_weight_mt",
                "bl_value_usd_100",
                "bl_volume_bbl",
            }
        ):
            raise ValueError(
                "Cannot override known source observations or reserved fields"
            )
        values.update(overrides)
        if "draft_status" not in fields(template):
            raise MergeError("Template must contain a draft_status MERGEFIELD")
        output = render(
            template,
            values,
            rows={"bl_number": bills} if repeat_bills else None,
        )
        row = DocumentDraft(
            id=str(uuid4()),
            request_id=request.id,
            created_at=stamp(),
            template_sha256=sha256(template).hexdigest(),
            output_sha256=sha256(output).hexdigest(),
            context={
                "values": values,
                "rows": bills if repeat_bills else [],
                "explicit_overrides": overrides,
            },
            template=template,
            content=output,
        )
        s.add(row)
        s.flush()
        return row.id, output
