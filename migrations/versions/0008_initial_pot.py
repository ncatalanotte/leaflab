from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None


def upgrade():
    op.execute("""ALTER TABLE leaflab.pots
        ALTER COLUMN diameter_cm DROP NOT NULL,
        ALTER COLUMN started_on DROP NOT NULL""")
    op.execute("""ALTER TABLE leaflab.plants
        ADD COLUMN initial_pot_id uuid,
        ADD COLUMN initial_pot_on date,
        ADD FOREIGN KEY (owner_id, initial_pot_id) REFERENCES leaflab.pots(owner_id,id),
        ADD CHECK (initial_pot_on IS NULL OR initial_pot_id IS NOT NULL)""")

    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='leaflab_runtime') THEN
            GRANT UPDATE(diameter_cm,depth_cm) ON leaflab.pots TO leaflab_runtime;
        END IF;
    END $$""")


def downgrade():
    raise RuntimeError(
        "Restore a verified backup before removing initial plant placements."
    )
