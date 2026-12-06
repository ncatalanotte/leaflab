from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from .auth import Owner


def engine_for(url):
    return create_engine(
        make_url(url).set(drivername="postgresql+psycopg"),
        pool_size=3,
        max_overflow=0,
        pool_timeout=5,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


@contextmanager
def transaction(engine, owner: Owner, snapshot=False):
    with engine.connect() as conn:
        if snapshot:
            conn = conn.execution_options(isolation_level="REPEATABLE READ")
        with conn.begin():
            conn.execute(
                text(
                    "SELECT set_config('leaflab.owner_id', :identity, true), "
                    "set_config('TimeZone', 'UTC', true), "
                    "set_config('extra_float_digits', '3', true)"
                ),
                {"identity": str(owner.id)},
            )
            yield conn


def rows(conn, sql, **params):
    return [dict(row) for row in conn.execute(text(sql), params).mappings()]


def one(conn, sql, **params):
    result = rows(conn, sql, **params)
    return result[0] if result else None


def insert(conn, table, **values):
    columns = ", ".join(values)
    placeholders = ", ".join(
        f"CAST(:{key} AS jsonb)"
        if key
        in {"snapshot", "diagnostics", "attributes", "blade_trace", "outline_override"}
        else f":{key}"
        for key in values
    )
    return one(
        conn,
        f"INSERT INTO leaflab.{table} ({columns}) VALUES ({placeholders}) RETURNING *",
        **values,
    )
