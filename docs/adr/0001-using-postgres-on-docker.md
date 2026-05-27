# 0001 — TODO(Using Postgres on docker)

## Status

`proposed`

<!-- Lifecycle: proposed → accepted (after Thu lab) → deprecated/superseded (later weeks if revisited). Mon-deliverable: keep `proposed`. -->

## Context
The primary user is a security analyst or security engineer monitoring public sources for threats relevant to their organisation. The problem is that running SQLite in dev and PostgreSQL in prod introduces dialect differences that can cause silent failures at deployment — queries that pass locally break in prod, directly hurting deployment frequency. The approved scope requires three deployable services (scraper, alert dispatcher, migration job) matching against 30–50 versioned assets, with state persisted across scrape cycles. Between the three options — an ORM abstraction layer, versioned migration scripts, or a single database everywhere — Docker with PostgreSQL in both environments is the lowest-friction choice: it adds one setup step upfront and eliminates the dialect problem entirely.


<!--
2–5 sentences. MUST cover:

1. WHO is the user/stakeholder this decision serves? (W3 cohort extension —
   per Outcome 7 / DORA AI Capability #6 user-centric focus). Don't say "the
   user" — name the role + the time-bound need.

2. WHAT problem are you solving? Frame it as a forced choice, not a feature
   ask.

3. WHAT constraints from your W2 approved scope shape the choice?
   (Performance, cost, team size, compliance, persistent-state requirement,
   service-count requirement.)

4. WHAT's the relevant force? (The thing pushing toward Option A or away
   from Option B.)
-->

<TODO: 2–5 sentences. Name the user. Name the problem. Name the constraints.>

## Decision
I will use PostgreSQL via Docker in both dev and prod
<!--
1–2 sentences. State the chosen option. Don't hedge ("we will probably use
X") — pick.
-->

> We will TODO(state your chosen option here).

## Consequences

<!--
Mon-deliverable: SKIP this section. Fill at Thu lab Part A.

Thu lab Part A: ≥ 3 bullets, mix of positive + negative + neutral.
-->

**Positive:**
- TODO

**Negative:**
- TODO

**Neutral:**
- TODO

## Considered options

<!--
Mon-deliverable: SKIP this section. Fill at Thu lab Part A.

Thu lab Part A: ≥ 2 rejected alternatives. One paragraph each.

Format:
### Option A — <name>
- **What it is:** ...
- **Why rejected:** ...

(Rejecting "we considered Microservices vs Monolith" is a non-decision —
those aren't real options for your specific capstone. Your considered
options should be ones a reasonable cohort-mate would have picked.)
-->

### Option A — TODO
- **What it is:** TODO
- **Why rejected:** TODO

### Option B — TODO
- **What it is:** TODO
- **Why rejected:** TODO

## Team considerations

<!--
Mon-deliverable: SKIP this section. Fill at Thu lab Part A.

Thu lab Part A: this section integrates Outcome 1 (Conway/RC at both
scales) AND Outcome 8 (DORA + TT orthogonality). FOUR bullets total.

Outcome 1 — Conway/RC at both scales (you carried these from your
pre-read P2 answer):

1. Solo-pilot scale (you, today) — what does being one person
   constrain or simplify in this decision?
2. Future-team scale (5 people, 18 months) — what seam would you
   want them to own separately, and how does this decision support
   or block that?

Outcome 8 — DORA + TT as orthogonal axes:

3. DORA archetype (target performance profile): which of the 7 DORA
   2025 archetypes is this service trying to hit? Why is the chosen
   option compatible with that archetype?
4. TT team type (future ownership): if a 5-person team owned this,
   which TT team type would they be (stream-aligned / platform /
   enabling / complicated-subsystem)? Why does the chosen option
   support that ownership?

These are FOUR distinct beats, not collapsible. (Mon Block 1 lesson
on DORA-vs-TT orthogonality + Outcome 1 dual-frame requirement.)
-->

- **Solo-pilot scale (today):** TODO — <what does being one person constrain or simplify, given this decision?>
- **Future-team scale (5 people, 18 months):** TODO — <what seam do you want them to own separately, and how does this decision support that?>
- **DORA archetype target:** TODO — <which 7 archetypes profile + why decision supports it>
- **Future TT team type:** TODO — <which 4 types + why decision supports their ownership pattern>

## Integration seam (W3 -> W4 / W5 pre-vision)

<!--
Mon-deliverable: SKIP this section. Fill at Thu lab Part A.

Outcome 5 — the spec requires this seam to be NAMED IN THE ADR (not only
in tradeoffs.md). One sentence per row.

A W3 architecture decision constrains or is constrained by a W4 (Provision
IaC) or W5 (Deliver CI/CD) downstream choice. Naming it now means W4 + W5
build with the constraint visible from day one.

The fuller multi-seam picture lives in `docs/architecture/tradeoffs.md` —
Outcome 5 says THIS ADR must name AT LEAST ONE seam itself.
-->

**At least one of the two below is required. Filling both supports Exemplary.**

- **Constrains W4 IaC how?** TODO — <one sentence; specific Terraform/IaC choice this decision forces or forbids. Example: "RDS module must request `encrypted-at-rest=on`; the unencrypted variant is closed off."> (Or write `N/A` if your seam is purely W5.)
- **Constrains W5 pipeline how?** TODO — <one sentence; specific pipeline choice. Example: "Canary failure-condition SLI must include `db-schema-mismatch` because the managed DB upgrade path has version-skew during canary windows."> (Or write `N/A` if your seam is purely W4.)

---

<!--
PRE-COMMIT CHECKLIST (Thu lab Part A):

- [ ] Status field set (`proposed` for first commit; `accepted` after lab)
- [ ] Context names a CONCRETE user/stakeholder (a role, not "the user")
- [ ] Context shows HOW the decision serves that user (W3 Outcome 7)
- [ ] Decision names a single chosen option (no hedging)
- [ ] Consequences >= 3 bullets covering positive + negative
- [ ] Considered options >= 2 with what-it-is + why-rejected per option
- [ ] Team considerations names ALL FOUR beats — solo-pilot scale,
       future-team scale (Outcome 1 dual-frame), DORA archetype, TT team
       type (Outcome 8 orthogonality) — none collapsed
- [ ] Integration seam names AT LEAST ONE constraint — either W4 IaC OR W5
       pipeline (Outcome 5: one is required; naming both supports
       Peer Review 1 Exemplary)
- [ ] File renamed from `0001-decision.md` to a decision-specific slug
       (e.g., `0001-managed-postgres.md`)

If you can check all 9: you've hit Peer Review 1 Proficient on the ADR axis.
For Exemplary: add a 2nd ADR (stretch SA1) + a fuller multi-seam section
in your tradeoffs.md that ties THIS ADR + your other tradeoffs together
across W4/W5.
-->
