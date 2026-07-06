# Scraper Service Component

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

    db[("PostgreSQL")]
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
