# LeafLab engineering instructions

Use Python 3.12 and PostgreSQL. Keep model functions pure. Keep owner identity verification at the Shiny boundary and pass a verified Owner into application services. Use explicit owner predicates and transaction-local RLS context. Never mutate forecast evidence in place. Follow existing migrations for schema changes.

Run Ruff, the unit suite, and relevant isolated PostgreSQL and browser tests before submitting changes. Keep credentials, owner observations, private exports, screenshots with private data, and the original product specification out of Git. Use generic synthetic fixtures. Do not provision paid services or import owner data into production without authorization.
