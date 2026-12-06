from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = depends_on = None

TABLES = {
    "pots": """name text NOT NULL, diameter_cm numeric(8,2) NOT NULL CHECK (diameter_cm > 0),
        depth_cm numeric(8,2) CHECK (depth_cm > 0), medium text, started_on date NOT NULL""",
    "pot_moves": """plant_id uuid NOT NULL, pot_id uuid, moved_on date NOT NULL,
        FOREIGN KEY (owner_id,plant_id) REFERENCES leaflab.plants(owner_id,id),
        FOREIGN KEY (owner_id,pot_id) REFERENCES leaflab.pots(owner_id,id)""",
    "pot_events": """pot_id uuid NOT NULL, event_on date NOT NULL,
        kind text NOT NULL CHECK (kind IN ('Watered','Substrate changed','Other')),
        notes text, FOREIGN KEY (owner_id,pot_id) REFERENCES leaflab.pots(owner_id,id)""",
    "propagation": """species text NOT NULL, common_name text, name text NOT NULL,
        method text NOT NULL CHECK (method IN ('Corm','Cutting','Division','Seedling')),
        position text CHECK (position IN ('Rooted base','Mid cut','Top cut','Unknown')),
        air_layered boolean, root_state text,
        started_on date NOT NULL, separated_on date, rooted_on date, first_leaf_on date,
        quantity int NOT NULL CHECK (quantity BETWEEN 1 AND 500),
        stage text NOT NULL CHECK (stage IN ('Waiting','Air layer attached','Sprouted','Rooted','First new leaf','Failed','Lost')),
        parent_plant_id uuid, batch_id uuid, pot_id uuid, resulting_plant_id uuid, notes text,
        UNIQUE(owner_id,resulting_plant_id),
        FOREIGN KEY (owner_id,parent_plant_id) REFERENCES leaflab.plants(owner_id,id),
        FOREIGN KEY (owner_id,batch_id) REFERENCES leaflab.propagation(owner_id,id),
        FOREIGN KEY (owner_id,pot_id) REFERENCES leaflab.pots(owner_id,id),
        FOREIGN KEY (owner_id,resulting_plant_id) REFERENCES leaflab.plants(owner_id,id)""",
    "propagation_leaves": """propagation_id uuid NOT NULL, leaf_id uuid NOT NULL,
        UNIQUE(owner_id,propagation_id,leaf_id),
        FOREIGN KEY (owner_id,propagation_id) REFERENCES leaflab.propagation(owner_id,id),
        FOREIGN KEY (owner_id,leaf_id) REFERENCES leaflab.leaves(owner_id,id)""",
}


def upgrade():
    op.execute("""ALTER TABLE leaflab.plants
        ADD COLUMN variegation text NOT NULL DEFAULT 'Unknown',
        ADD COLUMN nursery_label text""")
    for table, fields in TABLES.items():
        op.execute(f"""CREATE TABLE leaflab.{table} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(owner_id,id), {fields})""")
        op.execute(f"ALTER TABLE leaflab.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE leaflab.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY owner_scope ON leaflab.{table}
            USING (owner_id::text = current_setting('leaflab.owner_id', true))""")
    op.execute("""CREATE INDEX pot_move_history ON leaflab.pot_moves
        (owner_id,plant_id,moved_on DESC,created_at DESC)""")
    op.execute(
        "CREATE INDEX pot_event_history ON leaflab.pot_events(owner_id,pot_id,event_on DESC)"
    )
    op.execute(
        "CREATE INDEX propagation_batch ON leaflab.propagation(owner_id,batch_id)"
    )
    for table in ("plants", "pots", "propagation"):
        op.execute(f"""CREATE UNIQUE INDEX {table}_label_identity ON leaflab.{table}
            (owner_id, (upper(left(replace(id::text,'-',''),12))))""")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='leaflab_runtime') THEN
            GRANT SELECT, INSERT ON leaflab.pots,leaflab.pot_moves,leaflab.pot_events,
                leaflab.propagation,leaflab.propagation_leaves TO leaflab_runtime;
            GRANT UPDATE (stage,separated_on,rooted_on,first_leaf_on,resulting_plant_id)
                ON leaflab.propagation TO leaflab_runtime;
        END IF;
    END $$""")


def downgrade():
    raise RuntimeError("Restore a verified backup before removing collection records.")
