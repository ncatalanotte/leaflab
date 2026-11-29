from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE leaflab.photos ADD COLUMN captured_at timestamptz")
    op.execute("""CREATE TABLE leaflab.species_benchmarks (
        species text PRIMARY KEY,
        leaves integer NOT NULL CHECK (leaves >= growers),
        growers integer NOT NULL CHECK (growers >= 10),
        p25 double precision NOT NULL,
        median double precision NOT NULL,
        p75 double precision NOT NULL,
        refreshed_at timestamptz NOT NULL,
        CHECK (p25 <= median AND median <= p75)
    )""")
    op.execute("REVOKE ALL ON leaflab.species_benchmarks FROM PUBLIC")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='leaflab_runtime') THEN
            GRANT SELECT ON leaflab.species_benchmarks TO leaflab_runtime;
        END IF;
    END $$""")


def downgrade():
    raise RuntimeError("Restore a verified backup before removing insight metadata.")
