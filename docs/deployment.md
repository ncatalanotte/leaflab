# Deployment

Use the existing Supabase project and the existing Posit Connect Cloud account. Check the active account plan, quota, and sharing settings in the provider dashboards before publishing. Free Connect Cloud serves a publicly reachable URL. Supabase owner authentication protects the journal itself. Confirm the account is within its allowance and avoid paid upgrades. [Connect Cloud plans](https://docs.posit.co/connect-cloud/user/account/plans.html) · [Connect Cloud usage](https://docs.posit.co/connect-cloud/user/usage.html)

## Supabase

1. Rotate the database password and any previously disclosed management token. Inject `MIGRATION_DATABASE_URL` and `LEAFLAB_RUNTIME_PASSWORD` in a secure operator environment. The migration URI should use verified TLS with `sslmode=verify-full` and the correct `sslrootcert` trust configuration. Confirm the host and port from the project's Connect panel. [Connection modes](https://supabase.com/docs/guides/database/connecting-to-postgres)
2. Keep the private `leaflab` schema out of Supabase Data API exposure. Apply `alembic upgrade head` twice and run `python -m scripts.provision_runtime`. A new role requires a unique password. Use `--rotate` intentionally for an existing role.
3. Configure `DATABASE_URL` for the runtime role, never the migration role. The session-pooler username typically includes the project reference suffix. If the runtime role cannot authenticate through the session pooler, verify the role through the direct endpoint from an IPv6-capable network before selecting a route for Connect. Use a CA path available on the runtime or libpq system roots where supported, and verify hostname and trust against the intended certificate.
4. Create and verify the owner Auth user in the existing project, disable open signups, and record the owner's UUID. Run `python -m scripts.verify_deployment` with production runtime variables.

## Posit

1. In the existing account, authorize the GitHub App for the existing repository. Select Shiny, `main`, and primary file `app.py` with Python 3.12. Turn off auto-publish for the first release. Use GitHub-backed publishing or the supported browser/CLI flow. For CLI access rotate any disclosed client secret, use secure injection, and deploy from a clean tracked-source bundle. [Posit Shiny deployment](https://docs.posit.co/connect-cloud/how-to/python/shiny-python.html)
2. Set content Variables for `APP_ENV=production`, `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `LEAFLAB_ALLOWED_USER_IDS`, and optionally `DEFAULT_TIMEZONE`. Keep migration credentials and test authentication out of hosted content. [GitHub publishing and Variables](https://docs.posit.co/connect-cloud/user/publish/github.html)
3. Open the actual HTTPS URL. Sign in, write an isolated smoke measurement, refresh, log out, confirm that protected views and downloads are unavailable, redeploy, then sign in and verify the observation remains. Verify access on iPhone Safari and from the home-screen shortcut.
4. Record URL privately with the revision, migration version, plan and observed results. Import private data only after explicit owner authorization and a passing smoke test.
