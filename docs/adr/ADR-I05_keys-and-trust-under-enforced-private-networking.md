# ADR-I05 Design keys and trust anchors around organization-enforced private networking

English | [日本語](./ADR-I05_keys-and-trust-under-enforced-private-networking.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted (changed from observations during deployment) |
| First issued/revised | 2026-11-02/2026-11-07 |
| Related | PRD 14.2 (HG-RES/HG-SOV), 14.4; US-02, US-12, US-18; ADR-B02, ADR-C03 |

This record is for engineers who manage signing keys, Key Vault access or Terraform state. The design assumes that nobody can reach Key Vault or Storage from outside the private network. Keys are therefore created through the Azure management plane, and verifiers fetch public keys over Private Link.

## Context (facts discovered during deployment)

The first design relied on three things: Private Endpoints combined with public access for the operator's IP address only, keys created through the data plane, and public keys stored in environment variables. Deployment exposed three problems:

1. An inherited Azure Policy with the `Modify` effect **disabled public access to Key Vault and Storage** as soon as they were created.
2. The operator's IP address changed on every run because traffic left through shared proxies. An allowlist therefore did not work.
3. Until DNS had propagated, the connection returned a certificate from a guest network.

Banks can impose the same private-only policy. This design therefore treats private-only access as its premise.

## Decision

The [shared invariants](./README.md#shared-invariants) give the bank's worker its keys and trust anchors. This table defines how they are created and resolved:

| Subject | Method |
| --- | --- |
| Bank signing keys (evidence and receipts) | Created through the **ARM management plane** (`Microsoft.KeyVault/vaults/keys`). The key material never leaves the vault. The infrastructure code holds only versioned key IDs |
| Trust registry | The infrastructure code pins the key IDs. Verifiers **fetch public keys from the issuer's Key Vault over Private Link**. A key bundled with a signed artifact is never trusted |
| Receipt verification by the alliance | `Key Vault Crypto Service Encryption User`, on each bank's `receipt-signing` key only. This role can read the public key but cannot sign |
| Kit issuer key | A release key for the MVP, created by azd preprovision (kept in `.azure/`; a CI secret in CI). The infrastructure code pins the public key. Consumers verify the issuer, builder, version and the digest of every file |
| Operator access | None. Evidence is collected through jobs in the VNet and Log Analytics |

### Dedicated Terraform state account

The storage account for Terraform state is separate from the table above. Networking and policy for the banks and the application are untouched.

**Public access, new accounts only.** The opt-in bootstrap allows public access from any IP address for **new state accounts only**. It requires Entra ID authorization for Blob data and turns off Shared Key and anonymous access. For an existing account, neither the bootstrap nor `OPERATOR_IP` changes the network settings.

**Reachable does not mean permitted.** The state contains secrets. Data roles are given only to the operators who provision the environment.

**Checks before success.** The bootstrap and the backend operations check the settings and list the Blobs before they report success or run `terraform init`. If policy has disabled public access, use an approved way of handling the policy or a private route.

## Consequences and validation

**Bank keys, on Azure**

- Evidence was signed with Bank-A's Key Vault and verified with the resolved key. Tampering, re-signing by an attacker and broken references were all detected ([EV-EVIDENCE](../evidence/azure/EV-EVIDENCE.json)).
- The alliance accepted receipts that it had verified with resolved keys.
- Bank-A's attempt to sign with Bank-B's key was `Forbidden` ([EV-ACCESS-CLOUD](../evidence/azure/EV-ACCESS-CLOUD.json)).

**State account**

- [Local tests with a stubbed CLI](../../tests/test_tfstate.py) cover the default settings and the checks that stop on failure.
- A read-only diagnosis on Azure confirmed that policy had disabled public access and that listing failed without a Private Endpoint.
- Provisioning with the new bootstrap is unproven. The observations about bank signing are unchanged.

## Known limitations

- **The kit release key is outside Key Vault.** This is a compromise for the MVP. In production, CI on a private runner signs with a key in Key Vault or Managed HSM, together with GitHub artifact attestations (Sigstore).
- **Verification needs Key Vault once after startup.** After that, the public key is cached. If Key Vault is down, new verifications fail with `UntrustedIssuer`, so the system fails closed.

## Reassessment conditions

- **Policy allows operators to reach the data plane.** Keep this design anyway, and add no access paths for the banks or the application.
- **Kits can be published from CI inside the VNet.** Move the release key to Key Vault.
- **The operator's policy requires private-only access to state.** Reassess the public default, and never bypass the policy ([backend setup and access checks](../../infra/DEPLOY.md#46-backend-access-checks-and-403-troubleshooting)).
