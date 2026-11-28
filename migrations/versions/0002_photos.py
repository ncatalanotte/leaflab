from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

OWNER_PATH = """bucket_id = 'leaflab-photos'
    AND (storage.foldername(name))[1] = (SELECT auth.uid())::text"""


def upgrade():
    op.execute("""CREATE TABLE leaflab.photos (
        id uuid PRIMARY KEY, owner_id uuid NOT NULL, plant_id uuid NOT NULL,
        leaf_id uuid, measurement_id uuid, caption text NOT NULL DEFAULT '',
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CHECK (length(caption) <= 300),
        CHECK (measurement_id IS NULL OR leaf_id IS NOT NULL),
        FOREIGN KEY (owner_id,plant_id) REFERENCES leaflab.plants(owner_id,id),
        FOREIGN KEY (owner_id,plant_id,leaf_id) REFERENCES leaflab.leaves(owner_id,plant_id,id),
        FOREIGN KEY (owner_id,leaf_id,measurement_id)
            REFERENCES leaflab.measurements(owner_id,leaf_id,id)
    )""")
    op.execute("""CREATE INDEX photos_latest
        ON leaflab.photos(owner_id, plant_id, created_at DESC, id DESC)""")
    op.execute("ALTER TABLE leaflab.photos ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE leaflab.photos FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY owner_scope ON leaflab.photos USING
        (owner_id::text = current_setting('leaflab.owner_id', true))""")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='leaflab_runtime') THEN
            GRANT SELECT, INSERT ON leaflab.photos TO leaflab_runtime;
        END IF;
    END $$""")
    op.execute(f"""DO $$ BEGIN
        IF to_regclass('storage.objects') IS NOT NULL THEN
            CREATE POLICY leaflab_photo_read ON storage.objects
                FOR SELECT TO authenticated USING ({OWNER_PATH});
            CREATE POLICY leaflab_photo_add ON storage.objects
                FOR INSERT TO authenticated WITH CHECK ({OWNER_PATH});
            CREATE POLICY leaflab_photo_cleanup ON storage.objects
                FOR DELETE TO authenticated USING ({OWNER_PATH});
        END IF;
    END $$""")


def downgrade():
    raise RuntimeError("Restore a verified backup before rolling back photo metadata.")
