"""Table definitions. Every change here also needs an Alembic migration."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

# Predictable names let later migrations refer to a constraint.
metadata = MetaData(
    naming_convention={
        "pk": "pk_%(table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
    }
)

# Only records that passed validation. This is the table that search reads.
artifacts = Table(
    "artifacts",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=func.uuidv7()),
    Column("source", Text, nullable=False),
    Column("source_object_id", Text, nullable=False),
    Column("source_url", Text, nullable=False),
    Column("title", Text),
    Column("description", Text),
    Column("artifact_type", Text),
    Column("civilization", Text),
    Column("period", Text),
    Column("date_start", Integer),
    Column("date_end", Integer),
    Column("material_raw", Text),
    Column("materials", ARRAY(Text), nullable=False, server_default=text("'{}'")),
    Column("motifs", ARRAY(Text), nullable=False, server_default=text("'{}'")),
    Column("dimensions_raw", Text),
    Column("image_url", Text),
    Column("metadata_license", Text, nullable=False),
    Column("image_rights", Text),
    Column("search_text", Text, nullable=False),
    Column("raw_payload", JSONB, nullable=False),
    Column("source_updated_at", DateTime(timezone=True)),
    Column("processing_version", Integer, nullable=False),
    Column("last_fetched_at", DateTime(timezone=True), nullable=False),
    Column("withdrawn_at", DateTime(timezone=True)),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    # One row per museum object, even if two ingestion processes run at once.
    UniqueConstraint("source", "source_object_id"),
    CheckConstraint(r"search_text ~ '\S'", name="search_text_not_blank"),
    CheckConstraint("date_start <= date_end", name="dates_in_order"),
)

# Records we received but could not accept. Search never reads this table.
pending_artifacts = Table(
    "pending_artifacts",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=func.uuidv7()),
    Column("source", Text, nullable=False),
    Column("source_object_id", Text, nullable=False),
    Column("raw_payload", JSONB, nullable=False),
    Column("missing_fields", ARRAY(Text), nullable=False, server_default=text("'{}'")),
    Column("failure_reasons", ARRAY(Text), nullable=False),
    Column("status", Text, nullable=False, server_default=text("'pending'")),
    Column("source_updated_at", DateTime(timezone=True)),
    Column("processing_version", Integer, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("last_attempted_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("source", "source_object_id"),
    CheckConstraint("status IN ('pending', 'resolved')", name="status_is_known"),
)
