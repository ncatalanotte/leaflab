import os

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

load_dotenv()
url = make_url(os.environ["MIGRATION_DATABASE_URL"]).set(
    drivername="postgresql+psycopg"
)
with create_engine(url, hide_parameters=True).connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
