from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = depends_on = None


def upgrade():
    op.execute("""ALTER TABLE leaflab.measurements
        ADD COLUMN width_in numeric(12,6) CHECK (width_in > 0),
        ADD COLUMN width_original text,
        ADD COLUMN width_unit text CHECK (width_unit IN ('in','cm')),
        ADD CONSTRAINT width_source_complete CHECK (
            (width_in IS NULL AND width_original IS NULL AND width_unit IS NULL)
            OR (width_in IS NOT NULL AND width_original IS NOT NULL AND width_unit IS NOT NULL)
        )""")

    op.execute("""ALTER TABLE leaflab.species_benchmarks
        ADD COLUMN width_growers integer CHECK (width_growers >= 10),
        ADD COLUMN width_leaves integer CHECK (width_leaves >= width_growers),
        ADD COLUMN width_p25 double precision,
        ADD COLUMN width_median double precision,
        ADD COLUMN width_p75 double precision""")


def downgrade():
    raise RuntimeError("Restore a verified backup before removing recorded widths.")
