"""Create or rotate the dedicated login role in the selected database."""

import argparse
import os

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from sqlalchemy.engine import make_url

load_dotenv()
parser = argparse.ArgumentParser()
parser.add_argument("--rotate", action="store_true")
args = parser.parse_args()
url = make_url(os.environ["MIGRATION_DATABASE_URL"]).set(drivername="postgresql")
password = os.environ["LEAFLAB_RUNTIME_PASSWORD"]
if len(password) < 20:
    raise SystemExit("Use a unique runtime password of at least 20 characters")
with psycopg.connect(url.render_as_string(hide_password=False)) as conn:
    with conn.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='leaflab_runtime'")
        exists = cursor.fetchone()
        if not exists or args.rotate:
            verb = sql.SQL("ALTER") if exists else sql.SQL("CREATE")
            cursor.execute(
                verb
                + sql.SQL(
                    " ROLE leaflab_runtime WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS PASSWORD {}"
                ).format(sql.Literal(password))
            )
        cursor.execute("GRANT USAGE ON SCHEMA leaflab TO leaflab_runtime")
        cursor.execute(
            "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA leaflab TO leaflab_runtime"
        )
        cursor.execute(
            "GRANT UPDATE ON leaflab.profiles, leaflab.plants, leaflab.leaves TO leaflab_runtime"
        )
        cursor.execute(
            "REVOKE SELECT, INSERT ON leaflab.beta_members FROM leaflab_runtime"
        )
        cursor.execute(
            "GRANT EXECUTE ON FUNCTION leaflab.admit_beta(uuid, boolean, integer) TO leaflab_runtime"
        )
        cursor.execute(
            "REVOKE INSERT ON leaflab.species_benchmarks FROM leaflab_runtime"
        )
        cursor.execute(
            "GRANT UPDATE(diameter_cm,depth_cm) ON leaflab.pots TO leaflab_runtime"
        )
        cursor.execute("REVOKE INSERT ON leaflab.species FROM leaflab_runtime")
        cursor.execute(
            "GRANT UPDATE (stage,separated_on,rooted_on,first_leaf_on,resulting_plant_id) ON leaflab.propagation TO leaflab_runtime"
        )
        cursor.execute(
            "GRANT EXECUTE ON FUNCTION leaflab.withdraw_field(uuid), leaflab.field_results(text,text,text) TO leaflab_runtime"
        )
        cursor.execute(
            "GRANT UPDATE(current) ON leaflab.measurements TO leaflab_runtime"
        )
print("Runtime role grants applied.")
