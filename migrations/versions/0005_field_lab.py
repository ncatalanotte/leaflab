from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE leaflab.field_entries (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        owner_id uuid NOT NULL,
        plant_id uuid NOT NULL,
        leaf_id uuid,
        kind text NOT NULL CHECK (kind IN (
            'forecast','milestone','outline','trial','shelf','roots','passport',
            'cross','loss','cohort','matchup','study')),
        recorded_at timestamptz NOT NULL,
        attributes jsonb NOT NULL CHECK(jsonb_typeof(attributes)='object'),
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE(owner_id,id),
        FOREIGN KEY(owner_id,plant_id) REFERENCES leaflab.plants(owner_id,id),
        FOREIGN KEY(owner_id,plant_id,leaf_id) REFERENCES leaflab.leaves(owner_id,plant_id,id),
        CHECK (kind <> 'forecast' OR leaf_id IS NOT NULL)
    )""")
    op.execute(
        "CREATE INDEX field_plant ON leaflab.field_entries(owner_id,plant_id,kind,recorded_at DESC)"
    )
    op.execute("""CREATE UNIQUE INDEX field_one_submission
        ON leaflab.field_entries(owner_id,leaf_id,kind,(attributes->>'group'))
        WHERE kind IN ('cohort','matchup','study')""")
    op.execute("""CREATE INDEX field_contributions
        ON leaflab.field_entries(kind,(attributes->>'group'),(attributes->>'setup'))
        WHERE kind IN ('cohort','matchup','study')""")
    op.execute("""CREATE TRIGGER immutable_field_forecast BEFORE UPDATE OR DELETE ON leaflab.field_entries
        FOR EACH ROW WHEN (OLD.kind='forecast') EXECUTE FUNCTION leaflab.immutable()""")
    op.execute("ALTER TABLE leaflab.field_entries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE leaflab.field_entries FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY field_owner ON leaflab.field_entries USING
        (owner_id::text = current_setting('leaflab.owner_id', true))""")
    # Only fixed aggregate columns leave the definer. Group keys and setup are exact matches.
    op.execute("""CREATE FUNCTION leaflab.field_results(mode text, group_key text, setup_key text)
        RETURNS TABLE(growers bigint, leaves bigint, low double precision,
                      median double precision, high double precision)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
        AS $$
        SELECT count(DISTINCT e.owner_id), count(*),
               percentile_cont(.25) WITHIN GROUP (ORDER BY (e.attributes->>'value')::float8),
               percentile_cont(.5) WITHIN GROUP (ORDER BY (e.attributes->>'value')::float8),
               percentile_cont(.75) WITHIN GROUP (ORDER BY (e.attributes->>'value')::float8)
        FROM leaflab.field_entries e
        CROSS JOIN LATERAL (
            SELECT c.opted_in FROM leaflab.research_choices c WHERE c.owner_id=e.owner_id
            ORDER BY c.created_at DESC, c.id DESC LIMIT 1
        ) consent
        WHERE consent.opted_in AND mode IN ('cohort','matchup','study') AND e.kind=mode
          AND e.attributes->>'group'=group_key
          AND (setup_key IS NULL OR e.attributes->>'setup'=setup_key)
          AND EXISTS (
              SELECT 1 FROM leaflab.field_entries own
              WHERE own.owner_id::text=current_setting('leaflab.owner_id', true)
                AND own.kind=mode AND own.attributes->>'group'=group_key
          )
        HAVING count(DISTINCT e.owner_id) >= CASE WHEN mode='cohort' THEN 3 ELSE 10 END
        $$""")
    op.execute(
        "REVOKE ALL ON FUNCTION leaflab.field_results(text,text,text) FROM PUBLIC"
    )
    op.execute("""CREATE FUNCTION leaflab.withdraw_field(record_id uuid)
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
        DELETE FROM leaflab.field_entries WHERE id=record_id AND kind<>'forecast'
           AND owner_id::text=current_setting('leaflab.owner_id', true)
        $$""")
    op.execute("REVOKE ALL ON FUNCTION leaflab.withdraw_field(uuid) FROM PUBLIC")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname='leaflab_runtime') THEN
            GRANT SELECT,INSERT ON leaflab.field_entries TO leaflab_runtime;
            GRANT EXECUTE ON FUNCTION leaflab.withdraw_field(uuid) TO leaflab_runtime;
            GRANT EXECUTE ON FUNCTION leaflab.field_results(text,text,text) TO leaflab_runtime;
        END IF;
    END $$""")


def downgrade():
    raise RuntimeError("Restore a verified backup before removing Field Lab records.")
