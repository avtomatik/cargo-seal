"""Introduce vessel evidence, shipment chains and non-binding drafts."""

from datetime import date

import sqlalchemy as sa
from alembic import op

revision = "0002_workflow"
down_revision = "0001_intake"
branch_labels = None
depends_on = None


def upgrade():
    vessels = op.create_table(
        "vessels",
        sa.Column("imo", sa.String(7), primary_key=True),
        sa.Column("name", sa.Text),
        sa.Column("date_built", sa.Date),
        sa.Column("vessel_type", sa.Text),
        sa.Column("gross_tonnage", sa.String(64)),
        sa.Column("deadweight", sa.String(64)),
    )
    op.create_table(
        "vessel_documents",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "vessel_imo",
            sa.String(7),
            sa.ForeignKey("vessels.imo"),
            nullable=False,
        ),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("provider", sa.Text),
        sa.Column("number", sa.Text),
        sa.Column("issued_on", sa.Date),
        sa.Column("expires_on", sa.Date),
        sa.Column("received_at", sa.String(32), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary, nullable=False),
        sa.UniqueConstraint(
            "vessel_imo", "category", "sha256", name="uq_vessel_document"
        ),
    )
    op.create_index(
        "ix_vessel_documents_vessel_imo", "vessel_documents", ["vessel_imo"]
    )
    op.create_table(
        "shipment_chains",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
    )
    op.create_table(
        "shipments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "chain_id",
            sa.String(36),
            sa.ForeignKey("shipment_chains.id"),
            nullable=False,
        ),
        sa.Column(
            "request_id",
            sa.Integer,
            sa.ForeignKey("insurance_requests.id"),
            unique=True,
            nullable=False,
        ),
        sa.Column("created_at", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
    )
    op.create_index("ix_shipments_chain_id", "shipments", ["chain_id"])
    op.create_table(
        "document_drafts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "request_id",
            sa.Integer,
            sa.ForeignKey("insurance_requests.id"),
            nullable=False,
        ),
        sa.Column("created_at", sa.String(32), nullable=False),
        sa.Column("template_sha256", sa.String(64), nullable=False),
        sa.Column("output_sha256", sa.String(64), nullable=False),
        sa.Column("context", sa.JSON, nullable=False),
        sa.Column("template", sa.LargeBinary, nullable=False),
        sa.Column("content", sa.LargeBinary, nullable=False),
    )
    op.create_index(
        "ix_document_drafts_request_id", "document_drafts", ["request_id"]
    )
    connection = op.get_bind()
    requests = sa.table(
        "insurance_requests",
        sa.column("id", sa.Integer),
        sa.column("vessel_imo", sa.String),
        sa.column("summary", sa.JSON),
    )
    seen = set()
    for row in connection.execute(
        sa.select(requests.c.vessel_imo, requests.c.summary).order_by(
            requests.c.id
        )
    ):
        if row.vessel_imo not in seen:
            seen.add(row.vessel_imo)
            summary = row.summary
            connection.execute(
                vessels.insert().values(
                    imo=row.vessel_imo,
                    name=summary.get("vessel"),
                    date_built=(
                        date.fromisoformat(summary["date_built"])
                        if summary.get("date_built")
                        else None
                    ),
                )
            )


def downgrade():
    for table in (
        "document_drafts",
        "shipments",
        "shipment_chains",
        "vessel_documents",
        "vessels",
    ):
        op.drop_table(table)
