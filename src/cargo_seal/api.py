import json
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from cargo_seal.drafts import generate_draft
from cargo_seal.ingestion.excel import InvalidWorkbook, UploadTooLarge, decimal, validate_imo
from cargo_seal.persistence import repository
from cargo_seal.persistence.models import (
    DocumentDraft,
    Shipment,
    ShipmentChain,
    Vessel,
    VesselDocument,
)
from cargo_seal.runtime import Runtime
from cargo_seal.settings import Settings, get_settings
from cargo_seal.workflow import (
    Category,
    Conflict,
    NotFound,
    create_shipment,
    evidence,
    register_document,
    shipment_view,
)


class ShipmentAssignment(BaseModel):
    chain_id: UUID | None = None


class VesselProfile(BaseModel):
    name: str | None = Field(None, max_length=4096)
    date_built: date | None = None
    vessel_type: str | None = Field(None, max_length=256)
    gross_tonnage: str | None = Field(None, max_length=64)
    deadweight: str | None = Field(None, max_length=64)


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        runtime = Runtime(settings or get_settings())
        try:
            runtime.check()
            app.state.runtime = runtime
            yield
        finally:
            runtime.close()

    app = FastAPI(title="Cargo Seal", version="0.3.0", lifespan=lifespan)

    @app.get("/health")
    def health():
        app.state.runtime.check()
        return {"status": "ok"}

    @app.post("/api/requests", status_code=201)
    @app.post("/api/shipments/push", status_code=201, include_in_schema=False)
    async def ingest(file: UploadFile = File(...)):
        runtime = app.state.runtime
        try:
            data = await file.read(runtime.settings.max_upload_bytes + 1)
            result = await run_in_threadpool(
                runtime.intake.ingest, data, file.filename or ""
            )
        except UploadTooLarge as exc:
            raise HTTPException(413, str(exc)) from exc
        except InvalidWorkbook as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            await file.close()
        return JSONResponse(
            asdict(result), status_code=200 if result.duplicate else 201
        )

    @app.get("/api/requests")
    def list_requests(
        after_id: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=500),
        deal_number: str | None = None,
        imo: str | None = None,
    ):
        with app.state.runtime.sessions() as session:
            rows = repository.list_requests(
                session,
                after_id=after_id,
                limit=limit + 1,
                deal_number=deal_number,
                imo=imo,
            )
            return {
                "items": [repository.describe(row) for row in rows[:limit]],
                "next_after_id": (
                    rows[limit - 1].id if len(rows) > limit else None
                ),
            }

    @app.get("/api/requests/{request_id}")
    def read_request(request_id: int):
        with app.state.runtime.sessions() as session:
            record = repository.get_request(session, request_id)
            if record is None:
                raise HTTPException(404, "Request not found")
            return repository.describe(record, detail=True)

    @app.get("/api/requests/{request_id}/source")
    def source(request_id: int):
        with app.state.runtime.sessions() as session:
            record = repository.get_request(session, request_id)
            if record is None:
                raise HTTPException(404, "Request not found")
            return Response(
                record.source.content,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f'attachment; filename="request-{record.id}.xlsx"'
                },
            )

    @app.exception_handler(NotFound)
    async def not_found_handler(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict_handler(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.post("/api/requests/{request_id}/shipment")
    def assign_shipment(request_id: int, body: ShipmentAssignment):
        return create_shipment(
            app.state.runtime.sessions,
            request_id,
            str(body.chain_id) if body.chain_id else None,
        )

    @app.get("/api/shipments")
    def list_shipments(
        chain_id: UUID | None = None,
        after_id: str = "",
        limit: int = Query(100, ge=1, le=500),
    ):
        with app.state.runtime.sessions() as s:
            query = select(Shipment).where(Shipment.id > after_id)
            if chain_id:
                query = query.where(Shipment.chain_id == str(chain_id))
            rows = list(
                s.scalars(query.order_by(Shipment.id).limit(limit + 1))
            )
            return {
                "items": [shipment_view(r) for r in rows[:limit]],
                "next_after_id": (
                    rows[limit - 1].id if len(rows) > limit else None
                ),
            }

    @app.get("/api/shipments/{shipment_id}")
    def get_shipment(shipment_id: str):
        with app.state.runtime.sessions() as s:
            if (
                shipment_id.isdecimal()
            ):  # v0.2 compatibility alias; use /api/requests instead
                request = repository.get_request(s, int(shipment_id))
                if request is None:
                    raise NotFound("Request not found")
                return repository.describe(request, detail=True)
            try:
                normalized_id = str(UUID(shipment_id))
            except ValueError as exc:
                raise HTTPException(422, "Expected shipment UUID") from exc
            row = s.get(Shipment, normalized_id)
            if row is None:
                raise NotFound("Shipment not found")
            return shipment_view(row)

    @app.get("/api/chains")
    def list_chains(after_id: str = "", limit: int = Query(100, ge=1, le=500)):
        with app.state.runtime.sessions() as s:
            rows = list(
                s.scalars(
                    select(ShipmentChain)
                    .where(ShipmentChain.id > after_id)
                    .order_by(ShipmentChain.id)
                    .limit(limit + 1)
                )
            )
            return {
                "items": [
                    {
                        "id": r.id,
                        "status": r.status,
                        "created_at": r.created_at,
                    }
                    for r in rows[:limit]
                ],
                "next_after_id": (
                    rows[limit - 1].id if len(rows) > limit else None
                ),
            }

    @app.get("/api/chains/{chain_id}")
    def get_chain(chain_id: UUID):
        with app.state.runtime.sessions() as s:
            row = s.get(ShipmentChain, str(chain_id))
            if row is None:
                raise NotFound("Chain not found")
            return {
                "id": row.id,
                "status": row.status,
                "created_at": row.created_at,
            }

    @app.put("/api/vessels/{imo}")
    def put_vessel(imo: str, body: VesselProfile):
        try:
            imo = validate_imo(imo)
            changes = body.model_dump(exclude_unset=True)
            for key in ("gross_tonnage", "deadweight"):
                if changes.get(key) is not None:
                    changes[key] = format(decimal(changes[key], key), "f")
            with app.state.runtime.sessions.begin() as s:
                row = s.get(Vessel, imo)
                if row is None:
                    row = Vessel(imo=imo)
                    s.add(row)
                for key, value in changes.items():
                    setattr(row, key, value)
                s.flush()
                return evidence(
                    s,
                    imo,
                    datetime.now(timezone.utc).date(),
                    app.state.runtime.settings.agreed_class_providers,
                )
        except IntegrityError as exc:
            raise Conflict("Concurrent vessel update; retry") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/vessels")
    def list_vessels(
        after_imo: str = "", limit: int = Query(100, ge=1, le=500)
    ):
        with app.state.runtime.sessions() as s:
            rows = list(
                s.scalars(
                    select(Vessel)
                    .where(Vessel.imo > after_imo)
                    .order_by(Vessel.imo)
                    .limit(limit + 1)
                )
            )
            return {
                "items": [
                    {
                        "imo": r.imo,
                        "name": r.name,
                        "date_built": r.date_built,
                        "vessel_type": r.vessel_type,
                    }
                    for r in rows[:limit]
                ],
                "next_after_imo": (
                    rows[limit - 1].imo if len(rows) > limit else None
                ),
            }

    @app.get("/api/vessels/{imo}")
    def get_vessel(imo: str, as_of: date | None = None):
        with app.state.runtime.sessions() as s:
            return evidence(
                s,
                imo,
                as_of or datetime.now(timezone.utc).date(),
                app.state.runtime.settings.agreed_class_providers,
            )

    @app.post("/api/vessels/{imo}/documents")
    async def add_document(
        imo: str,
        category: Category = Form(...),
        file: UploadFile = File(...),
        provider: str | None = Form(None, max_length=4096),
        number: str | None = Form(None, max_length=4096),
        issued_on: date | None = Form(None),
        expires_on: date | None = Form(None),
    ):
        runtime = app.state.runtime
        try:
            data = await file.read(runtime.settings.max_upload_bytes + 1)
            if len(data) > runtime.settings.max_upload_bytes:
                raise HTTPException(413, "Document exceeds upload limit")
            return await run_in_threadpool(
                register_document,
                runtime.sessions,
                imo,
                category,
                data,
                file.filename or "",
                provider=provider,
                number=number,
                issued_on=issued_on,
                expires_on=expires_on,
                max_bytes=runtime.settings.max_upload_bytes,
            )
        except (Conflict, NotFound):
            raise
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            await file.close()

    @app.get("/api/vessels/{imo}/documents/{document_id}/source")
    def document_source(imo: str, document_id: int):
        with app.state.runtime.sessions() as s:
            row = s.get(VesselDocument, document_id)
            if row is None or row.vessel_imo != imo:
                raise NotFound("Document not found")
            return Response(
                row.content,
                media_type="application/pdf",
                headers={
                    "Content-Disposition": f'attachment; filename="evidence-{row.id}.pdf"',
                    "X-Content-Type-Options": "nosniff",
                },
            )

    @app.post("/api/requests/{request_id}/drafts", status_code=201)
    async def draft(
        request_id: int,
        template: UploadFile = File(...),
        overrides: str = Form("{}", max_length=65536),
        repeat_bills: bool = Form(False),
    ):
        runtime = app.state.runtime
        try:
            data = await template.read(runtime.settings.max_upload_bytes + 1)
            if len(data) > runtime.settings.max_upload_bytes:
                raise HTTPException(413, "Template exceeds upload limit")
            draft_id, _ = await run_in_threadpool(
                generate_draft,
                runtime.sessions,
                request_id,
                data,
                json.loads(overrides),
                repeat_bills=repeat_bills,
            )
            return {
                "id": draft_id,
                "download": f"/api/drafts/{draft_id}/source",
                "status": "DRAFT",
            }
        except NotFound:
            raise
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            await template.close()

    @app.get("/api/requests/{request_id}/drafts")
    def list_drafts(
        request_id: int,
        after_id: str = "",
        limit: int = Query(100, ge=1, le=500),
    ):
        with app.state.runtime.sessions() as s:
            if repository.get_request(s, request_id) is None:
                raise NotFound("Request not found")
            rows = list(
                s.scalars(
                    select(DocumentDraft)
                    .where(
                        DocumentDraft.request_id == request_id,
                        DocumentDraft.id > after_id,
                    )
                    .order_by(DocumentDraft.id)
                    .limit(limit + 1)
                )
            )
            return {
                "items": [
                    {
                        "id": r.id,
                        "created_at": r.created_at,
                        "template_sha256": r.template_sha256,
                        "output_sha256": r.output_sha256,
                    }
                    for r in rows[:limit]
                ],
                "next_after_id": (
                    rows[limit - 1].id if len(rows) > limit else None
                ),
            }

    @app.get("/api/drafts/{draft_id}/source")
    def draft_source(draft_id: UUID):
        with app.state.runtime.sessions() as s:
            row = s.get(DocumentDraft, str(draft_id))
            if row is None:
                raise NotFound("Draft not found")
            return Response(
                row.content,
                media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                headers={
                    "Content-Disposition": f'attachment; filename="draft-{row.id}.docx"'
                },
            )

    return app
