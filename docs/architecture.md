# Architecture

```mermaid
flowchart LR
    Browser -->|HTTPS and WebSocket| Shiny
    Shiny -->|server-side user verification| Auth[Supabase Auth]
    Shiny --> Services
    Services --> Model[Deterministic Python model]
    Services -->|verified TLS and scoped transaction| DB[Supabase PostgreSQL]
```

The Shiny session owns its authentication tokens, draft state, and selections. The provider verifies user identity before the server constructs an owner context. Allowlisted UUIDs are configured by the operator. The service uses a bounded SQLAlchemy connection pool. Each transaction sets the UUID with a parameterized transaction-local setting. PostgreSQL forces row-level security, composite foreign keys protect cross-owner links, and every service query applies explicit owner scope. The runtime role has no ownership, bypass RLS, or delete grants. RLS protects against query mistakes inside the trusted application service.

Measurement revisions serialize on the owning leaf. A committed observation survives separate forecast and scoring transactions. Forecast issuance locks the leaf, snapshots current revisions, and atomically appends a model run, forecast, and points. Dashboard selection checks that its current forecast matches the effective observation revisions and lifecycle. Database triggers protect model history and scores from updates and deletes. Scenario controls call pure model code in memory.

Plants keep the scientific name entered by the owner and link to the read-only species catalog when a name is recognized. Custom names remain available. Comparisons match scientific names case-insensitively. Forecast snapshots store reference anchors and provenance separately from observed data. Historical archives retain their source and issuance precision.

## Decisions and scope gaps

- The Shiny session sends Plotly figures directly to locally served Plotly.js. This replaces shinywidgets after browser testing reproduced chart initialization errors when reactive views mounted or unmounted quickly.

- Python modules are organized as a compact monolith. There is no background worker or public data API.
- Browser refresh or reconnect can require sign-in. The app stores no browser token and has no offline capture.
- The operational measurement resolution is one sixteenth inch. Users can enter finer values retained at six decimal places.
- Care events are visible in History and on the optional chart overlay. Archived snapshots can be selected individually. Simultaneous prior-curve overlays and cross-species exploratory forecasts are omitted.
- The app supports same-time observation replacement, withdrawal, and emergence correction. Moving a measurement timestamp in the UI requires withdrawal and re-entry. The service supports an explicit revision ID for direct corrections.
- Forecast performance aggregates aligned next-measurement scores. Confirmed outcomes show issuance stage and lead time. Per-stage aggregate final scores remain open.
