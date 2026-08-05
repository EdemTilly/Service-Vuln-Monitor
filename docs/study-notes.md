# Study Notes: Vulnerability Monitor Build

Running notes on the concepts behind each piece as we build it, in the order
we hit them. Cross-references tasks.md task numbers where relevant.

---

## 1. Why `owner_email` and `product` are `NOT NULL` on `assets` (Task 1.4)

**The idea:** push invariants into the database schema instead of only
checking them in application code.

If `owner_email` were nullable, then *every* piece of code that later reads
`assets.owner_email` (alert job creation, reporting, etc.) has to remember to
check for `NULL`. Forget it once, in one code path, and you silently drop an
asset from alerting with no error. Making the column `NOT NULL` means the
database itself refuses to let a broken row exist — the guarantee holds
everywhere, not just wherever a developer remembered to check.

Trade-off: this makes the *insert* path stricter (you can't add an asset
without an owner yet). That's the right trade here, but it's a design choice,
not a law of nature — sometimes nullable-with-checks is the better call.

**Further reading:**
- Postgres `NOT NULL` constraints: https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-NOT-NULL

---

## 2. Why fuzzy-match indexes (`pg_trgm`, trigram indexes) were deferred

We skipped adding `idx_assets_name_trgm` / `idx_assets_product_trgm` and the
full-text-search index on `normalized_findings.description` when creating
those tables, even though the original plan called for them at creation time.

**Reasoning:** those indexes only matter once the fuzzy-matching stage
(Task 7, Stage 3) actually runs `similarity()` queries against them. Adding
infrastructure before the code that uses it exists is a common trap — it's
untested, easy to forget *why* it's there, and might not even match what the
matcher ends up needing once it's built. Better to add it in the same
commit as the code that depends on it.

**Further reading:**
- `pg_trgm` trigram similarity extension: https://www.postgresql.org/docs/current/pgtrgm.html
- Postgres full-text search: https://www.postgresql.org/docs/current/textsearch.html

---

## 3. `raw_findings` — store first, interpret later (Task 1.4 / Requirement 2)

Every vulnerability record gets persisted **exactly as the source returned
it** before any parsing happens. Why this ordering, specifically:

- If the normalizer has a bug and mangles a CVSS score, `raw_payload` still
  has the untouched original — you can replay normalization after fixing the
  bug, instead of having lost the data.
- `payload_hash` (SHA-256 of canonical JSON) is a cheap "did this actually
  change?" check — avoids re-processing identical data on every scrape cycle.
- `first_seen_at` is set once and never touched again; `last_seen_at` updates
  on every repeat sighting. This distinction is what makes repeat scrapes
  **idempotent** (Property 2): scrape the same feed 5 times, you still get
  exactly 1 row per finding, but you can tell it's still active.

**Further reading:**
- Python `hashlib` (SHA-256 and friends): https://docs.python.org/3/library/hashlib.html
- Postgres `JSONB` type (what `raw_payload` is stored as): https://www.postgresql.org/docs/current/datatype-json.html

---

## 4. `schema_migrations` — the migration-tracking pattern (Task 1.5)

**Problem:** every service startup needs to apply whatever migrations
haven't run yet on *that* database, and skip the ones that have — without a
human tracking it by memory.

**Pattern:** one extra table, `schema_migrations(filename, applied_at)`.
Before running anything, the runner reads which filenames are already
recorded, diffs that against the `.sql` files on disk (sorted
lexicographically — this is *why* migration files are numbered `0001`,
`0002`, ... — sorting strings and sorting migration order have to agree),
and applies only what's missing.

**Failure semantics matter:** if migration `0004` fails halfway, the runner
must NOT continue on to `0005` — `0005` might assume tables `0004` was
supposed to create. Our `run_migrations()` handles this by wrapping each
file's statements + its `schema_migrations` insert in one transaction, and
stopping the loop entirely on the first `MigrationError`.

**Why raw `.sql` files instead of a framework like Alembic:** auditability —
you can read exactly what DDL will run with no ORM-generated-from-model-diff
magic in between. Trade-off: no auto-generated rollback scripts, judged
acceptable at this project's scale.

**Further reading:**
- Alembic (the migration framework we chose *not* to use, worth comparing
  against): https://alembic.sqlalchemy.org/en/latest/
- Postgres transactions (`BEGIN`/`COMMIT`/`ROLLBACK` — how one migration
  file's statements are grouped): https://www.postgresql.org/docs/current/tutorial-transactions.html

---

## 5. Property-based testing vs. example-based testing (Task 1.3, Property 15)

**Example-based test:** you think of a specific input and assert the
behavior for it. `test_smtp_port_invalid_range_too_low` is one — "what
happens when `SMTP_PORT=0`?" Useful, but only covers cases someone thought to
write down.

**Property-based test:** you state a *rule* that should hold across an
entire space of inputs, and a library (Hypothesis, here) generates many
different inputs to check it. Property 15's rule: *"for any combination of
invalid environment variables, the system names every one of them and
refuses to start."* Hypothesis then tries ~100 different combinations
(which variables are broken, and how) rather than the handful we'd think to
write by hand.

**Why we couldn't use `monkeypatch` for this:** `monkeypatch` only undoes its
changes *after* the whole test function returns — but Hypothesis calls the
test body many times *within* a single test function run (once per generated
example). So the test manually snapshots `os.environ`, mutates it per
example, and restores it in a `finally` block on every iteration.

**Shrinking:** when Hypothesis finds a failing case, it automatically
simplifies it to the smallest input that still fails — e.g., instead of
reporting a random 6-variable mutation, it'll narrow down to "fails when just
`SCRAPER_LOCK_ID='0'`."

**Further reading:**
- Hypothesis docs (what property-based testing is, and why): https://hypothesis.readthedocs.io/en/latest/
- pytest `monkeypatch` fixture: https://docs.pytest.org/en/stable/how-to/monkeypatch.html

---

## 6. Getting Docker actually reachable

Docker Desktop was installed **per-user**
(`AppData\Local\Programs\DockerDesktop\`), not machine-wide
(`C:\Program Files\Docker\`), so `docker` wasn't on PATH even with the daemon
running. Fixed by adding
`...\AppData\Local\Programs\DockerDesktop\resources\bin` to the **User**
PATH environment variable (persists in new terminals going forward).

Useful command for checking the daemon is actually alive vs. just installed:

```powershell
docker version --format '{{.Server.Version}}'
```

If that returns a version number, the daemon (not just the CLI) is running
and reachable.

**Further reading:**
- Docker Desktop documentation: https://docs.docker.com/desktop/
- `docker compose` CLI reference (used to bring up the local Postgres
  container): https://docs.docker.com/reference/cli/docker/compose/

---

## 7. Verifying the migration runner for real (Task 1.6, Property 16)

Manually running `run_migrations()` twice against the live container and
checking `schema_migrations` row count stayed at 6 confirmed idempotence —
but a one-off manual check isn't a test; it doesn't run again next time the
code changes. `tests/integration/test_migrations.py` turns that same check
into an automated test:

- `test_migrations_create_all_required_tables` — queries
  `information_schema.tables` and asserts all 9 required tables exist
  (Task 2 checkpoint requirement).
- `test_migrations_idempotent` — runs migrations, snapshots table names +
  `schema_migrations` row count, runs migrations again, asserts nothing
  changed (Property 16).

This is an **integration test**, not a unit test — it needs a live
PostgreSQL instance (`docker compose up -d postgres`), unlike everything in
`tests/unit/` which runs with no database at all.

**Further reading:**
- Postgres `information_schema` (what the tests query to check tables
  exist): https://www.postgresql.org/docs/current/information-schema.html
- pytest test organization / unit vs. integration conventions: https://docs.pytest.org/en/stable/

---

## 8. `UPSERT` and canonical-JSON hashing (Task 3.1, Property 2)

**`INSERT ... ON CONFLICT ... DO UPDATE`** is Postgres's "upsert": try to
insert a row; if it collides with an existing unique constraint (here,
`(source, external_id)`), update that row instead of erroring. The
`DO UPDATE SET` clause only lists the columns we want touched
(`raw_payload`, `payload_hash`, `last_seen_at`) — any column left out, like
`first_seen_at`, is simply never modified on a conflict. That's how "first
seen" survives being upserted a hundred times: the column has a default for
the insert path, and the update path never mentions it.

**Canonical JSON** means serializing a dict with `sort_keys=True` before
hashing it. Python dicts preserve insertion order, so
`json.dumps({"a": 1, "b": 2})` and `json.dumps({"b": 2, "a": 1})` produce
different strings — and therefore different SHA-256 hashes — for data that's
semantically identical. Sorting keys first makes the hash depend only on the
*content*, which is what we need: `payload_hash` is our fast way to check
"did this finding actually change since last time?" without doing a
field-by-field comparison.

**Design choice:** `upsert_raw_finding` recomputes `payload_hash` from
`raw_payload` itself rather than trusting a `payload_hash` the caller passed
in. A `SourceRecord` technically carries its own `payload_hash` field (set
by whichever source client produced it), but if a client ever computed that
hash wrong, trusting it would let a stored hash silently drift out of sync
with the stored payload. Recomputing at the storage boundary makes that
class of bug impossible.

`tests/integration/test_raw_findings.py` encodes **Property 2**: upserting
the same record 1–5 times (Hypothesis picks the count) always leaves exactly
one row, with `first_seen_at` frozen at its original value and
`last_seen_at` moved forward.

**Further reading:**
- Postgres `INSERT ... ON CONFLICT`: https://www.postgresql.org/docs/current/sql-insert.html#SQL-ON-CONFLICT
- Python `json.dumps` (see the `sort_keys` parameter): https://docs.python.org/3/library/json.html#json.dumps
- Hypothesis property-based testing quickstart: https://hypothesis.readthedocs.io/en/latest/quickstart.html

---

## 9. `NormalizedFinding` — a common shape for three different sources (Task 5.1)

NVD, Exploit-DB, and Full Disclosure each describe a vulnerability
differently — different field names, different levels of detail, different
formats. Everything downstream (matcher, alert jobs) should not need to know
which source a finding came from. `NormalizedFinding` is that common shape;
each source gets its own normalizer (Task 5.2/5.3) that maps its raw payload
onto these same fields.

Two type choices worth understanding:

- **`Literal["Critical", "High", ...]`** instead of plain `str` for
  `severity`: a type checker (or your editor) flags `severity="Crital"` as
  an error *before* the code runs, rather than only failing later at the
  database's `CHECK` constraint.
- **`Decimal` instead of `float`** for `cvss_score`: floats can't represent
  values like `7.5` exactly in binary, which causes surprising `!=`
  comparisons after a round-trip. `Decimal` stores the digits exactly.

**`to_json()`/`from_json()`** exist because neither `Decimal` nor `datetime`
serializes to JSON natively — `json.dumps` raises `TypeError` on them. Both
methods convert explicitly at the boundary (`Decimal` → `str` → `Decimal`,
`datetime` → ISO string → `datetime`) so a finding can be stored as JSONB and
reconstructed later with no data loss — this round-trip property is Property
4, tested once the source normalizers exist to produce real findings to
round-trip.

**Further reading:**
- Python `dataclasses` (including `frozen=True`, which makes instances
  immutable and hashable): https://docs.python.org/3/library/dataclasses.html
- `typing.Literal`: https://docs.python.org/3/library/typing.html#typing.Literal
- `decimal.Decimal`, and *why* floats are the wrong type for exact values
  like money or scores: https://docs.python.org/3/library/decimal.html
- `datetime.isoformat()` / `datetime.fromisoformat()`: https://docs.python.org/3/library/datetime.html#datetime.datetime.isoformat

---

## 10. The NVD client: pagination, incremental windows, and mocked HTTP tests (Task 4.2)

**Pagination** — NVD's CVE API returns one page per request (`resultsPerPage`
items) plus a `totalResults` count. The loop keeps requesting with an
increasing `startIndex` until `startIndex >= totalResults`. Driving the loop
off numbers the *server* reports, rather than a fixed page count we pick
ourselves, means it self-adjusts if the corpus size changes between runs.

**Incremental fetch by modification date, not publish date** — filtering by
"published since X" would miss a CVE that already existed but had its CVSS
score or description revised. Filtering by `modStartDate`/`modEndDate`
(NVD's "last modified" range) catches both new and updated records in one
pass — that's why `NvdClient` uses `lastModified`-style filtering rather
than `pubStartDate` alone.

**120-day windowing** — NVD rejects a `modStartDate`/`modEndDate` range
wider than 120 days. If the monitor has been down longer than that, one
request can't cover the whole gap, so `_date_windows()` splits
`[since, now]` into consecutive ≤120-day chunks and fetches each separately.

**Testing without hitting the real API** — `tests/unit/test_nvd_client.py`
uses the `responses` library to intercept calls made through `requests` and
return canned JSON instead. `@responses.activate` on a test function means
"during this test, no real HTTP request can escape — anything matching a
registered URL gets the mocked response; anything else raises." This is why
`responses` needing `requests` internally is what pulled `requests` into the
venv as a transitive dependency in the first place (the gap explained in
section 8's follow-up) — we've now made that dependency explicit in
`pyproject.toml` since we depend on `requests` directly too.

**Further reading:**
- `responses` library usage: https://github.com/getsentry/responses#responses
- NVD API 2.0 documentation (rate limits, date-range rules): https://nvd.nist.gov/developers/vulnerabilities
- `requests` library quickstart: https://requests.readthedocs.io/en/latest/user/quickstart/

---

## 11. The Exploit-DB client: one CSV, no pagination (Task 4.3)

Before writing this one, I fetched the real file
(`https://gitlab.com/exploit-database/exploitdb/-/raw/main/files_exploits.csv`)
to check its actual columns rather than guessing — the header row is:

```
id,file,description,date_published,author,type,platform,port,date_added,
date_updated,verified,codes,tags,aliases,screenshot_url,application_url,
source_url
```

`id` is the Exploit-DB numeric ID we need for `external_id`. Unlike NVD,
this is a single flat file — no `startIndex`/`totalResults` dance, just one
GET request.

**`csv.DictReader` + `io.StringIO`** — `csv.DictReader` turns each CSV row
into a dict keyed by the header names (so `row["id"]`, `row["description"]`,
etc. instead of positional indexing). It expects something *file-like* to
iterate over line by line, but `response.text` is just a plain string —
`io.StringIO` wraps a string so it can be read exactly like an open file,
without writing anything to disk first.

**Further reading:**
- `csv.DictReader`: https://docs.python.org/3/library/csv.html#csv.DictReader
- `io.StringIO`: https://docs.python.org/3/library/io.html#io.StringIO

---

## 12. The Full Disclosure client: verifying real markup, and deferring what we couldn't (Task 4.4)

Unlike NVD (a documented REST API) and Exploit-DB (a clean CSV), Full
Disclosure is just an email list — `seclists.org` is a third-party web
archive of it, with no API. This client had to be built around actually
scraping HTML, so getting the real markup mattered more here than anywhere
else so far.

**What got verified vs. what didn't:** this sandbox couldn't reach
`seclists.org` directly (`curl` and `requests` both hung on the TLS
handshake), and the `WebFetch` tool that *could* reach it converts pages to
markdown before returning them — which strips out exactly the tag/class
detail a scraper needs. You saved the real page source (View Source in your
browser) for the monthly index page, which is what the parsing regex below
is actually verified against:

```html
<li><a name="0" href="0">Subject text</a> <em>Author (Jul 02)</em></li>
```

The individual *message* page's structure was never verified the same way.
Rather than guess at it, `FullDisclosureClient` stores each message's full
raw HTML untouched in `raw_payload` and defers precise header/body
extraction to the normalizer (Task 5.3) — this is the same
**store-first-interpret-later** principle from `raw_findings` (section 3),
applied one level earlier: when even the *shape* of the source data isn't
confirmed yet, preserving it raw is safer than writing extraction logic
against a guess.

**`external_id` is the URL-derived slug** (`"2026/Jul/0"`), not a
`Message-ID` header — the spec (Task 4.4) explicitly allows either, and no
`Message-ID` is visibly rendered on the page, so the slug is the reliable
option actually available to us.

**`html.unescape`** — the index page's subject text is HTML-escaped
(`&gt;`, `&lt;`, `&apos;`), because it's regular page content, not markup;
`html.unescape()` converts those entities back to the literal characters
(`>`, `<`, `'`) before we store the subject.

**Further reading:**
- Python `html.unescape`: https://docs.python.org/3/library/html.html#html.unescape
- `urllib.parse.urljoin` (resolving the relative `href="0"` against the
  month page's own URL): https://docs.python.org/3/library/urllib.parse.html#urllib.parse.urljoin
- MHonArc (the mail-archiving software that generates these pages, per its
  version comment in the page source): https://www.mhonarc.org/

---

## 13. Three more upserts, and one deliberate `DO NOTHING` (Task 3.3)

`upsert_normalized_finding` and `upsert_match_result` follow the same
`INSERT ... ON CONFLICT ... DO UPDATE` pattern as `upsert_raw_finding`
(section 8) — nothing new conceptually, just applied to two more tables,
keyed on `(source, external_id)` and `(finding_id, asset_id)` respectively.

**`insert_alert_job` is different on purpose: `DO NOTHING`, not
`DO UPDATE`.** Once an alert job exists for a `(match_result_id,
recipient_email)` pair, a later scrape cycle re-discovering the same match
must **not** touch it — if it did, and the job had already advanced to
`status='sent'` or `status='dead'` with several retry `attempts` recorded,
a `DO UPDATE` would silently reset it back to `pending`, causing a
duplicate email or resurrecting a job that had already exhausted its
retries. `DO NOTHING` means: if the row is already there, leave it
completely alone, and tell the caller nothing was inserted (`RETURNING id`
returns no row when `DO NOTHING` fires, so `cur.fetchone()` is `None`).

**Scope note:** `finding_affected_products` (the table for CPE/PURL/version
data per finding) isn't written by any function here — Task 3.3 as
specified only covers `normalized_findings`, `match_results`, and
`alert_jobs`, and no later task explicitly assigns that table an insert
function either. Flagging this now rather than silently working around it,
since it'll need to be revisited before the matcher (Task 7) can do
structured CPE/PURL matching against real data.

**Further reading:**
- Postgres `RETURNING` clause (why `DO NOTHING` conflicts return no row):
  https://www.postgresql.org/docs/current/dml-returning.html

---

## 14. The NVD normalizer: what real CVE JSON actually looks like (Task 5.2)

Fetched a real record (CVE-2021-44228, Log4Shell) live from NVD's API to
write this against ground truth instead of guessing the schema. Several
things turned out different from a reasonable-sounding guess:

**CVSS `baseSeverity` lives in different places depending on version.** For
CVSS v3.1, it's nested: `metrics.cvssMetricV31[0].cvssData.baseSeverity`.
For CVSS v2, it's a *sibling* of `cvssData`, not inside it:
`metrics.cvssMetricV2[0].baseSeverity`. Code that only checked one location
would silently get `None` for whichever version it didn't handle.
`_pick_primary_cvss` checks both, and prefers v3.1 > v3.0 > v2 (newer
scoring methodology first), and within a version prefers NVD's own
`type: "Primary"` assessment over a `"Secondary"` one supplied by the CVE's
originating CNA.

**NVD has no short "title" field at all** — only `descriptions` (paragraph
length) and `id`. The only thing close to a title is `cisaVulnerabilityName`,
and that's *only* present for CVEs in CISA's Known Exploited Vulnerabilities
catalog (a small minority). The normalizer falls back to the CVE ID itself
as `title` when that field is absent — a real design compromise, not an
oversight, since `NormalizedFinding.title` is a required field.

**CPE strings can contain escaped colons.** A CPE 2.3 string is
colon-delimited (`cpe:2.3:part:vendor:product:...`), but a field's *value*
can itself contain a literal colon, escaped as `\:` — e.g.
`cisco:dna_spaces\:_connector` is one product name, not two fields. A plain
`.split(":")` would wrongly cut it in half. `_cpe_vendor_product` splits on
colons only when *not* preceded by a backslash
(`re.split(r'(?<!\\):', cpe)` — a negative lookbehind), then strips the
escaping backslashes back out.

**`configurations` is a nested AND/OR boolean tree, and we deliberately
don't preserve that structure.** A real CVE's `configurations` can express
"only vulnerable when this firmware AND this specific hardware are both
present" via paired `cpeMatch` entries where one is marked
`vulnerable: false` (scoping context, not a vulnerable version itself).
`NormalizedFinding.affected_products` is a flat list — no boolean tree
support — so `_affected_products` flattens every node's `cpeMatch` entries
and keeps only `vulnerable: true` ones, discarding the AND/OR relationships
between them. This matches the project's actual scope: Task 7's matcher
description works from CPE/vendor/product/version_range directly, not
configuration trees.

**Further reading:**
- NVD CVE API 2.0 JSON schema: https://nvd.nist.gov/developers/vulnerabilities
- CPE 2.3 formatted string binding (escaping rules): https://csrc.nist.gov/publications/detail/nistir/7695/final
- Python `re` lookbehind assertions: https://docs.python.org/3/library/re.html#re.Pattern.split

---

## 15. Exploit-DB and Full Disclosure normalizers: honest gaps, not guesses (Task 5.3)

Both sources are much thinner than NVD, and both normalizers reflect that
honestly rather than inventing data that isn't really there.

**Exploit-DB's CSV has no CVSS score, no severity rating, and no CPE data
at all.** Its `codes` column is a semicolon-separated mix of cross-references
(`CVE-2009-3699;OSVDB-58726`) — useful for correlating with other sources
later, but not a severity signal. `normalize_exploitdb` always sets
`severity="Unknown"`, `cvss_score=None`, `affected_products=[]`. It would
have been tempting to synthesize an `AffectedProduct` from the CSV's
`platform` column (e.g. `"aix"`, `"php"`) since it looks vaguely
product-like — deliberately didn't, since `platform` is really an OS/language
category, not a specific vendor+product the matcher (Task 7) could
meaningfully compare against an asset's CPE.

**Full Disclosure's normalizer inherits the same gap flagged when the
client was built (section 12): the individual message page's real HTML
structure still isn't verified.** Rather than block again, `_strip_html`
takes a different, more robust approach than trying to precisely locate
"just the body" — it strips *every* HTML tag indiscriminately
(`re.sub(r"<[^>]+>", " ", html)`), unescapes entities, and collapses
whitespace. This works regardless of the exact markup (no tag/class names
to get wrong), at a real cost: the extracted text includes site navigation
and header chrome alongside the actual advisory text, not just the message
body. That's a known, documented gap to revisit once the real page
structure can be verified — not a silent inaccuracy.

**A subtlety in that same test that's worth internalizing:** the test
fixture has `&lt;a () b com&gt;` in the raw HTML (an email address, HTML-escaped
because `<`/`>` are special characters in HTML). After `html.unescape()`,
that correctly becomes the literal text `<a () b com>` — which contains `<`
and `>` characters that are *not* tags, just normal content that happens to
use those characters. My first version of this test asserted "no `<` or `>`
anywhere in the output," which is wrong for exactly this reason — it broke
against correct code. Fixed by asserting specific tags are gone
(`"<html>" not in description`) rather than banning the characters
themselves.

**`published_at` is derived, not read directly** — Full Disclosure gives no
structured date field, only free text like `"Author Name via Fulldisclosure
(Jul 02)"` next to the message. `_parse_published_at` gets the year and
month from the URL itself (`.../2026/Jul/0`) and the day from a regex match
on the trailing `(Mon DD)` fragment, defaulting to day 1 if that fragment is
missing or unparseable — a deliberately safe fallback rather than raising.

**Further reading:**
- Python `re.sub` (used for tag-stripping): https://docs.python.org/3/library/re.html#re.sub
- HTML entity escaping/unescaping in general: https://developer.mozilla.org/en-US/docs/Glossary/Entity

---

## 16. The normalizer dispatcher, and one type we chose not to invent (Task 5.4)

`normalize()` is small on purpose: look up the right source-specific
function by `record["source"]` in a dict, call it, and wrap any failure
(unknown source, or an exception from inside the normalizer itself — e.g. a
`KeyError` from a malformed payload) into one `NormalizationError`. Callers
downstream (the scrape orchestrator, Task 12.1) only need to catch one
exception type regardless of which of the three sources or which failure
mode was involved.

**Skipped a type the spec implied should exist.** Task 5.4 names the
parameter `raw: RawFinding`, but no `RawFinding` type exists anywhere in
this codebase — `SourceRecord` (Task 4.1) already carries exactly what
dispatch needs (`source` and `raw_payload`), so `normalize()` takes a
`SourceRecord` directly instead of introducing a second, near-identical
type. Worth noticing when a task description implies something that isn't
actually there yet — sometimes it means "build that first," sometimes (as
here) it means an existing type already covers it and inventing a new one
would just be duplication.

**A dict-of-functions instead of if/elif** — `_NORMALIZERS = {"nvd":
normalize_nvd, ...}` plus a `.get()` lookup, rather than a chain of
`if source == "nvd": ... elif source == "exploitdb": ...`. Adding a fourth
source later means adding one dict entry, not editing a branch chain — and
an unrecognized source falls out naturally as `None` from `.get()`, no
extra `else` needed.

**Further reading:**
- Python exception chaining (`raise ... from exc`, used so the original
  error isn't lost inside `NormalizationError`): https://docs.python.org/3/tutorial/errors.html#exception-chaining
- Dispatch-table pattern (dict of callables instead of if/elif chains): https://docs.python.org/3/faq/design.html#why-isn-t-there-a-switch-or-case-statement-in-python

---

## 17. Verifying CPEs against the real dictionary, and a cross-test pollution bug (Task 9.1)

**nginx's registered CPE vendor is `igor_sysoev`, not `nginx`.** Queried
NVD's live CPE dictionary (`services.nvd.nist.gov/rest/json/cpes/2.0`) for
all five seed products before writing anything, rather than guess —
PostgreSQL, OpenSSL, Apache HTTP Server, and Linux kernel all matched the
obvious guess (`postgresql:postgresql`, `openssl:openssl`,
`apache:http_server`, `linux:linux_kernel`), but nginx's real CPE is
`cpe:2.3:a:igor_sysoev:nginx:...` — registered under the original author's
name, a historical artifact of how nginx was catalogued early on. Seeding
the wrong vendor string would have silently broken CPE-exact matching
(Task 7's Stage 1) for this asset specifically, in a way that would be easy
to miss until a real nginx CVE failed to match.

**A real bug this task exposed: two integration test fixtures cleaning up
in the wrong order.** `test_repositories.py`'s fixture deleted `assets`
without first deleting `asset_aliases` — harmless *while no test populated
aliases*, but the moment `test_seed.py` (which inserts real aliases) ran in
the same database, a leftover `asset_aliases` row from a prior run caused
`test_repositories.py`'s cleanup to fail with a foreign-key violation on
the *next* run. Same root cause hit `test_seed.py`'s own fixture first, one
level removed: a leftover `match_results` row (from `test_repositories.py`)
blocked *its* asset cleanup.

**Why this happened, structurally:** every integration test file connects
to the same real, persistent Postgres database and cleans up at fixture
*setup* (before the test), not teardown (after it) — so each file's
cleanup has to anticipate every foreign key that could point at the rows
it's about to delete, including rows left behind by a completely different
test file's previous run. Running the full suite **twice in a row**
(rather than once) is what actually proves a fixture ordering fix worked —
a single clean run doesn't rule out state a second run would trip over.
This is exactly the gap Task 14.1's `conftest.py` (a shared `db_conn`
fixture that spins up a fresh schema per test session) is meant to close
permanently — noting it here since we're not there yet.

**Further reading:**
- NVD CPE Dictionary / CPE API 2.0: https://nvd.nist.gov/products/cpe
- Package URL (PURL) spec, including the `generic` type used here for
  software with no language-specific package manager: https://github.com/package-url/purl-spec
- Postgres foreign key constraints and `ON DELETE` behavior: https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-FK

---

## 18. One generator, three sources, three properties (Tasks 5.5–5.7, Checkpoint 6)

`tests/strategies.py` holds `raw_findings_from_any_source()`: a single
Hypothesis strategy that, per generated example, picks one of the three
sources and builds a raw payload shaped correctly for that source's
normalizer. `st.one_of(a, b, c)` is how Hypothesis expresses "generate from
strategy A, B, or C, chosen randomly per example" — so a single `@given`
decorator ends up exercising all three normalizers across its ~100 runs
without three separate test functions.

**Why the generated data stays deliberately simple** (safe alphanumeric
text, not full Unicode fuzzing): these three properties are about
*structural* guarantees — does severity always land in the valid set, does
the round-trip preserve data, does upserting twice still mean one row —
not about edge-case string handling. That finer-grained fuzzing already
happened in each normalizer's own unit tests (e.g. the escaped-colon CPE
test, the HTML-entity-unescaping test). Reusing an unconstrained generator
here would mostly generate noise that obscures which property actually
failed.

**Property 3 (schema uniformity)** checks two universal invariants
(`severity` always in `VALID_SEVERITIES`, `external_id` never empty) plus
one source-specific check: for NVD records specifically, every `vulnerable:
true` CPE in the generated `configurations` must show up in
`finding.affected_products`. Exploit-DB and Full Disclosure are exempted
from that check since — as sections 15 and 17 covered — they legitimately
never populate CPEs at all.

**Property 4 (round-trip)** is now almost trivial to state given the
dataclass groundwork from Task 5.1: `normalize(record)`, serialize with
`to_json()`, deserialize with `from_json()`, and just compare the two
objects with `==` — a frozen dataclass gets structural equality for free,
so this one assertion covers "every field survives the trip."

**Property 5 (upsert idempotence)** is the one property test here that
needs the real database — it's not really about normalization at all, it's
about `upsert_normalized_finding`'s `ON CONFLICT` behavior (same shape as
Property 2 in section 8), just fed by the normalizer's output instead of a
hand-built record.

**Checkpoint 6, in practice:** ran the full suite twice back-to-back (62/62
both times) rather than once, following directly from the cross-test
pollution bug found in section 17 — a single passing run doesn't prove a
fixture cleans up correctly, only that it worked against *whatever state
happened to already exist*.

**Further reading:**
- Hypothesis `st.one_of` (combining strategies): https://hypothesis.readthedocs.io/en/latest/data.html#hypothesis.strategies.one_of
- Dataclass equality (`__eq__` generated from fields, for `frozen=True` classes): https://docs.python.org/3/library/dataclasses.html#dataclasses.dataclass

---

## 19. Version ranges: en dash vs. hyphen is not a cosmetic choice (Task 7.1)

`is_version_in_range` parses four shapes: exact (`"1.2.3"`), one-sided
(`"< x"`, `"<= x"`, `"> x"`, `">= x"`), and closed (`"x – y"`). The closed
range's separator is deliberately an **en dash (`–`, U+2013)**, not a plain
hyphen (`-`) — because a plain hyphen is already meaningful *inside* a
single version string: `"1.0.0-beta"` is one pre-release version, not a
range from `1.0.0` to `beta`. If the closed-range regex matched on a plain
hyphen, a version string like that would get misparsed as a range with
nonsense bounds. Using a visually-similar-but-distinct character sidesteps
the ambiguity entirely — and it's not an arbitrary choice on my part: the
NVD normalizer (Task 5.2, section 14) already emits ranges with `–`
specifically for this reason, so `version_ranges.py` just has to agree with
what actually produces these strings.

**`packaging.version.Version` is more lenient than strict PEP 440** — it
successfully parses `"2.0-beta9"` as `2.0b9`, applying PEP 440's
normalization rules (`beta` → `b`) rather than rejecting anything that
isn't already in canonical form. That's what makes real-world CVE version
strings (which are never going to be perfectly PEP-440-formatted) usable
here at all. When parsing genuinely fails, `InvalidVersion` is caught and
turned into `False` rather than propagating — per the spec's own
instruction ("return False and record unparseable string"), an unparseable
version should never accidentally count as "in range."

**Further reading:**
- `packaging.version` (PEP 440 parsing, including pre-release ordering
  rules): https://packaging.pypa.io/en/stable/version.html
- PEP 440 itself (the version-string standard `packaging` implements): https://peps.python.org/pep-0440/
- En dash vs. hyphen (Unicode distinction): https://en.wikipedia.org/wiki/Dash#En_dash

---

## 20. The matcher: three stages, one real bug, and one spec deviation (Task 7.3)

**The three stages, and why each excludes what the previous one caught:**
Stage 1 (CPE/PURL exact) runs first; Stage 2 (loose vendor/product/name)
only considers assets *not* already matched in Stage 1; Stage 3 (fuzzy)
only considers assets not matched in either. This is what makes "each
`(finding, asset)` pair produces at most one result" true by construction
rather than needing a dedup step afterward — an asset can only ever be
matched once, at its single highest-confidence tier.

**Why Stage 3 is the *only* stage that can ever match Exploit-DB or Full
Disclosure findings at all.** Stages 1 and 2 both operate on
`finding.affected_products` — and as sections 15 and 17 covered, Exploit-DB
and Full Disclosure normalizers always set that to `[]`, honestly, because
neither source provides structured product data. That's not a gap to fix
later; it's structural. Stage 3 (fuzzy title matching) is the *only* path
those two sources have to ever produce a match, which is worth
understanding before wondering why an Exploit-DB finding "only" got a low-
confidence match — it's the only kind it's capable of getting.

**A real off-by-one bug this task caught.** CPE 2.3 format is
`cpe:2.3:part:vendor:product:version:...` — version is index **5**, not 4
(index 4 is `product`). The first version of `_cpe_product_identity`
wildcarded index 4, silently comparing the wrong field. The bug didn't
crash anything — it just made Stage 1 CPE matching never actually match a
version-pinned seed CPE against a version-wildcarded finding CPE, so every
test case that should have been "high confidence" fell through to Stage 2
("medium confidence") instead. It was caught because the integration test
asserted the *exact* expected confidence tier ("high"), not just "matched
something" — a looser assertion (`asset_id in matched`) would have passed
with the bug still in place, silently validating the wrong stage.

**A deliberate deviation from the task's literal wording: `word_similarity()`
instead of `similarity()`.** Tested both against a real, unambiguous case
before choosing: `similarity('nginx', 'nginx 1.25.3 - stack buffer overflow
in chunked reader')` scored **0.115** — *below* the spec's own 0.3
threshold, meaning plain `similarity()` would silently reject a title that
literally contains the product name. `word_similarity('nginx', ...)` on the
same input scored **1.0**. The difference: `similarity()` compares two
strings' *overall* trigram overlap, penalized by total length — comparing a
5-character product name against a 60-character title is inherently
unfavorable no matter how cleanly the name appears in it.
`word_similarity(word, text)` instead finds the best-matching *substring*
of `text`, which is the actual shape of this problem (a short asset name
vs. a longer finding title). Verified with live queries against the running
database before committing to the change, not from documentation alone.

**Further reading:**
- `pg_trgm`'s `similarity()` vs. `word_similarity()` (the actual functions,
  not just the extension): https://www.postgresql.org/docs/current/pgtrgm.html#PGTRGM-FUNCS-OPS
- Python `dict` as a de-duplicating accumulator (`{asset_id: reason}` —
  the "exclude already-matched assets" pattern used across all three
  stages): https://docs.python.org/3/tutorial/datastructures.html#dictionaries

---

## 21. Matcher property tests: a fixture health check, and a NUL byte (Tasks 7.4, 7.5)

**Property 11** isolates the matcher's version-gating behavior from
everything else: insert one synthetic asset with a controlled version and
CPE, generate random `(asset_version, bound_version, operator)`
combinations, and assert the asset gets matched *if and only if*
`is_version_in_range` independently agrees. The finding's title is
deliberately unrelated nonsense (`"zzz-unrelated-title-zzz"`) so Stage 3's
fuzzy matching can't produce a match that would confound a property that's
specifically about Stages 1/2's version check.

**Property 12** hit a Hypothesis health check on the first run:
`FailedHealthCheck: uses a function-scoped fixture 'seeded_conn'`.
Hypothesis calls the test body once per generated example *within* a
single pytest invocation (same mechanism as section 5's Property 15), but
a pytest fixture normally only runs once per test *function call* — so by
default, reusing a fixture across examples is flagged as something that
could hide bugs (if an example's run depended on a fresh fixture state,
sharing it silently changes what's being tested). Here it's genuinely fine
— no example mutates the `assets` table, only reads it and writes
unrelated `match_results` rows — so the fix is Hypothesis's own documented
escape hatch: `@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])`,
not a workaround, but an explicit acknowledgment that this specific reuse
is intentional.

**Then Hypothesis found a second real thing**, immediately after: it
generated `"\x00"` (a NUL byte) as a finding title, and Postgres text
columns reject NUL bytes outright, so `word_similarity(name, %(title)s)`
raised `DataError`. This is the exact same class of problem the raw-finding
property test (section 8) already solved with a `_TEXT_NO_NUL` filtered
strategy — reused that fix here rather than re-deriving it. Worth noticing:
this is what property-based testing is *for* — a hand-written example
would never have thought to try a NUL byte as a vulnerability title, but
Hypothesis doesn't know it's "supposed" to avoid that, so it tries it
anyway and finds the gap.

**Further reading:**
- Hypothesis `HealthCheck` (what each one catches and why): https://hypothesis.readthedocs.io/en/latest/reference/api.html#hypothesis.HealthCheck
- Hypothesis + pytest fixtures interaction: https://hypothesis.readthedocs.io/en/latest/compatibility.html#pytest

---

## 22. Alert jobs, and a schema constraint proving its own worth (Task 8.1)

**`MatchResult` gained one field, `match_result_id`, rather than a new type
being invented.** `match_finding()` (Task 7.3) never persists anything, so
it has no database id to report. The orchestrator (Task 12.1, not built
yet) will be the one that calls `upsert_match_result()`, gets a real id
back, and only then has a complete `MatchResult` to hand to
`create_alert_jobs_for_match()`. Same shape as the `SourceRecord`/`raw:
RawFinding` decision back in section 16 — reuse an existing type with one
more field, instead of inventing a parallel one.

**The gating logic doubles as a single return-value contract.** "Low
confidence" and "empty owner_email" both return `None` (no job created);
so does "a job for this pair already exists" via
`insert_alert_job`'s own `DO NOTHING`. All three reasons collapse to the
same `None` from the caller's perspective — a caller processing many
matches just checks "did a job get created" without needing to distinguish
*why not*.

**A test I wrote turned out to describe an impossible state, and the
database caught it immediately.** I tried to test "missing owner_email" by
inserting an asset then `UPDATE`-ing its `owner_email` to `NULL` — and
Postgres rejected it outright with `NotNullViolation`. That's not a test
bug to route around; it's the `NOT NULL` constraint from Task 1 (section 1
of these notes) doing exactly what it was designed to do: make a broken
row *impossible to create*, not just unlikely. The real lesson: "missing
owner_email" in this schema can only ever mean an empty or whitespace-only
string, never a true SQL `NULL` — so the test was rewritten to cover what's
actually reachable, and `create_alert_jobs_for_match`'s own
`asset.owner_email.strip()` check is exactly why an empty/whitespace string
still gets caught even though `NULL` never can be.

**Further reading:**
- Postgres `NOT NULL` constraints (revisited from section 1, now seen
  actually blocking bad test data): https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-NOT-NULL
- Dataclasses with a default field value (`match_result_id: int | None =
  None`, letting `MatchResult` be constructed both with and without a
  persisted id): https://docs.python.org/3/library/dataclasses.html#default-factory-functions

---

## 23. Closing Task 8: two properties, one combined "contains" assertion

**Property 6** generates every combination of confidence (`high`/`medium`/
`low`) and owner_email (empty, whitespace, or a realistic address) against
random findings, and asserts the created-or-not outcome always matches
`confidence in ("high", "medium") and owner_email.strip() != ""` — stated
directly as a boolean expression mirroring the gating logic itself, so the
property is really "does the database end up in the state the gating logic
promised," not just "does the function return what I expect."

**Property 7's assertion strategy: check `subject + " " + body` together**
rather than asserting against each field separately. The spec only
requires that asset name, version, finding title, CVSS score, confidence,
source, and match reason all appear *somewhere* in the alert content — not
that each one lives in a specific one of the two fields. Concatenating
first and asserting membership against the combined string means the test
doesn't silently start failing if a future edit moves, say, the source name
from the body into the subject line; it only fails if information is
genuinely missing from the alert entirely, which is the actual thing this
property is meant to guard.

**Further reading:**
- Hypothesis `st.one_of` / `st.builds` for constructing structured random
  objects (used throughout `_findings()` here): https://hypothesis.readthedocs.io/en/latest/data.html#hypothesis.strategies.builds

---

## 24. Testing against a real fake server instead of mocking (Task 11.1)

`SmtpClient` itself is small — build an `EmailMessage`, open an
`smtplib.SMTP` connection, log in, send, and translate any
`smtplib.SMTPException`/`OSError` into one `SmtpDeliveryError` so callers
(the alert worker, Task 11.2) have a single exception type to handle
regardless of whether the failure was a bad connection, bad credentials, or
a rejected send.

**The test doesn't mock `smtplib` — it runs a real (fake) SMTP server.**
`aiosmtpd.controller.Controller` starts an actual `SMTP`-protocol server in
a background thread; a small `_CapturingHandler` records every message
that arrives via `handle_DATA`. The test then makes `SmtpClient` talk to
that real server over a real socket on `localhost`, and asserts on what the
server actually received — `mail_from`, `rcpt_tos`, and the raw message
content. This is a meaningfully different (stronger) guarantee than mocking
`smtplib.SMTP` and asserting `login()`/`send_message()` were *called*: a
mock only proves our code called the right methods with the right
arguments; a real fake server proves those calls actually produce a valid
SMTP conversation that a real mail server would accept. The trade-off is
setup cost (spinning up a threaded server, picking a free port) — worth it
here because email delivery has enough protocol-level ways to get subtly
wrong (`MAIL FROM` vs. the message's `From:` header not matching, AUTH
sequencing) that "the mock was called" wouldn't actually catch much.

**`_free_port()` binds to port 0** and lets the OS assign an unused port,
then reads it back with `getsockname()` — this is the standard way to grab
an ephemeral free port without a race condition (asking the OS for *a*
free port and then trying to reuse that exact number a moment later can
lose the port to something else in between; binding once and keeping the
same socket/controller alive avoids that gap entirely).

**Further reading:**
- `aiosmtpd` Controller and Handler API: https://aiosmtpd.readthedocs.io/en/latest/controller.html
- Python `smtplib`: https://docs.python.org/3/library/smtplib.html
- `email.message.EmailMessage` (the modern email-construction API, replacing the older `email.mime` classes): https://docs.python.org/3/library/email.message.html

---

## 25. The alert worker: claiming one job at a time, on purpose (Task 11.2)

**`SELECT ... FOR UPDATE SKIP LOCKED`** is Postgres's building block for a
job queue: it locks the selected row(s) for this transaction, and any
*other* transaction running the same query simply skips rows already
locked elsewhere instead of blocking on them. That's what makes two worker
processes safe to run concurrently against the same table — they never
fight over the same row, they just each get whatever's still unlocked.

**Why `claim_and_send` claims and processes jobs one at a time in a loop,
rather than claiming a whole batch up front:** a `FOR UPDATE` lock is held
for as long as its transaction stays open. If claiming meant "lock 10 jobs,
then send 10 emails, then commit," the lock on job #2 would sit there for
the entire time job #1's SMTP call is in flight — and a slow or hanging
SMTP server would block *every other worker* from claiming job #2, even
though nothing about job #2 has anything to do with job #1's problem.
Claiming one job (short transaction, commits immediately), *then* doing the
slow network call *outside* any open transaction, then recording the
outcome (another short transaction) means a lock is only ever held for the
handful of milliseconds a local DB write takes — never for the unpredictable
duration of a network call. This is the same principle as Task 3's
"store first, interpret later," applied to concurrency instead of data
integrity: keep the thing holding a lock as short as possible.

**The backoff formula uses the *post-increment* attempt count.** The spec
states `next_attempt_at = now() + min(5 × 2^attempts, 240) min` without
saying whether "attempts" means the count before or after this failure is
recorded — read as post-increment (attempt 1 → 10min, attempt 2 → 20min,
attempt 3 → 40min, ...), since that's the value actually being written to
the row in the same statement, and it's the more standard exponential
backoff progression (delay grows with each additional failure, not
starting already-doubled on the first one).

**Testing with a hand-written fake instead of `aiosmtpd`, unlike Task
11.1's test.** `_FakeSmtpClient` just duck-types `send_email()` and can be
told to always succeed or always raise `SmtpDeliveryError` — no real
network involved. This is the right tool *here* because these tests are
about the worker's own logic (claiming, retry counting, backoff math,
dead-lettering), not about whether SMTP delivery itself works — that was
already proven by section 24's real-server test. Using a real SMTP server
again here would just add setup cost without testing anything new.

**Further reading:**
- Postgres `SELECT ... FOR UPDATE SKIP LOCKED` (the job-queue pattern): https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE
- Exponential backoff (general concept, why it grows rather than staying constant): https://en.wikipedia.org/wiki/Exponential_backoff
- Python `datetime.timedelta` and its automatic mapping to Postgres `INTERVAL` in psycopg3: https://www.psycopg.org/psycopg3/docs/basic/adapt.html#date-time-types-adaptation

---

## 26. Closing Task 11: properties without a shared pytest fixture

**A different fixture pattern than sections 21/23's `suppress_health_check`
approach.** Those earlier property tests took a pytest fixture as a
parameter and suppressed Hypothesis's warning about reusing it across
examples. Here, `_fresh_connection()` is called directly *inside* each
`@given`-decorated function body instead of being injected as a fixture
argument — so every generated example gets a genuinely fresh connection
and a genuinely clean database, no suppression needed at all. Both
patterns are legitimate; which one fits depends on whether examples
actually need isolation from each other. Property 8 here specifically
needs it: it's asserting that *untouched* jobs stay byte-for-byte
unchanged, so leftover state from a previous example bleeding in would be
exactly the kind of bug this property exists to catch.

**Property 8's "untouched" assertion is the interesting half, not the
"claimed" half.** It's easy to assert a job that *should* be claimed ends
up `sent`. It's easy to *forget* to assert that a job which shouldn't be
touched — wrong status, or due in the future — truly has zero side
effects: same status, `claimed_at` still `NULL`. A worker that claimed
ineligible jobs but silently no-op'd on them would still pass a test that
only checks the eligible ones.

**Property 9 uses a time-tolerance window (`< 60` seconds), not exact
equality**, when checking `next_attempt_at` against the expected backoff
time — because the property test computes its "expected" timestamp with
its own separate `datetime.now(timezone.utc)` call, microseconds after the
worker computed *its* `now()` inside the SQL `UPDATE`. Two real clock reads
of "now" from two different processes are never going to be
bit-for-bit identical; asserting they're within the same minute is the
correct way to check "is this the right backoff duration" without the test
becoming flaky over a few milliseconds of natural drift.

**Further reading:**
- Hypothesis + database property testing patterns (fixture vs. inline
  setup trade-offs): https://hypothesis.readthedocs.io/en/latest/database.html
- Testing time-sensitive code without exact-equality assertions (a general
  pattern, not specific to any one library) — search "flaky time assertion
  tolerance window" for further examples if this comes up again.

---

## 27. The orchestrator: where every earlier piece finally gets wired together (Task 12.1)

`run_scrape_cycle` doesn't introduce much new machinery — it's almost
entirely composition of things already built: `upsert_raw_finding` (3.1),
`normalize` (5.4), `upsert_normalized_finding`/`upsert_match_result` (3.3),
`match_finding` (7.3), `create_alert_jobs_for_match` (8.1). The interesting
design decisions are all about *failure boundaries* — where an error is
allowed to stop what, and where it must not.

**Two failure boundaries, deliberately at different scopes.**
`_process_record` catches two *specific* exception types close to where
they happen (a JSON-serialization `TypeError`/`ValueError` around storage;
`NormalizationError` around normalization) — anything else escapes.
`_run_source` then catches *any* exception at all, around the entire
fetch-and-process loop for one source. That asymmetry is the point: known,
expected failure modes are handled precisely and let the record's siblings
keep processing; anything unexpected is still contained, but only at the
coarser "this whole source failed" level, so a bug that isn't a known
failure mode yet doesn't crash the whole scrape cycle — it just marks one
source `failed` and moves on to the next.

**The advisory lock is session-scoped, not transaction-scoped, and that
distinction matters for correctness.** Postgres has both
`pg_try_advisory_lock` (held until explicitly unlocked, or the session/
connection ends) and `pg_advisory_xact_lock` (auto-released at commit or
rollback). The spec calls for the session-scoped one, which is *why*
`_release_advisory_lock` has to run in a `finally` block — nothing about
committing the surrounding work would release it automatically. Missing
that `finally` would mean one crashed scrape cycle permanently wedges every
future one behind a lock nothing will ever release, until the connection
itself closes.

**`Scrape_Run.started_at`/`finished_at` are captured in Python, not via two
separate SQL statements.** The schema's `status` column has a `CHECK`
constraint listing only terminal values (`succeeded`/`failed`/`skipped`) —
there's no `'running'` state to insert as a placeholder while work is in
progress. So rather than INSERT-then-UPDATE (which the task's wording
suggests but the schema can't represent), the orchestrator captures
`started_at = datetime.now(timezone.utc)` in Python right before calling
`client.fetch()`, does all the work, then does one single INSERT with the
complete, final row once the outcome is known. Same end result — an
accurate start and finish time — reached by working with the schema's
actual constraint instead of against it.

**Test fixture note:** `test_lock_contention_skips_every_source` opens a
*second* real connection and calls `pg_advisory_lock` (the blocking
variant, not `pg_try_advisory_lock`) to genuinely hold the lock from
outside the code under test — this is what lets the test observe
`pg_try_advisory_lock` actually failing to acquire, rather than mocking
that failure.

**Further reading:**
- Postgres advisory locks, including the session-vs-transaction distinction: https://www.postgresql.org/docs/current/explicit-locking.html#ADVISORY-LOCKS
- Python `logging` module (used for the per-record warnings here, rather
  than writing them into the database): https://docs.python.org/3/library/logging.html
- `dataclasses.replace()` (used to attach `match_result_id` onto an
  existing frozen `MatchResult` without mutating it): https://docs.python.org/3/library/dataclasses.html#dataclasses.replace

---

## 28. Closing the orchestrator's properties, and Checkpoint 13

**Property 1** generates a random set of 1–4 fake sources, each
independently configured to either fail or succeed with a random number of
records, and asserts the fully general statement: every source gets a
`Scrape_Run` row no matter what (`assert row is not None`), and each row's
outcome matches what that source was configured to do — `failed` with a
non-null `error_message` for the ones that raised, `succeeded` for the rest.
`unique_by=lambda t: t[0]` on the Hypothesis list strategy keeps source
names from colliding within one generated example (two entries named
`"src_a"` would silently overwrite each other in the `source_clients`
dict).

**Property 14** reuses the same "hold the lock from a second real
connection" technique as the deterministic test in section 27, but now
across the same randomized source configurations as Property 1 — proving
the lock-contention path is unconditional: it doesn't matter *how many*
sources are configured or what they would have done, holding the lock
means every single one gets skipped and zero raw findings are written,
full stop.

**Checkpoint 13, and what "two scrapers concurrently" means in a
single-threaded test.** The checkpoint's literal wording ("start two
scrapers concurrently") suggests two actual concurrent processes — but the
behavior it's actually checking (does `pg_try_advisory_lock` correctly fail
when another session holds the lock) doesn't require real concurrency to
verify. Opening a second real Postgres connection and having *it* hold the
lock via the blocking `pg_advisory_lock`, then running the orchestrator
against the *first* connection, exercises the exact same code path
(`pg_try_advisory_lock` returning false) that two truly concurrent
scrapers would hit — deterministically and without the flakiness of
actually racing two processes against each other.

**Further reading:**
- Hypothesis `unique_by` (deduplicating generated collection elements by a
  key function): https://hypothesis.readthedocs.io/en/latest/data.html#hypothesis.strategies.lists

---

## 29. Task 14 begins: a shared conftest, and a real gap the thorough schema test caught (14.1, 14.2)

**`tests/conftest.py`** now holds `db_conn` (migrated connection) and
`smtp_server` (real fake SMTP server, same pattern as Task 11.1's test)
as shared fixtures, plus a global Hypothesis profile
(`max_examples=100`). Worth being upfront about scope: roughly twenty
existing integration test files already have their own inline
connect-and-clean-up setup, predating this conftest, and none of them were
retrofitted to use `db_conn` — that would mean touching every already-passing
test file for a purely cosmetic win this late in the build. New tests from
here on use the shared fixtures; existing ones keep what already works.

**Writing `test_db_schema.py` immediately found a real, previously-hidden
gap: `idx_normalized_findings_desc_fts` — the full-text-search index Task
1.4's own original spec called for — was never actually created.**
Migration `0004` has the table and one other index, but the FTS index
itself is simply absent. Nothing in the existing test suite had ever
checked for it by name; `test_migrations_create_all_required_tables` (Task
1.6) only checks that *tables* exist, not that specific *indexes* do. This
is exactly why Task 1.4's spec bullet said to add trigram/FTS indexes
"alongside the fuzzy matcher that uses them" — but the FTS index doesn't
have a consumer yet in this codebase (nothing currently runs a `tsvector`
search against `description`), so its absence caused no test failures
anywhere, silently, until a test was written that actually asserted its
existence by name.

**The fix is a new migration (`0008`), not an edit to `0004`.** Editing an
already-applied migration file doesn't retroactively fix a database that
already ran it — `schema_migrations` already has `0004` recorded, so the
runner would skip it forever, edit or no edit (see section 4). The only
correct fix for a schema gap discovered after the fact is a new migration
that adds what's missing.

**Querying `information_schema` and `pg_catalog` directly, rather than
re-checking against the `.sql` files** is deliberate: the test's job is to
verify what the *database itself* actually ended up with after running
migrations, not to re-parse the same SQL that produced it (which would
just prove the SQL says what the SQL says, not that it worked). Unique
constraints needed two separate queries combined — `CREATE UNIQUE INDEX`
(what most of this project's `.sql` files use) doesn't register a named
row in `information_schema.table_constraints` the way an explicit `UNIQUE`
column constraint does, so `pg_index`/`pg_class`/`pg_attribute` (Postgres's
own lower-level catalog tables) were needed to see indexes-that-happen-to-
be-unique as well as named `UNIQUE` constraints.

**`Connection.info.dsn` deliberately omits the password** when displaying
connection info back to you — a real security feature, not a bug — so
reconnecting with a DSN read back off an existing connection silently loses
credentials. The fix was simply to keep using the module's own
`DATABASE_URL` constant for a fresh connection, rather than trying to
extract one from an existing connection object.

**Further reading:**
- Postgres full-text search and `tsvector`/`to_tsvector`: https://www.postgresql.org/docs/current/textsearch-intro.html
- `information_schema` vs. `pg_catalog` (the SQL-standard view layer vs.
  Postgres's own richer internal catalog): https://www.postgresql.org/docs/current/information-schema.html
- psycopg3 `Connection.info` (connection introspection, and what it
  deliberately does/doesn't expose): https://www.psycopg.org/psycopg3/docs/api/connections.html#psycopg.ConnectionInfo

---

## 30. Migration smoke tests: testing main() directly, not via subprocess (Task 14.6)

Three small additions to the existing `test_migrations.py`:

**`test_env_example_completeness`** checks that every required variable
name appears in `.env.example` *and* has a comment line directly above it
— not just that the variable is mentioned somewhere in the file. Checking
`lines[assign_index - 1].lstrip().startswith("#")` is a simple, honest
proxy for "has a description": it doesn't try to validate the description
is any good, just that whoever adds a tenth required variable later can't
forget to explain what it's for without a test noticing.

**`test_startup_rejects_missing_vars` and `test_migration_runner_exits_zero`
call `migration_runner.main()` directly, as a Python function, rather than
shelling out to run it as a subprocess.** Both approaches can verify "exit
code non-zero" / "exit code zero" — `main()` already returns an `int`
specifically so it can be tested this way (see Task 1.5, section 4).
Calling it directly is simpler, faster, and gives access to real Python
exceptions/tracebacks if something goes wrong, instead of having to parse
subprocess stdout/stderr and a numeric exit code with no further context.
Subprocess testing has its place — Task 12.4/12.5's actual entry-point
scripts will need it eventually, to prove the *whole process* starts up
and exits correctly — but for testing the return-code logic of a function
that's already designed to be called directly, it's unnecessary overhead.

**`monkeypatch.delenv`/`monkeypatch.setenv`** temporarily modify
`os.environ` for the duration of a single test, then automatically restore
the original values afterward — this is why `test_startup_rejects_missing_vars`
can freely wipe every required variable without permanently breaking the
environment for tests that run after it in the same session.

**Further reading:**
- pytest `monkeypatch` fixture (env var manipulation specifically): https://docs.pytest.org/en/stable/how-to/monkeypatch.html#monkeypatching-environment-variables
- `pathlib.Path.read_text` / `splitlines()`: https://docs.python.org/3/library/pathlib.html#pathlib.Path.read_text

---

## 31. A real race condition, caught by finally writing genuine concurrency tests (Task 14.3)

Every earlier "concurrency" test in this project (the advisory-lock tests
in sections 21 and 28) actually simulated contention deterministically — a
second real connection holds a lock, then the code under test tries to
acquire it. That's a legitimate technique, but it can't catch bugs that
only appear when work is genuinely interleaved in real time. Task 14.3
asked for that: real `threading.Thread`s actually racing against the same
database. It found something the simulated tests structurally could not.

**The bug:** `claim_and_send`'s claiming query filtered on
`status = 'pending'`, and `_claim_one_job` set `claimed_at` and committed
immediately — deliberately, so the row lock wouldn't be held across the
slow SMTP call (section 25's whole design point). But nothing in the
*query* ever checked `claimed_at`. The moment that commit released the row
lock, the row was sitting there with `status` still `'pending'` and no
lock on it at all — legitimately visible and claimable by a second worker,
even though the first worker was still "holding" it in every sense that
mattered except the one the database actually enforced. With 3 threads and
10 jobs, this surfaced as `sum(results.values())` landing at 11, 12, or 13
instead of exactly 10 — the same physical row getting claimed, sent, and
counted by more than one worker. **The fix:** the claiming query also
requires `claimed_at IS NULL`; `_record_failure`'s retry path resets
`claimed_at` back to `NULL` when handing a job back to `'pending'`, or a
retried job would become permanently unclaimable after its first attempt.

**Why the two deterministic-simulation tests earlier never caught this:**
they only ever had *one* worker actually calling `claim_and_send` at a
time — a second connection just held a lock from outside, it never called
the function under test concurrently with another caller. The bug needed
two *callers* of `claim_and_send` genuinely overlapping in time to surface
at all. This is the general argument for real concurrency tests
existing alongside simulated ones, not instead of them: simulated tests
are faster, more deterministic, and easier to reason about, but they
verify a narrower slice of behavior than "what happens when this actually
runs concurrently."

**How the bug was actually found — a hand-rolled diagnostic, not a lucky
guess.** The first sign was just a failing assertion
(`sum(results.values()) == job_count` off by 1–3). Ruling out causes
methodically: a bare-SQL reimplementation of the exact same claiming query
was tested standalone first and worked perfectly (proving `SKIP LOCKED`
itself is sound); then the real `claim_and_send` function was tested
standalone and also worked; only *inside pytest*, running the exact same
code, did it fail — and even then, inconsistently, sometimes passing. That
inconsistency (correct one run, wrong the next, same code, same test) is
the signature of a genuine race rather than a deterministic logic error —
a deterministic bug fails the same way every time. Temporarily
instrumenting the actual claiming loop with per-thread ID logging (not
guessing from the outside) turned up the direct evidence: two different
threads' claimed-ID lists shared entries. That's what made the fix
obvious instead of a guess.

**A second, unrelated problem the same debugging pass surfaced: a test
bug in the scraper-concurrency test, mistaken at first for a second real
bug.** `test_concurrent_scrapers_second_one_skips` started a "slow"
thread, slept 0.2s, then started a "fast" thread, expecting the fixed
delay to guarantee ordering. It was flaky — sometimes "slow" reported
`'skipped'`, the opposite of what should be true. A fixed `sleep()` before
starting a second thread is not a synchronization guarantee: thread
*creation* and thread *actually beginning to execute* are different
moments, separated by OS scheduling that isn't bounded by how long you
slept beforehand. Fixed by replacing the guessed delay with a
`threading.Event` that the slow scraper's fake source client sets the
instant `fetch()` is entered — since `run_scrape_cycle` acquires the
advisory lock *before* ever calling `fetch()`, that signal is a genuine
guarantee the lock is already held, not a timing hope.

That fix made the test *deterministic* — but now it failed consistently,
revealing a second, smaller test-design bug: both scrapers write to the
same `scrape_runs` table, and the test tried to attribute a specific row
back to a specific thread using `ORDER BY started_at DESC LIMIT 1`, run
from each thread's own connection. That doesn't work — `started_at` isn't
a per-connection concept, it's just a column value, so both connections
see whichever row is chronologically latest, regardless of which thread
"asks." Since the fast scraper's own `started_at` capture happens *later*
in wall-clock time than the slow scraper's (it starts second) even though
it *finishes* first (it never sleeps), the slow thread's own query
returned the *fast* thread's row. Fixed by not trying to attribute rows to
threads at all — after both join, query all rows for that source and
assert on the set of outcomes (`{'succeeded', 'skipped'}`), which is what
the property actually claims.

**One practical note for anyone re-running this suite:** the concurrent
worker test was briefly stress-tested with 20 threads while chasing this
bug (to make the race trivially reproducible) but dialed back to 6 for the
committed version — enough to exercise genuine concurrency without
meaningfully slowing down routine test runs; connection-open overhead per
thread adds up fast at higher counts.

**Further reading:**
- Postgres row-level locking and what releasing a lock actually does (and
  doesn't) guarantee: https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS
- `threading.Event` (the correct primitive for "wait until this other
  thread reaches a specific point," instead of a guessed `sleep()`): https://docs.python.org/3/library/threading.html#event-objects
- Distinguishing a race condition from a deterministic bug by
  run-to-run variance — general debugging heuristic, not a specific doc
  link: if the same code with the same input sometimes passes and
  sometimes fails, suspect concurrency/timing before suspecting logic.

---

## 32. A real performance cost found while investigating a timing anomaly

While re-running the full suite to confirm the race-condition fix, total
runtime had grown from roughly 30s to nearly 2 minutes — worth
investigating rather than shrugging off, since an unexplained 4x slowdown
could just as easily have been a real regression as it turned out to be
environmental noise plus one genuine inefficiency.

**What it wasn't:** the Postgres container itself (checked via `docker
stats`: idle, low memory, no accumulated connections) and raw connection
latency (measured directly: 30–80ms per `psycopg.connect()`, completely
normal).

**What it was, in part:** several property test files called
`run_migrations(DATABASE_URL)` *inside* the `@given`-decorated function
body (or a helper invoked once per example) — meaning an already-fully-
migrated schema got re-checked up to 100 times per test, once per
generated Hypothesis example, instead of once. Measured directly:
100 redundant calls took 6.8s (68ms each) — real, avoidable cost, not
imagined. Fixed across six files by moving the call to module import
time (runs once when the test file is collected) and removing it from
every per-example code path. This bought back roughly a third of one
slow file's runtime (50s → 34s) on its own.

**What's likely still true after the fix:** the remaining time is
probably just the honest cost of ~100–200 real database round trips per
property test file (multiple inserts per Hypothesis example, times up to
100 examples) — property tests that touch a real database are
fundamentally slower than pure-Python ones, and that's an accepted
trade-off for the correctness guarantee they provide, not a bug to keep
chasing. Knowing *why* the remaining time is spent (rather than leaving it
as an unexplained mystery) is what makes it reasonable to stop optimizing
here.

**Further reading:**
- `docker stats` (container-level resource usage, useful for ruling
  the container in/out as a cause): https://docs.docker.com/reference/cli/docker/stats/
- Hypothesis's own guidance on expensive test setup and reusing
  fixtures/state across examples: https://hypothesis.readthedocs.io/en/latest/database.html

---

## 33. Closing Task 14: real SMTP end-to-end, and Property 13 (14.4, 14.5)

**`test_smtp_end_to_end`** is the single most complete test in this
project: a fixture NVD finding goes through `run_scrape_cycle` (store,
normalize, match, create alert job) and then `claim_and_send` (claim,
deliver via a real `SmtpClient` talking to `conftest.py`'s real fake SMTP
server), and the test asserts on the actual bytes the fake server
received — not on any intermediate return value. It caught one thing
worth remembering while writing it: the fixture CVE record has no
`cisaVulnerabilityName`, so per section 14's documented fallback, the
delivered email's "finding title" is the CVE ID (`CVE-2099-4242`), not the
description text — an assertion against the description would have failed
for a reason unrelated to what the test is actually checking.

**Property 13** runs `run_scrape_cycle` twice against the *same* generated
record and asserts `match_results`/`alert_jobs` counts are identical after
both runs, and `raw_findings.last_seen_at` only ever moves forward. This
is the property that ties together nearly every idempotence guarantee
built earlier in this project — Property 2 (raw finding upsert, section 8),
Property 5 (normalized finding upsert, section 18) — and confirms they
compose correctly end-to-end through the *whole* pipeline, not just
individually.

**Further reading:**
- End-to-end testing vs. unit/integration testing (what each level of the
  pyramid is actually for): https://martinfowler.com/articles/practical-test-pyramid.html

---

## 34. Final checkpoint (Task 15): the core application is complete

`pytest tests/ --hypothesis-seed=0` — the exact command the spec's final
checkpoint calls for, for deterministic first-run reproducibility — passes
all 129 tests. That closes out every core-application task in `tasks.md`
except the two entry-point scripts (12.4, 12.5) and everything
deployment-related (Dockerfiles, CI), which were deliberately handed off
rather than built here.

**What actually got built, in the order the properties were proven, not
the order tasks were numbered:** a migration runner and schema (Task 1);
raw storage with upsert idempotence (3, Property 2); three source clients,
each verified against real fetched data rather than assumed schemas (4);
a full normalization pipeline with three source-specific normalizers and
schema/round-trip/idempotence properties (5, Properties 3–5); seeded
assets with CPEs checked against NVD's live dictionary (9); a three-stage
matcher with a version-range property and a match-count bound (7,
Properties 11–12); alert job creation gated by confidence and a real
schema constraint (8, Properties 6–7); an SMTP client and a worker with
retry/backoff/dead-letter, verified by three properties including one that
found a genuine concurrency bug (11, Properties 8–10); an orchestrator
tying it all together behind an advisory lock, proven via both simulated
and real concurrent racing (12); and finally, integration tests thorough
enough to catch a schema gap that had been silently missing since Task 1
(14).

**The throughline worth remembering, more than any single fact:** almost
every genuinely useful finding in this build came from *verifying against
something real* rather than reasoning from documentation or memory alone —
a live NVD API response revealing the actual CVSS/CPE schema (section 14),
NVD's own CPE dictionary catching a wrong vendor string (section 17), a
`word_similarity` test against real data overturning the spec's literal
wording (section 20), and — the largest example — real concurrent threads
catching a race that two carefully-reasoned single-threaded tests
structurally could not (section 31). Reasoning carefully matters, but it's
not a substitute for checking.

**Study notes index:** 34 sections across this file, each with primary-
source reading links, covering every concept introduced during this build
in the order it was hit. Sections 1–7 cover Task 1 (schema, config,
migrations, property testing fundamentals); 8–18 cover storage, source
clients, and the normalization pipeline; 19–21 cover the matcher; 22–26
cover alerting; 27–34 cover the orchestrator and final integration.

---

## 35. The two entry-point scripts (Tasks 12.4, 12.5)

`src/scraper/scheduler.py` and `src/worker/main.py` are the actual
processes a container would run — everything built before this was a
library of functions something else calls. Both follow the same shape:
load config, run migrations, connect, then loop forever — and both split
that indefinite loop out from `main()` into a separately callable
`run_forever(..., iterations=None)`, specifically so it's testable.

**Why the `iterations` parameter exists at all:** `main()` itself calls
`run_forever()` with no bound, exactly as production needs it to — start
once, run until the process is killed. That's fundamentally untestable
directly (a test calling the real infinite loop would just hang forever).
Splitting the loop body into its own function with an optional bound lets
a test call `run_forever(conn, client, config, iterations=3)` and get a
function that actually returns, while `main()`'s own contract (call it,
it runs forever) is completely unchanged. The alternative — mocking
`time.sleep` to raise after N calls, or running the real `main()` in a
subprocess with a timeout and killing it — would both work, but add real
complexity for a problem this parameter solves directly.

**The worker's poll interval is intentionally asymmetric.** A poll that
finds work loops again *immediately* (no sleep) — if there are 50 pending
jobs, the worker drains them back-to-back rather than trickling one out
every 5 seconds. A poll that finds nothing waits
`_IDLE_POLL_INTERVAL_SECONDS` (5s) before checking again, so an idle
worker doesn't busy-loop hammering the database with empty `SELECT ...
FOR UPDATE SKIP LOCKED` queries. The scraper's loop is simpler by
contrast — it always sleeps the full `SCRAPE_INTERVAL_HOURS` between
cycles regardless of outcome, since scraping is inherently periodic
(there's no equivalent notion of "more scraping work is immediately
available" the way there is for a job queue).

**A test bug caught here was one already seen twice before in this
session:** forgetting to delete `alert_attempts` before `alert_jobs` in a
cleanup block, hitting the exact same foreign-key violation as sections
17 and 21. Third time this specific ordering mistake has appeared across
this build — worth naming as a recurring trap rather than three unrelated
incidents: any cleanup touching `alert_jobs` needs `alert_attempts`
deleted first, every time, because nothing enforces that ordering except
remembering it.

**Further reading:**
- The "bounded loop for testability" pattern in general — not specific to
  this project, but a genuinely reusable technique for anything meant to
  run forever in production: give the loop body its own function with an
  optional iteration/time bound, and let the "forever" caller be the thin
  one-line wrapper.
