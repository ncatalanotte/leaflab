# LeafLab

LeafLab is a private Anthurium growth journal. It tracks lengths and care events for individual leaves, projects the next scheduled measurement and eventual blade length, and archives the observations and model inputs used to issue each forecast.

## Local setup

Use Python 3.12, PostgreSQL, and an authorized Supabase Auth account for ordinary use. Docker Compose can supply a local PostgreSQL database.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
docker compose up -d db
alembic upgrade head
python -m scripts.provision_runtime
shiny run --host 127.0.0.1 --port 8000 app.py
```

Before starting Compose, add a local-only `LEAFLAB_LOCAL_ADMIN_PASSWORD` to the ignored environment file. Before migrating, set `MIGRATION_DATABASE_URL` for `leaflab_admin` and the local `leaflab` database. Generate a separate `LEAFLAB_RUNTIME_PASSWORD` and configure `DATABASE_URL` for `leaflab_runtime`. URI-encode credentials. Set the Supabase Auth URL, publishable key and allowlisted owner UUID before starting Shiny. For `docker compose up --build app`, set `LEAFLAB_COMPOSE_DATABASE_URL` to the same runtime connection with hostname `db`.

The test-only login is programmatically disabled unless `APP_ENV=test` and the WebSocket peer is loopback. See [verification](docs/verification.md) for test variables and commands. The synthetic data can be imported explicitly into an isolated database.

```bash
python -m scripts.import_seed fixtures/synthetic/collection.json --owner "$OWNER_UUID"
python -m scripts.import_seed fixtures/synthetic/collection.json --owner "$OWNER_UUID" --apply
```

Create a plant in **Collection**, start a leaf, then save a length in **Log**. **Dashboard** shows the current trajectory and lets you inspect archived forecasts or explore alternatives. **History** shows care events and forecast outcomes. **Settings** contains exports and the preferred measurement time.

## Repository map

- `app.py`, `www/` and `leaflab/presentation.py` contain the Shiny interface and charts.
- `leaflab/` contains authentication, database access, domain rules, services, and forecasting.
- `migrations/` and `scripts/` contain schema, role, verification, import, and recovery tools.
- `fixtures/`, `tests/`, and `.github/workflows/` contain synthetic data and quality checks.
- [Architecture](docs/architecture.md), [Modeling](docs/modeling.md), [Deployment](docs/deployment.md), [Operations](docs/operations.md), and [Verification](docs/verification.md) describe how to operate and validate the app.
