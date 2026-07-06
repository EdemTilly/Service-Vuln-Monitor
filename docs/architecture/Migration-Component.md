# Migration Runner Component

```mermaid
flowchart TD
    subgraph migration["Migration Runner"]
        startup["Startup Entry Point"]

        migration_loader["Migration File Loader<br/>Reads SQL files from src/db/migrations"]

        sorter["Migration Sorter<br/>Applies files in lexicographic order"]

        tracker["Schema Migration Tracker<br/>Checks schema_migrations table"]

        executor["SQL Executor<br/>Applies pending migrations"]

        error_handler["Migration Error Handler<br/>Writes failing statement and exits non-zero"]
    end

    db[("PostgreSQL")]

    startup --> migration_loader
    migration_loader --> sorter
    sorter --> tracker
    tracker -->|"Already applied"| startup
    tracker -->|"Pending migration"| executor

    executor -->|"Apply SQL"| db
    tracker -->|"Read applied migrations"| db
    executor -->|"Record applied filename"| db

    executor -->|"On SQL error"| error_handler
```
