# Alert Worker Component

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

    db[("PostgreSQL")]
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
