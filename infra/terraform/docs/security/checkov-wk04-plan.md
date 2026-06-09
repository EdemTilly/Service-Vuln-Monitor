# W4 Checkov Pre-Lab Prediction (P3)

**Learner:** Tilly Edem  
**Chosen cloud:** GCP

## Rules I expect my Part-A module to FAIL (prediction)

1. **CKV_GCP_64** — Ensures GKE clusters are created with private nodes. This is a reasonable default because worker nodes should not receive public IP addresses unless there is a clear operational need.

2. **CKV_GCP_65** — Manages Kubernetes RBAC users with Google Groups for GKE. This is a reasonable default because access to the cluster should be tied to centralized identity groups instead of unmanaged individual access.

3. **CKV_GCP_68** — Ensures Secure Boot for Shielded GKE nodes is enabled. This is a reasonable default because Secure Boot helps protect node integrity by reducing the risk of boot-level tampering.

## After the scan (Thu Part C)
