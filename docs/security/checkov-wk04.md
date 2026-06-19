# W4 Checkov Scan - Output + Triage (Thu lab Part C)

**Learner:** Tilly Edem
**Chosen cloud:** GCP
**Scan command:** `checkov.cmd -d . --framework terraform` (raw output in docs/security/checkov-wk04-output.txt)

## Scan summary

Checkov reported **45 passed, 28 failed, 0 skipped**.

Failed rule IDs:

- CKV_AWS_37
- CKV_AWS_38
- CKV_AWS_39
- CKV_AWS_58
- CKV_GCP_108
- CKV_GCP_109
- CKV_GCP_110
- CKV_GCP_111
- CKV_GCP_12
- CKV_GCP_125
- CKV_GCP_13
- CKV_GCP_20
- CKV_GCP_23
- CKV_GCP_25
- CKV_GCP_51
- CKV_GCP_52
- CKV_GCP_53
- CKV_GCP_54
- CKV_GCP_6
- CKV_GCP_60
- CKV_GCP_61
- CKV_GCP_64
- CKV_GCP_65
- CKV_GCP_66
- CKV_GCP_69
- CKV_GCP_79
- CKV_GCP_84
- CKV2_GCP_13

The AWS findings come from the AWS translation module, not the chosen GCP apply path.

## Prediction vs actual

I correctly predicted **CKV_GCP_64** and **CKV_GCP_65** would fail.

I predicted **CKV_GCP_68**, but the actual scan did not report that exact rule. Instead, it reported related GKE hardening findings including **CKV_GCP_69**, **CKV_GCP_66**, **CKV_GCP_23**, and **CKV_GCP_25**.

The surprising findings were the Cloud SQL PostgreSQL checks. After replacing the generic data placeholder with Cloud SQL, Checkov flagged database hardening issues such as **CKV_GCP_6** for SSL, **CKV_GCP_60** for public IP, and several PostgreSQL logging/audit rules.

## Fixed (>= 1 required)

- **Rule:** CKV_GCP_118
- **Fix:** Added `attribute_condition` to `google_iam_workload_identity_pool_provider.github` so only GitHub tokens from `EdemTilly/Service-Vuln-Monitor-` are trusted.
- **Why:** Restricting the Workload Identity provider to one repository prevents overly broad GitHub OIDC trust.

## Consciously deferred (>= 1 required)

- **Rule:** CKV_GCP_64
- **Deferred because:** Private GKE nodes require additional networking decisions and may introduce NAT/private access complexity. For the lab pilot, I documented it as a production hardening seam rather than blocking the first Terraform module.

- **Rule:** CKV_GCP_60
- **Deferred because:** Removing public IP from Cloud SQL requires private service access/private networking. That is the right production direction, but for this lab I am keeping the managed PostgreSQL seam visible and deferring the private networking work.