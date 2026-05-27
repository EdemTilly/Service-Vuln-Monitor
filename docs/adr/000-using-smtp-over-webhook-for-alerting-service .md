# 0002 — Use SMTP for alert delivery over webhook

## Status

`proposed`

## Context

The primary user is a solo SOC analyst who needs to be notified when a
vulnerability match is found against their asset inventory. The problem
is choosing a delivery mechanism that fails visibly — if an alert is not
sent, the analyst must know about it without having to check a separate
system. A webhook requires a hosted receiver endpoint and produces silent
failures if that endpoint is down or returns an error, with no built-in
notification to the sender. SMTP, by contrast, generates bounce
notifications and leaves delivery failures in logs, meaning a failed
alert surfaces itself. The approved scope names SMTP delivery failure as
an explicit failure surface — findings left with alerted=false
indefinitely — making visible failure behaviour a hard requirement.

## Decision

> I will use SMTP as the sole alert delivery mechanism. Webhooks will
> not be implemented in the initial service.

## Consequences

- TODO (Thursday)

## Considered options

### Option A — TODO
- **What it is:** TODO
- **Why rejected:** TODO

### Option B — TODO
- **What it is:** TODO
- **Why rejected:** TODO

## Team considerations

- **Solo-pilot scale (today):** TODO
- **Future-team scale (5 people, 18 months):** TODO
- **DORA archetype target:** TODO
- **Future TT team type:** TODO

## Integration seam (W3 -> W4 / W5 pre-vision)

- **Constrains W4 IaC how?** TODO
- **Constrains W5 pipeline how?** TODO