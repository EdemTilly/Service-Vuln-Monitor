flowchart TD
    analyst["Solo SOC Analyst"]

    subgraph system["Vulnerability Monitor"]
        migration["Migration Runner<br/>Python process<br/>Applies SQL migrations before services start"]

        scraper["Scraper<br/>Python scheduled service<br/>Fetches vulnerability data, normalises findings,<br/>matches against assets, creates alert jobs"]

        worker["Alert Worker<br/>Python background worker<br/>Claims pending jobs and sends SMTP alerts"]

        db[("PostgreSQL Database<br/>Stores assets, raw findings, normalised findings,<br/>matches, alert jobs, attempts, scrape runs")]
    end

    nvd["NVD REST API"]
    exploitdb["Exploit-DB CSV / HTML"]
    fulldisclosure["Full Disclosure Archives"]
    smtp["SMTP Mail Server"]

    analyst -->|"Maintains asset records<br/>Reviews received alerts"| db

    migration -->|"Creates and updates schema"| db

    scraper -->|"Reads assets<br/>Writes raw findings, normalised findings,<br/>matches, scrape runs, alert jobs"| db

    worker -->|"Claims pending jobs<br/>Writes attempts and delivery status"| db

    scraper -->|"Fetches CVEs"| nvd
    scraper -->|"Fetches exploits"| exploitdb
    scraper -->|"Fetches mailing list disclosures"| fulldisclosure

    worker -->|"Sends email alerts"| smtp
    smtp -->|"Delivers alerts"| analyst
