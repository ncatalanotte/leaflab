from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE leaflab.beta_members (
        owner_id uuid PRIMARY KEY, admitted_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("ALTER TABLE leaflab.beta_members ENABLE ROW LEVEL SECURITY")
    op.execute("""INSERT INTO leaflab.species(id, scientific_name) VALUES
        ('ab71e558-6c9f-54b0-8c1a-ef9966a01337', 'Anthurium warocqueanum'),
        ('ab71e558-6c9f-54b0-8c1a-ef9966a01338', 'Anthurium veitchii'),
        ('ab71e558-6c9f-54b0-8c1a-ef9966a01339', 'Anthurium pallidiflorum'),
        ('ab71e558-6c9f-54b0-8c1a-ef9966a0133a', 'Anthurium friedrichsthalii')
        ON CONFLICT DO NOTHING""")
    op.execute("REVOKE ALL ON leaflab.beta_members FROM PUBLIC")
    op.execute("""CREATE FUNCTION leaflab.admit_beta(candidate uuid, allow_new boolean, capacity integer)
      RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
      BEGIN
        IF EXISTS (SELECT FROM leaflab.beta_members WHERE owner_id = candidate) THEN
          RETURN true;
        END IF;
        IF NOT allow_new OR candidate IS NULL OR capacity NOT BETWEEN 1 AND 100 THEN
          RETURN false;
        END IF;
        PERFORM pg_advisory_xact_lock(754029613);
        IF EXISTS (SELECT FROM leaflab.beta_members WHERE owner_id = candidate) THEN
          RETURN true;
        END IF;
        IF (SELECT count(*) FROM leaflab.beta_members) >= capacity THEN
          RETURN false;
        END IF;
        INSERT INTO leaflab.beta_members(owner_id) VALUES (candidate);
        RETURN true;
      END $$""")
    op.execute(
        "REVOKE ALL ON FUNCTION leaflab.admit_beta(uuid, boolean, integer) FROM PUBLIC"
    )
    op.execute("""CREATE TABLE leaflab.research_choices (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        version text NOT NULL, opted_in boolean NOT NULL)""")
    op.execute("""CREATE INDEX research_choice_latest
        ON leaflab.research_choices(owner_id, created_at DESC, id DESC)""")
    op.execute("ALTER TABLE leaflab.research_choices ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE leaflab.research_choices FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY owner_scope ON leaflab.research_choices USING
        (owner_id::text = current_setting('leaflab.owner_id', true))""")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='leaflab_runtime') THEN
            GRANT SELECT, INSERT ON leaflab.research_choices TO leaflab_runtime;
            GRANT EXECUTE ON FUNCTION leaflab.admit_beta(uuid, boolean, integer) TO leaflab_runtime;
        END IF;
    END $$""")

    op.execute("""CREATE OR REPLACE FUNCTION leaflab.immutable()
      RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
      BEGIN
        IF TG_OP = 'DELETE'
           AND current_setting('leaflab.purge_owner', true) = OLD.owner_id::text
           AND pg_has_role(session_user,
                 (SELECT relowner FROM pg_class WHERE oid = TG_RELID), 'USAGE')
        THEN
          RETURN OLD;
        END IF;
        RAISE EXCEPTION 'Forecast evidence is immutable';
      END $$""")


def downgrade():
    raise RuntimeError(
        "Restore a verified backup before removing beta enrollment or consent history."
    )
