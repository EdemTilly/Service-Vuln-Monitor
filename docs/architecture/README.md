# Architecture Diagrams

This folder contains the architecture diagrams for the Vulnerability Monitor project.

## C4 Diagrams

### Context Diagram

```mermaid
flowchart TD
    analyst["Solo SOC Analyst"]

    vuln_monitor["Vulnerability Monitor<br/>Scheduled vulnerability ingestion, matching, and alerting system"]

    nvd["NVD<br/>Public CVE API"]
    exploitdb["Exploit-DB<br/>Public exploit data"]
    fulldisclosure["Full Disclosure<br/>Mailing list archives"]

    smtp["SMTP Mail Server<br/>Sends alert emails"]

    analyst -->|"Maintains asset inventory<br/>Receives alerts"| vuln_monitor
    vuln_monitor -->|"Fetches CVE data"| nvd
    vuln_monitor -->|"Fetches exploit data"| exploitdb
    vuln_monitor -->|"Fetches disclosure messages"| fulldisclosure
    vuln_monitor -->|"Sends vulnerability alerts"| smtp
    smtp -->|"Delivers email alerts"| analyst
```

### Container Diagram

```mermaid
flowchart TD
    user["Solo SOC Analyst"]

    subgraph system["Vulnerability Monitor"]
        scraper["Scraper Service<br/>Python scheduled jobs<br/>Fetches vulnerability sources and stores findings"]
        worker["Alert Worker<br/>Python background worker<br/>Processes alert jobs and sends email notifications"]
        db[("PostgreSQL 16<br/>Stores assets, findings, matches, alert jobs, and attempts")]
        queue["Alert Queue<br/>PostgreSQL pending jobs<br/>Tracks pending and retryable alert work"]
    end

    ext["External Vulnerability Sources<br/>NVD, Exploit-DB, and Full Disclosure"]

    user -->|"Reviews findings and assets"| scraper
    scraper -->|"Reads and writes findings"| db
    scraper -->|"Creates alert jobs"| queue
    worker -->|"Consumes pending jobs"| queue
    worker -->|"Updates status and attempts"| db
    scraper -->|"Fetches vulnerability data"| ext
    worker -->|"Fetches vulnerability data"| ext
```

### Component Diagrams

```mermaid
flowchart TD
    subgraph worker["Alert Worker Service"]
        poller["Job Poller<br/>Selects pending and due alert jobs"]
        claim["Job Claimer<br/>Uses SELECT FOR UPDATE SKIP LOCKED"]
        smtp_sender["SMTP Sender<br/>Sends alert email"]
        attempt_recorder["Alert Attempt Recorder<br/>Records success or failure"]
        retry_scheduler["Retry Scheduler<br/>Applies exponential backoff"]
        dead_letter["Dead Letter Handler<br/>Marks exhausted jobs as dead"]
    end

    db["PostgreSQL"]
    smtp["SMTP Mail Server"]
    analyst["Solo SOC Analyst"]

    poller --> claim
    claim -->|"Claims pending jobs"| db
    claim --> smtp_sender
    smtp_sender --> smtp
    smtp --> analyst
    smtp_sender -->|"Success"| attempt_recorder
    smtp_sender -->|"Failure"| retry_scheduler
    retry_scheduler -->|"Attempts remaining"| attempt_recorder
    retry_scheduler -->|"Max attempts reached"| dead_letter
    attempt_recorder -->|"Writes alert_attempt<br/>Updates alert_job status"| db
    retry_scheduler -->|"Updates next_attempt_at"| db
    dead_letter -->|"Sets status = dead"| db
```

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

    db["PostgreSQL"]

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

```mermaid
flowchart TD
    subgraph scraper["Scraper Service"]
        scheduler["Scheduler<br/>Runs every SCRAPE_INTERVAL_HOURS"]
        lock["Advisory Lock Manager<br/>Uses pg_try_advisory_lock"]
        nvd_client["NVD Source Client<br/>Fetches CVE data from NVD API"]
        exploitdb_client["Exploit-DB Source Client<br/>Fetches CSV or HTML exploit data"]
        fd_client["Full Disclosure Source Client<br/>Fetches mailing list archive messages"]
        raw_repo["Raw Finding Repository<br/>Upserts source + external_id records"]
        normalizer["Normalizer<br/>Converts source-specific payloads<br/>into internal finding schema"]
        matcher["Matcher<br/>Compares findings against asset inventory<br/>using structured-first matching"]
        alert_creator["Alert Job Creator<br/>Creates jobs for high and medium confidence matches"]
        run_recorder["Scrape Run Recorder<br/>Records succeeded, failed, or skipped runs"]
    end

    db["PostgreSQL"]
    nvd["NVD API"]
    exploitdb["Exploit-DB"]
    fulldisclosure["Full Disclosure"]

    scheduler --> lock
    lock -->|"If acquired"| nvd_client
    lock -->|"If acquired"| exploitdb_client
    lock -->|"If acquired"| fd_client
    lock -->|"If not acquired"| run_recorder
    nvd_client -->|"Raw source records"| raw_repo
    exploitdb_client -->|"Raw source records"| raw_repo
    fd_client -->|"Raw source records"| raw_repo
    raw_repo --> normalizer
    normalizer --> matcher
    matcher --> alert_creator
    nvd_client --> nvd
    exploitdb_client --> exploitdb
    fd_client --> fulldisclosure
    raw_repo --> db
    normalizer --> db
    matcher --> db
    alert_creator --> db
    run_recorder --> db
```

- [Alert-Component.md](Alert-Component.md)
- [Migration-Component.md](Migration-Component.md)
- [Scraper-Component.md](Scraper-Component.md)
