# Reddit beta launch

The beta uses the existing journal, owner-scoped PostgreSQL records and private photo bucket. Existing allowlisted owners keep access. The default deployment keeps registration closed.

## Configure and verify

1. Rotate any deployment credentials previously disclosed. Keep migration credentials and Supabase secret keys out of Posit runtime settings.
2. Configure real SMTP in Supabase Auth, verify the sender and test delivery to an address outside the Supabase team. Keep email confirmation on. In the confirmation and password recovery templates, include the code as `{{ .Token }}` and direct people back to LeafLab to enter it. A code alone is enough for the app's flow. Keep OTP expiration at an hour or less, and keep Supabase Auth rate limits enabled.
3. Configure Cloudflare Turnstile for the actual Posit hostname. Store its secret in Supabase Auth bot protection and its public site key in Posit as `LEAFLAB_CAPTCHA_SITE_KEY`. Verify real signup and password recovery with CAPTCHA enabled. Check email delivery and copy-paste of a code on a physical phone.
4. Supply the monitored deletion/privacy mailbox in `LEAFLAB_PRIVACY_CONTACT`. Review the in-app collection and research disclosures and test the erasure procedure using a disposable account. Document who can access extracts and where backups expire.
5. Use a preflight deployment with `LEAFLAB_BETA_ENABLED=1`, `LEAFLAB_BETA_SIGNUP=0` and a verified allowlisted tester to test sign-in and recovery. Verify that separate identities cannot access each other's journals, files or exports. Confirm test accounts and data are clean before posting.
6. Apply the release migration and set `LEAFLAB_BETA_CAPACITY=20`. Enable Supabase signup and set `LEAFLAB_BETA_SIGNUP=1` only for the planned enrollment window. Each completed confirmation claims a place on first authenticated app access. The cap applies to journal access, and the backend can still hold verified Auth identities waiting for space. Pause enrollment using both the app flag and Supabase signup setting. Leave `LEAFLAB_BETA_ENABLED=1` so admitted growers can continue signing in. Watch Posit usage, Supabase storage, and delivery limits after the post.

## Data and operations

- Journal data and photos remain private. **Settings → Contribute to growth research** records a versioned choice. Opt-in is off by default. Withdrawal excludes the grower from future exports. Remove withdrawn records from working datasets before new runs. Keep published model versions and their dataset cutoff documented.
- To export scoped model data, run `python -m scripts.export_research /secure/path/growth.json` with the privileged migration DSN and a privately held `LEAFLAB_RESEARCH_EXPORT_KEY` of at least 32 bytes. Use the same key within a research dataset series to group repeated growers and leaves. The export excludes raw IDs, emails, absolute timestamps, photos, captions, forecast outputs and notes. Unrecognized species are excluded until classified in the catalog. Never publish raw research exports or the key in GitHub.
- After verifying an erasure request, use `python -m scripts.purge_beta_owner OWNER_UUID` to dry-run. To remove records, pass `--confirm-owner OWNER_UUID` and supply operator-only `SUPABASE_SECRET_KEY`, `SUPABASE_URL` and `MIGRATION_DATABASE_URL`. This suspends the user, removes their photo objects, deletes their Auth account and removes database rows. Verify journal and storage cleanup, remove retained extracts where applicable, and document backup expiration. Never run this on an identity based on an unverified email request.
- Ask testers to follow one leaf from emergence to stable length, using blade base to tip and consistent units. In Log, confirm the final length when expansion stops. Keep incomplete leaves separate from confirmed outcomes. Evaluate new model versions with whole growers held out and retain the existing forecast baseline during collection.

## Draft recruitment copy

I'm looking for a small group of Anthurium growers to test LeafLab, a private plant journal for tracking how individual leaves grow. If you have a newly emerging leaf, I'd love for you to measure it from emergence until its length stabilizes. The app supports photos and forecasts. Sharing structured measurements for model improvement is optional and can be changed in Settings. Comment with the species you're growing if you'd like to try the beta.
