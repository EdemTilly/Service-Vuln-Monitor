# C4 Container Diagram

This file is a GitHub-compatible preview of the container architecture.

The canonical source template remains at [docs/architecture/c4-container.mmd](c4-container.mmd).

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
