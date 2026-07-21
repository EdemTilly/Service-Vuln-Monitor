# 0001 — Use PostgreSQL as the state store and durable alert queue

## Status

`proposed`

## Context

The primary user is a solo SOC analyst who needs timely, relevant vulnerability alerts without manually checking NVD, Exploit-DB, and disclosure mailing lists several times per day. The forced choice is whether the vulnerability monitor should use a simple scheduled scraper with PostgreSQL-backed state, add a separate queue/search stack early, or send alerts directly during scraping. The approved scope requires persistent state, three deployable units, about 6 scrape cycles per day, 3-5 public sources, 30-50 versioned assets, and reliable SMTP-only alerting. The main force is reliability: duplicate alerts, SMTP failures, parser failures, and asset-version mismatches must be visible and recoverable instead of hidden inside one scrape run.

## Decision

> We will use PostgreSQL as the durable state store for assets, raw findings, normalized findings, match results, and SMTP alert jobs.

The v1 architecture will use a hybrid model: a scheduled scraper collects and matches vulnerabilities, then writes pending alert jobs to PostgreSQL; a separate SMTP alert worker claims those jobs, sends email, records attempts, and retries failed deliveries. We will not include Elasticsearch, webhooks, Redis, RabbitMQ, or Kafka in v1.

## Consequences

**Positive:**
- PostgreSQL unique constraints can prevent duplicate findings, duplicate asset matches, and duplicate alert emails.
- SMTP delivery becomes recoverable because failed sends remain as durable alert jobs with retry state instead of being lost inside a scraper process.
- The system stays small enough for one person to build and operate while still meeting the required deployable units: scraper service, alert worker, and migration job.
- Raw findings can be retained before normalization, so parser failures or source schema changes can be debugged and reprocessed.

**Negative:**
- PostgreSQL now carries both application state and queue-like behavior, so row locking, retry state, and indexes must be designed carefully.
- This choice delays a dedicated search engine; fuzzy matching must initially rely on structured identifiers, aliases, and PostgreSQL text/trigram search.
- The alert worker adds another running service to monitor, even though it avoids the larger cost of a separate message broker.

**Neutral:**
- The first version favors scheduled polling over near-real-time ingestion. That fits the current 6-cycle-per-day profile but can be revisited if source count or alert urgency increases.
- Elasticsearch or OpenSearch remains a future option for analyst search and large historical corpora, but it is not part of the initial reliability boundary.

## Considered options

### Option A — Pure scheduled batch job
- **What it is:** One scheduled scraper fetches public vulnerability sources, normalizes findings, matches assets, and sends SMTP email inline during the same run.
- **Why rejected:** This is the simplest design, but it makes SMTP delivery failure a direct scraper failure. If email sending fails halfway through a run, the system needs awkward `alerted=false` recovery logic and is more likely to resend duplicates or leave relevant matches unalerted.

### Option B — Dedicated broker and worker system
- **What it is:** Scraper, matcher, and alert services communicate through Redis, RabbitMQ, Kafka, or a similar queue, with PostgreSQL used only for persistent records.
- **Why rejected:** A dedicated broker is a reasonable future direction, but it is too much operational surface for the approved v1 load of 30-50 assets and about 6 scrape cycles per day. It would add infrastructure, deployment, and monitoring work before the product has proven that PostgreSQL queue semantics are insufficient.

### Option C — Elasticsearch-first matching
- **What it is:** Scraped vulnerability text and asset inventory are indexed in Elasticsearch or OpenSearch so matching can rely primarily on search queries and fuzzy text matching.
- **Why rejected:** Search indexing is useful for large corpora and analyst exploration, but it is not the right first matching boundary. v1 should prefer structured identifiers such as CPE, PURL, vendor/product aliases, and explicit version checks, with PostgreSQL text search as a fallback for messy sources.

## Team considerations

- **Solo-pilot scale (today):** As the only builder and operator, I need one durable system of record that is easy to run locally and reason about during failures. Using PostgreSQL for both state and alert jobs avoids adding a broker or search cluster before the core scraper, matcher, and SMTP retry path are working.
- **Future-team scale (5 people, 18 months):** The first seam I would want a future team to own separately is alert delivery. Keeping alert jobs in a clear database table gives a future alerting owner a stable contract without forcing them to coordinate deeply with scraper-source changes.
- **DORA archetype target:** This service targets a medium-to-high performer profile: small, frequent changes should be deployable without losing alert state or breaking recovery. PostgreSQL-backed migrations, dedupe constraints, and durable alert jobs support lower change failure risk and faster recovery when SMTP or parsing fails.
- **Future TT team type:** A future team owning this service would be stream-aligned because it owns the end-to-end vulnerability-monitoring flow for SOC users. If the organization grows, the alert worker or database platform could become platform-team concerns, but the initial service boundary should remain understandable to a stream-aligned product team.

## Integration seam (W3 -> W4 / W5 pre-vision)

- **Constrains W4 IaC how?** W4 infrastructure must provision PostgreSQL as a first-class dependency with persistent storage, backups, secrets for database credentials, and network access from both the scraper service and SMTP alert worker.
- **Constrains W5 pipeline how?** W5 CI/CD must run database migrations before deploying scraper or alert-worker code, and deployment checks should include a smoke test that verifies alert-job enqueueing and worker claiming still work after schema changes.

---

<!--
PRE-COMMIT CHECKLIST (Thu lab Part A):

- [x] Status field set (`proposed` for first commit; `accepted` after lab)
- [x] Context names a CONCRETE user/stakeholder (a role, not "the user")
- [x] Context shows HOW the decision serves that user (W3 Outcome 7)
- [x] Decision names a single chosen option (no hedging)
- [x] Consequences >= 3 bullets covering positive + negative
- [x] Considered options >= 2 with what-it-is + why-rejected per option
- [x] Team considerations names ALL FOUR beats — solo-pilot scale,
       future-team scale (Outcome 1 dual-frame), DORA archetype, TT team
       type (Outcome 8 orthogonality) — none collapsed
- [x] Integration seam names AT LEAST ONE constraint — either W4 IaC OR W5
       pipeline (Outcome 5: one is required; naming both supports
       Peer Review 1 Exemplary)
- [x] File renamed from `0001-decision.md` to a decision-specific slug
       (e.g., `0001-managed-postgres.md`)
-->
