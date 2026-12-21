"""SQLAlchemy Core mirror of the data-foundation-v2 tables (backend migrations 009, 011, 015, 017, 018 and 021).

The migrations are the source of truth; tests/test_v2_schema.py fails when they diverge.
Only columns are mirrored (constraints live in the migration).
"""
import os

from sqlalchemy import (
    ARRAY, BigInteger, Boolean, CHAR, Column, Date, DateTime, Engine, ForeignKey, Integer, MetaData,
    Numeric, SmallInteger, Table, Text, create_engine,
)
from sqlalchemy.dialects.postgresql import JSONB

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://cotagraph:localdev_only@postgres:5432/cotagraph"
)

metadata = MetaData()

person = Table(
    "person", metadata,
    Column("id", Integer, primary_key=True),
    Column("civil_name", Text, nullable=False),
    Column("civil_name_norm", Text, nullable=False),
    Column("display_name", Text, nullable=False),
    Column("birth_date", Date),
    Column("cpf_hash", CHAR(64)),
    Column("cpf_mask_hash", CHAR(64)),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
)

person_identity = Table(
    "person_identity", metadata,
    Column("id", Integer, primary_key=True),
    Column("person_id", Integer, ForeignKey("person.id"), nullable=False),
    Column("source", Text, nullable=False),
    Column("source_id", Text, nullable=False),
    Column("confidence", Text, nullable=False),
    Column("method", Text, nullable=False),
    Column("created_at", DateTime(timezone=True)),
    Column("photo_url", Text),
)

mandate = Table(
    "mandate", metadata,
    Column("id", Integer, primary_key=True),
    Column("person_id", Integer, ForeignKey("person.id"), nullable=False),
    Column("house", Text, nullable=False),
    Column("house_member_id", Text, nullable=False),
    Column("legislature", Integer, nullable=False),
    Column("start_date", Date),
    Column("end_date", Date),
    Column("party", Text),
    Column("uf", CHAR(2)),
    Column("source_mandate_id", Text),
    Column("display_name", Text),
)

author = Table(
    "author", metadata,
    Column("id", Integer, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("siop_code", Text),
    Column("display_name", Text, nullable=False),
    Column("uf", CHAR(2)),
    Column("person_id", Integer, ForeignKey("person.id")),
    Column("house", Text),
)

identity_review = Table(
    "identity_review", metadata,
    Column("id", Integer, primary_key=True),
    Column("source", Text, nullable=False),
    Column("source_id", Text, nullable=False),
    Column("candidate_person_ids", ARRAY(Integer), nullable=False),
    Column("reason", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("note", Text),
    Column("created_at", DateTime(timezone=True)),
    Column("resolved_at", DateTime(timezone=True)),
)

supplier = Table(
    "supplier", metadata,
    Column("id", Integer, primary_key=True),
    Column("natural_key", Text, nullable=False),
    Column("cnpj", CHAR(14)),
    Column("kind", Text, nullable=False),
    Column("canonical_name", Text, nullable=False),
    Column("aliases", ARRAY(Text), nullable=False),
    Column("mandate_id", Integer, ForeignKey("mandate.id")),
    Column("note", Text),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
    Column("legal_nature", Text),
    Column("uf", CHAR(2)),
    Column("municipality", Text),
)

quota_expense = Table(
    "quota_expense", metadata,
    Column("id", BigInteger, primary_key=True),
    Column("house", Text, nullable=False),
    Column("mandate_id", Integer, ForeignKey("mandate.id")),
    Column("holder_label", Text),
    Column("year", Integer, nullable=False),
    Column("month", SmallInteger),
    Column("expense_date", Date),
    Column("category", Text),
    Column("specification", Text),
    Column("supplier_id", Integer, ForeignKey("supplier.id"), nullable=False),
    Column("supplier_name", Text),
    Column("document_number", Text),
    Column("document_type", Text),
    Column("installment", Integer),
    Column("source_document_id", Text),
    Column("gross_brl", Numeric(14, 2)),
    Column("glosa_brl", Numeric(14, 2)),
    Column("net_brl", Numeric(14, 2), nullable=False),
    Column("refund_brl", Numeric(14, 2)),
    Column("source_file", Text, nullable=False),
    Column("source_row_hash", CHAR(64), nullable=False),
    Column("loaded_at", DateTime(timezone=True)),
)

dataset_partition = Table(
    "dataset_partition", metadata,
    Column("id", Integer, primary_key=True),
    Column("source", Text, nullable=False),
    Column("partition_key", Text, nullable=False),
    Column("loaded_at", DateTime(timezone=True)),
    Column("source_rows", Integer, nullable=False),
    Column("persisted_rows", Integer, nullable=False),
    Column("source_sum_brl", Numeric(18, 2)),
    Column("persisted_sum_brl", Numeric(18, 2)),
    Column("profile", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("stats", JSONB, nullable=False),
    Column("error", Text),
)

amendment = Table(
    "amendment", metadata,
    Column("id", Integer, primary_key=True),
    Column("code", Text, nullable=False),
    Column("synthetic_code", Boolean, nullable=False),
    Column("type", Text, nullable=False),
    Column("author_id", Integer, ForeignKey("author.id"), nullable=False),
    Column("year", Integer, nullable=False),
    Column("number", Text),
    Column("function", Text),
    Column("subfunction", Text),
    Column("locality", Text),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
)

amendment_payment = Table(
    "amendment_payment", metadata,
    Column("id", BigInteger, primary_key=True),
    Column("amendment_id", Integer, ForeignKey("amendment.id"), nullable=False),
    Column("type", Text, nullable=False),
    Column("payment_month", Date, nullable=False),
    Column("beneficiary_supplier_id", Integer, ForeignKey("supplier.id"), nullable=False),
    Column("beneficiary_masked", Boolean, nullable=False),
    Column("beneficiary_type", Text),
    Column("uf", CHAR(2)),
    Column("municipality", Text),
    Column("value_brl", Numeric(16, 2), nullable=False),
    Column("indicated_by_name", Text),
    Column("indicated_by_person_id", Integer, ForeignKey("person.id")),
    Column("source_file", Text, nullable=False),
    Column("source_row_hash", CHAR(64), nullable=False),
    Column("loaded_at", DateTime(timezone=True)),
)

amendment_convenio = Table(
    "amendment_convenio", metadata,
    Column("id", Integer, primary_key=True),
    Column("amendment_id", Integer, ForeignKey("amendment.id"), nullable=False),
    Column("convenio_number", Text, nullable=False),
    Column("type", Text, nullable=False),
    Column("convenente_name", Text, nullable=False),
    Column("convenente_supplier_id", Integer, ForeignKey("supplier.id")),
    Column("object_description", Text),
    Column("function", Text),
    Column("subfunction", Text),
    Column("locality", Text),
    Column("published_date", Date),
    Column("value_brl", Numeric(16, 2), nullable=False),
    Column("source_file", Text, nullable=False),
    Column("source_row_hash", CHAR(64), nullable=False),
    Column("loaded_at", DateTime(timezone=True)),
)

supplier_registry = Table(
    "supplier_registry", metadata,
    Column("supplier_id", Integer, ForeignKey("supplier.id"), primary_key=True),
    Column("cnpj_basico", CHAR(8), nullable=False),
    Column("legal_name", Text, nullable=False),
    Column("legal_nature_code", CHAR(4)),
    Column("legal_nature", Text),
    Column("share_capital_brl", Numeric(18, 2)),
    Column("company_size_code", CHAR(2)),
    Column("company_size", Text),
    Column("is_headquarters", Boolean),
    Column("registration_status_code", CHAR(2)),
    Column("registration_status", Text),
    Column("registration_status_date", Date),
    Column("opening_date", Date),
    Column("cnae_main_code", CHAR(7)),
    Column("cnae_main", Text),
    Column("cnae_secondary_codes", ARRAY(Text)),
    Column("uf", CHAR(2)),
    Column("municipality_code", Text),
    Column("municipality", Text),
    Column("snapshot", Text, nullable=False),
    Column("source_row_hash", CHAR(64), nullable=False),
    Column("loaded_at", DateTime(timezone=True)),
)

supplier_partner = Table(
    "supplier_partner", metadata,
    Column("id", Integer, primary_key=True),
    Column("supplier_id", Integer, ForeignKey("supplier.id"), nullable=False),
    Column("partner_kind", Text, nullable=False),
    Column("partner_name", Text, nullable=False),
    Column("partner_name_norm", Text, nullable=False),
    Column("partner_document", Text),
    Column("qualification_code", CHAR(2)),
    Column("qualification", Text),
    Column("entry_date", Date),
    Column("snapshot", Text, nullable=False),
    Column("source_row_hash", CHAR(64), nullable=False),
    Column("loaded_at", DateTime(timezone=True)),
)

registry_lookup = Table(
    "registry_lookup", metadata,
    Column("snapshot", Text, primary_key=True),
    Column("kind", Text, primary_key=True),
    Column("code", Text, primary_key=True),
    Column("label", Text, nullable=False),
)

V2_TABLES = (
    person, person_identity, mandate, author, identity_review, supplier, quota_expense, dataset_partition,
    amendment, amendment_payment, amendment_convenio, supplier_registry, supplier_partner, registry_lookup,
)


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or DATABASE_URL)
