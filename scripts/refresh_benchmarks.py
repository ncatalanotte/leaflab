"""Publish a cross-grower aggregate snapshot after checking current research consent."""

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from leaflab.beta import CONSENT_VERSION

AGGREGATE = text("""
    WITH latest AS (
        SELECT DISTINCT ON (owner_id) owner_id, version, opted_in
        FROM leaflab.research_choices ORDER BY owner_id, created_at DESC, id DESC
    ), per_grower AS (
        SELECT species.scientific_name AS species, p.owner_id, count(*) AS leaves,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY l.final) AS final,
               count(l.width) AS width_leaves,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY l.width) AS width
        FROM latest c JOIN leaflab.plants p ON p.owner_id=c.owner_id
        JOIN leaflab.species species ON lower(species.scientific_name)=lower(p.species)
        JOIN leaflab.leaves l ON l.owner_id=p.owner_id AND l.plant_id=p.id
        WHERE c.opted_in AND c.version=:version AND l.status IN ('length_stable','hardened')
          AND l.emergence IS NOT NULL AND l.stable_at >= l.emergence AND l.final IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM leaflab.measurements damage
          WHERE damage.owner_id=l.owner_id AND damage.leaf_id=l.id
            AND damage.current AND NOT damage.voided AND damage.blade_state='tip broken'
            AND (l.stable_at IS NULL OR damage.observed_at <= l.stable_at)
      )
          AND EXISTS (
              SELECT 1 FROM leaflab.measurements m
              WHERE m.owner_id=l.owner_id AND m.leaf_id=l.id AND m.current AND NOT m.voided
              GROUP BY m.leaf_id HAVING count(*) >= 3
          )
        GROUP BY species.scientific_name,p.owner_id
    )
    INSERT INTO leaflab.species_benchmarks
      (species, leaves, growers, p25, median, p75, refreshed_at,
       width_growers, width_leaves, width_p25, width_median, width_p75)
    SELECT species, sum(leaves), count(*),
           percentile_cont(0.25) WITHIN GROUP (ORDER BY final),
           percentile_cont(0.5) WITHIN GROUP (ORDER BY final),
           percentile_cont(0.75) WITHIN GROUP (ORDER BY final), now(),
           CASE WHEN count(width) >= 10 THEN count(width) END,
           CASE WHEN count(width) >= 10 THEN sum(width_leaves) END,
           CASE WHEN count(width) >= 10 THEN percentile_cont(.25) WITHIN GROUP (ORDER BY width) END,
           CASE WHEN count(width) >= 10 THEN percentile_cont(.50) WITHIN GROUP (ORDER BY width) END,
           CASE WHEN count(width) >= 10 THEN percentile_cont(.75) WITHIN GROUP (ORDER BY width) END
    FROM per_grower GROUP BY species HAVING count(*) >= 10
""")


def refresh(conn):
    conn.execute(text("SELECT pg_advisory_xact_lock(754029614)"))
    conn.execute(text("DELETE FROM leaflab.species_benchmarks"))
    return conn.execute(AGGREGATE, {"version": CONSENT_VERSION}).rowcount


if __name__ == "__main__":
    load_dotenv()
    url = make_url(os.environ["MIGRATION_DATABASE_URL"]).set(
        drivername="postgresql+psycopg"
    )
    with create_engine(url, hide_parameters=True).begin() as connection:
        published = refresh(connection)
    print(f"Published benchmarks for {published} species.")
