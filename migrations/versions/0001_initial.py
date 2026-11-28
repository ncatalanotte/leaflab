from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = {
    "profiles": "timezone text NOT NULL DEFAULT 'America/Denver', preferred_time time NOT NULL DEFAULT '21:30', preferred_unit text NOT NULL DEFAULT 'in'",
    "plants": "species text NOT NULL, species_id uuid REFERENCES leaflab.species(id), common_name text, cultivar text, nickname text NOT NULL, accession text, acquired date, medium text, archived boolean NOT NULL DEFAULT false",
    "leaves": """plant_id uuid NOT NULL, number integer NOT NULL, emergence timestamptz,
        precision text NOT NULL DEFAULT 'exact', status text NOT NULL DEFAULT 'expanding'
        CHECK (status IN ('pre_emergence','expanding','length_stable','hardened','aborted')),
        final numeric(12,6) CHECK (final > 0), width numeric(12,6) CHECK (width > 0),
        stable_at timestamptz, hardened_at timestamptz, medium text, notes text,
        stressed boolean NOT NULL DEFAULT false, reference_eligible boolean NOT NULL DEFAULT true,
        eligibility_reason text, final_quality text,
        UNIQUE (owner_id,plant_id,number), UNIQUE (owner_id,plant_id,id),
        FOREIGN KEY (owner_id,plant_id) REFERENCES leaflab.plants(owner_id,id)""",
    "measurements": """leaf_id uuid NOT NULL, observed_at timestamptz NOT NULL,
        length_in numeric(12,6) NOT NULL CHECK (length_in > 0),
        original text NOT NULL, unit text NOT NULL CHECK (unit IN ('cm','in')),
        precision text NOT NULL, quality text NOT NULL, blade_state text, notes text,
        request_id uuid NOT NULL, supersedes uuid, current boolean NOT NULL DEFAULT true,
        voided boolean NOT NULL DEFAULT false, UNIQUE (owner_id,request_id),
        UNIQUE (owner_id,leaf_id,id),
        FOREIGN KEY (owner_id,leaf_id) REFERENCES leaflab.leaves(owner_id,id),
        FOREIGN KEY (owner_id,leaf_id,supersedes) REFERENCES leaflab.measurements(owner_id,leaf_id,id)""",
    "care_events": """plant_id uuid NOT NULL, leaf_id uuid, category text NOT NULL,
        starts_at timestamptz NOT NULL, ends_at timestamptz, precision text NOT NULL,
        severity text, attributes jsonb NOT NULL DEFAULT '{}', notes text,
        CHECK (ends_at IS NULL OR ends_at >= starts_at),
        FOREIGN KEY (owner_id,plant_id) REFERENCES leaflab.plants(owner_id,id),
        FOREIGN KEY (owner_id,plant_id,leaf_id) REFERENCES leaflab.leaves(owner_id,plant_id,id)""",
    "model_runs": """leaf_id uuid NOT NULL, version text NOT NULL, code_version text NOT NULL,
        issued_at timestamptz NOT NULL, snapshot jsonb NOT NULL, diagnostics jsonb NOT NULL,
        input_key text NOT NULL, reference_id uuid, UNIQUE(owner_id,leaf_id,input_key),
        UNIQUE(owner_id,leaf_id,id),
        FOREIGN KEY (owner_id,leaf_id) REFERENCES leaflab.leaves(owner_id,id),
        FOREIGN KEY (owner_id,reference_id) REFERENCES leaflab.leaves(owner_id,id)""",
    "forecasts": """run_id uuid NOT NULL, leaf_id uuid NOT NULL, kind text NOT NULL,
        issued_at timestamptz NOT NULL, cutoff timestamptz NOT NULL, target timestamptz,
        endpoint numeric(12,6), next_length numeric(12,6), plateau double precision,
        lower_bound numeric(12,6), upper_bound numeric(12,6), confidence text NOT NULL,
        status text NOT NULL, UNIQUE(owner_id,run_id,kind), UNIQUE(owner_id,leaf_id,id),
        CHECK(cutoff <= issued_at OR status = 'legacy'),
        FOREIGN KEY(owner_id,leaf_id,run_id) REFERENCES leaflab.model_runs(owner_id,leaf_id,id)""",
    "forecast_points": """forecast_id uuid NOT NULL, day double precision NOT NULL,
        target timestamptz NOT NULL, length_in numeric(12,6) NOT NULL, kind text NOT NULL,
        UNIQUE(owner_id,forecast_id,day),
        FOREIGN KEY(owner_id,forecast_id) REFERENCES leaflab.forecasts(owner_id,id)""",
    "forecast_scores": """forecast_id uuid NOT NULL, leaf_id uuid NOT NULL, measurement_id uuid,
        supersedes uuid, target timestamptz, actual_at timestamptz NOT NULL,
        prediction numeric(12,6) NOT NULL, aligned numeric(12,6), actual numeric(12,6) NOT NULL,
        version text NOT NULL, UNIQUE(owner_id,forecast_id,id),
        FOREIGN KEY(owner_id,leaf_id,forecast_id) REFERENCES leaflab.forecasts(owner_id,leaf_id,id),
        FOREIGN KEY(owner_id,leaf_id,measurement_id) REFERENCES leaflab.measurements(owner_id,leaf_id,id),
        FOREIGN KEY(owner_id,forecast_id,supersedes) REFERENCES leaflab.forecast_scores(owner_id,forecast_id,id)""",
}


def upgrade():
    op.execute("CREATE SCHEMA leaflab")
    op.execute("REVOKE ALL ON SCHEMA leaflab FROM PUBLIC")
    op.execute("""CREATE TABLE leaflab.species (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), scientific_name text NOT NULL,
        common_name text)""")
    op.execute(
        "CREATE UNIQUE INDEX species_name ON leaflab.species(lower(scientific_name))"
    )
    op.execute("""INSERT INTO leaflab.species(id,scientific_name) VALUES
        ('ab71e558-6c9f-54b0-8c1a-ef9966a01334','Anthurium crystallinum'),
        ('ab71e558-6c9f-54b0-8c1a-ef9966a01335','Anthurium clarinervium'),
        ('ab71e558-6c9f-54b0-8c1a-ef9966a01336','Anthurium andraeanum')""")
    op.execute("""CREATE FUNCTION leaflab.stamp_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN NEW.updated_at = clock_timestamp(); RETURN NEW; END $$""")
    for name, columns in TABLES.items():
        op.execute(f"""CREATE TABLE leaflab.{name} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(owner_id,id), {columns})""")
        op.execute(f"ALTER TABLE leaflab.{name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE leaflab.{name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY owner_scope ON leaflab.{name} USING
            (owner_id::text = current_setting('leaflab.owner_id', true))""")
    for name in ("profiles", "plants", "leaves", "measurements", "care_events"):
        op.execute(f"""CREATE TRIGGER stamp_update BEFORE UPDATE ON leaflab.{name}
            FOR EACH ROW EXECUTE FUNCTION leaflab.stamp_update()""")
    op.execute("CREATE UNIQUE INDEX profile_owner ON leaflab.profiles(owner_id)")
    op.execute("""CREATE UNIQUE INDEX measurement_effective ON leaflab.measurements
        (owner_id,leaf_id,observed_at) WHERE current AND NOT voided""")
    op.execute(
        "CREATE INDEX forecast_issued ON leaflab.forecasts(owner_id,leaf_id,issued_at DESC)"
    )
    op.execute(
        "CREATE INDEX forecast_target ON leaflab.forecasts(owner_id,leaf_id,target)"
    )
    op.execute(
        "CREATE INDEX event_date ON leaflab.care_events(owner_id,plant_id,starts_at)"
    )
    op.execute("""CREATE FUNCTION leaflab.immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Forecast evidence is immutable'; END $$""")
    for name in ("model_runs", "forecasts", "forecast_points", "forecast_scores"):
        op.execute(f"""CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON leaflab.{name}
            FOR EACH ROW EXECUTE FUNCTION leaflab.immutable()""")


def downgrade():
    raise RuntimeError(
        "Restore a verified pre-migration backup to roll back the initial schema."
    )
