"""Initial immutable intake ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0001_intake"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "insurance_requests",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("received_at", sa.String(32), nullable=False),
        sa.Column("form_version", sa.String(16), nullable=False),
        sa.Column("deal_number", sa.String(128)),
        sa.Column("vessel_imo", sa.String(7), nullable=False),
        sa.Column("operator", sa.Text),
        sa.Column("summary", sa.JSON, nullable=False),
        sa.Column("warnings", sa.JSON, nullable=False),
    )
    for col in ("received_at", "deal_number", "vessel_imo"):
        op.create_index(
            f"ix_insurance_requests_{col}", "insurance_requests", [col]
        )
    op.create_table(
        "source_workbooks",
        sa.Column(
            "request_id",
            sa.Integer,
            sa.ForeignKey("insurance_requests.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("content", sa.LargeBinary, nullable=False),
    )
    op.create_table(
        "bills_of_lading",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "request_id",
            sa.Integer,
            sa.ForeignKey("insurance_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_row", sa.Integer, nullable=False),
        sa.Column("number", sa.Text, nullable=False),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("product", sa.Text, nullable=False),
        sa.Column("weight_mt", sa.String(64), nullable=False),
        sa.Column("value_usd_100", sa.String(64), nullable=False),
        sa.Column("volume_bbl", sa.String(64)),
        sa.UniqueConstraint(
            "request_id", "source_row", name="uq_bill_source_row"
        ),
    )
    op.create_index(
        "ix_bills_of_lading_request_id", "bills_of_lading", ["request_id"]
    )


def downgrade():
    op.drop_table("bills_of_lading")
    op.drop_table("source_workbooks")
    op.drop_table("insurance_requests")
