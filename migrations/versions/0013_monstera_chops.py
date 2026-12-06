from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE leaflab.chops (
            id uuid PRIMARY KEY,
            owner_id uuid NOT NULL,
            parent_plant_id uuid NOT NULL,
            cut_on date NOT NULL,
            base_leaf_number integer NOT NULL CHECK (base_leaf_number >= 0),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE (owner_id, id),
            UNIQUE (owner_id, parent_plant_id, id),
            FOREIGN KEY (owner_id, parent_plant_id) REFERENCES leaflab.plants(owner_id, id)
        );
        ALTER TABLE leaflab.chops ENABLE ROW LEVEL SECURITY;
        ALTER TABLE leaflab.chops FORCE ROW LEVEL SECURITY;
        CREATE POLICY owner_scope ON leaflab.chops
            USING (owner_id::text = current_setting('leaflab.owner_id', true));
        ALTER TABLE leaflab.propagation
            ADD COLUMN chop_id uuid,
            ADD COLUMN stem_order integer CHECK (stem_order >= 0),
            ADD COLUMN node_position text,
            ADD COLUMN stem_variegation text,
            ADD COLUMN growth_point_variegation text,
            ADD FOREIGN KEY (owner_id, parent_plant_id, chop_id)
                REFERENCES leaflab.chops(owner_id, parent_plant_id, id),
            ADD UNIQUE (owner_id, chop_id, stem_order),
            ADD CHECK (chop_id IS NULL OR (parent_plant_id IS NOT NULL AND stem_order IS NOT NULL));
        ALTER TABLE leaflab.photos
            ADD COLUMN propagation_id uuid,
            ADD FOREIGN KEY (owner_id, propagation_id) REFERENCES leaflab.propagation(owner_id, id);
        DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname='leaflab_runtime') THEN
                GRANT SELECT, INSERT ON leaflab.chops TO leaflab_runtime;
            END IF;
        END $$;
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before removing chop history.")
