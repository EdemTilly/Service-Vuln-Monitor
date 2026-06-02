# 0001 — (Using Postgres on docker)

## Status 
Approved

`proposed`

<!-- Lifecycle: proposed → accepted (after Thu lab) → deprecated/superseded (later weeks if revisited). Mon-deliverable: keep `proposed`. -->

## Context
The primary user is a security analyst or security engineer monitoring public sources for threats relevant to their organisation. The problem is that running SQLite in dev and PostgreSQL in prod introduces dialect differences that can cause silent failures at deployment — queries that pass locally break in prod, directly hurting deployment frequency. The approved scope requires three deployable services (scraper, alert dispatcher, migration job) matching against 30–50 versioned assets, with state persisted across scrape cycles. Between the three options — an ORM abstraction layer, versioned migration scripts, or a single database everywhere — Docker with PostgreSQL in both environments is the lowest-friction choice: it adds one setup step upfront and eliminates the dialect problem entirely.



## Decision
I will use PostgreSQL via Docker in both dev and prod




## Consequences

**Positive:**
- **Eliminates silent deployment failures** — queries and schema behavior are identical between dev and prod, reducing the risk of discovering dialect-specific bugs post-deployment.
- **Accelerates deployment cycles** — confidence in local testing increases; you can iterate faster knowing dev accurately mirrors prod constraints.
- **Easier production debugging** — when issues arise in prod, you can reproduce them locally with the same database system, reducing mean-time-to-resolution.

**Negative:**
- **Docker dependency and setup friction** — every developer (or just you, in this case) must have Docker running; it's an extra upfront setup step and adds memory/CPU overhead compared to SQLite.
- **Slower local development** — PostgreSQL container startup and network overhead make dev feedback loops slightly slower than a lightweight SQLite file-based approach, especially for small test datasets.
- **Resource consumption** — PostgreSQL container + application will use more RAM/CPU locally than SQLite, which matters on resource-constrained machines.

**Neutral:**
- **Database administration burden shifts** — you now manage a running database instance (startup, logs, disk space) instead of a single `.db` file; this requires PostgreSQL operational familiarity.
- **Migration tooling becomes explicit** — schema changes must go through formal migration scripts rather than direct `.sql` edits, which enforces discipline but adds process overhead.
- **Network-based architecture** — database communication is now over localhost:5432 instead of file I/O; this is more realistic for prod but adds network debugging complexity if Docker networking issues arise.art A: ≥ 3 bullets, mix of positive + negative + neutral.

## Considered options
I initially considered SQllite 