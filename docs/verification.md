# Verification and release status

Local verification used Python 3.12 and isolated PostgreSQL 16, with Chromium and WebKit. Browser tests use synthetic records and loopback-only test authentication. The separate owner fixture was loaded locally for regression replay. It is outside the source checkout. The final clean-environment run passed 35 tests. Ruff and Gitleaks reported no findings.

## Reproduce

Configure an isolated database and a loopback-only environment using the values in [the CI job](../.github/workflows/ci.yml). Test passwords and owner UUIDs in that job are public test fixtures.

```bash
alembic upgrade head
alembic upgrade head
python -m scripts.provision_runtime
python -m scripts.verify_deployment
ruff check .
ruff format --check .
playwright install chromium webkit
shiny run --host 127.0.0.1 --port 8000 app.py
```

In a second terminal with the test variables set, run `pytest --browser chromium --browser webkit`. The tests fail on execution errors. They skip database and browser tests if their isolated URLs are absent. Run `gitleaks dir --redact .` against the source checkout.

## Acceptance coverage

| ID | Local status |
|---|---|
| A01 | Python install, PostgreSQL 16 migrations twice, restricted role, Shiny startup and explicit synthetic import verified. Docker is unavailable on the execution host. |
| A02 | Loopback sign-in gate, HTTP 401 when replaying a download URL after logout, and production rejection of test auth verified. Hosted unauthenticated smoke is pending. |
| A03 | Two identities, cross-owner read/update/link/export and pool context cleanup verified against PostgreSQL. |
| A04 | Browser plant, leaf and observation workflow verified. The local PostgreSQL restart verified data durability. |
| A05 | Duplicate request, same-time revision and immutable archive verified; concurrent writes preserve all effective rows. |
| A06 | Private import replay verified twice. The second import inserted zero records. |
| A07 | Private historical replay passed at the specified tolerance. |
| A08 | Private baseline endpoints verified; scenario interactions performed no writes in either browser. |
| A09 | Both archived manual snapshots and a separate automated issuance verified against private replay. |
| A10 | Grid, next target, plateau, monotonicity, velocity integral and horizon covered by parameterized tests. |
| A11 | Tested scenario chart selection, reset, unchanged official headline and identical exports before and after exploration. |
| A12 | Verified exact-target error and early time alignment against the stored archived curve. Legacy issuance ordering remains unverified and excluded from aggregates. |
| A13 | Revision evidence and forecast idempotency verified; legacy and retrospective rows are excluded from automatic scoring. |
| A14 | Missing reference, decreases, and zero-length interval covered. |
| A15 | Stable and hardening transitions tested separately. Reference selection excludes the stressed summary fixture. |
| A16 | Forecast failure injected after observation commit, then retried without duplicates. A live local PostgreSQL stop left the browser draft intact; restart, retry, and sign-in from a new session verified the saved observation. |
| A17 | Browser workflow at 390×844 and 1440px tested in Chromium and WebKit. Physical iPhone Safari and home-screen launch are pending. |
| A18 | Browser JSON owner scoping, CSV formula escaping, and fresh database logical restore verified. |
| A19 | Local lint, tests and secret scan executed. Workflow is included; GitHub Actions execution requires GitHub write access. |
| A20 | Blocked on authenticated infrastructure access, production secrets, and hosted smoke checks. |

## Cloud status

The existing public repository cloned successfully. The connector reported repository push rights, but its initialization write returned HTTP 403. No Git HTTPS credential was available locally. Supabase Auth responded with an authentication requirement and Posit Connect Cloud responded over HTTPS. Those checks establish public service reachability. Account permissions, runtime database TLS, owner Auth, production variables and the deployed URL remain unverified.

Rotate the previously disclosed Posit client secret, Supabase database password and Supabase management token. Use an existing authenticated GitHub credential with permission to write contents and workflows, and supply the rotated service credentials through secure configuration. See [Deployment](deployment.md) for environment variables and operator checks.
