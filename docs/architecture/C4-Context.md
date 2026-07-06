# C4 Diagrams: Vulnerability Monitor

## Level 1: System Context Diagram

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
