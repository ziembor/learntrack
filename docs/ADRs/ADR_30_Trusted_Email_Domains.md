# ADR-30: Listed email domains count as verified for a provider that does not say

| Field | Value |
|---|---|
| Status | Proposed |
| Date | 2026-12-26 |
| Deciders | Project owner |
| Related | Adds to the verified-email rule of ADR-18; ADR-16 (sign-in), ADR-24 (email domains), ADR-28 (invites) |

## Context
A deployment moved its sign-in from Stalwart to inbuxa. inbuxa 2026.12.24 puts `email` in the ID token but no `email_verified`. LearnTrack therefore treats every address as unverified: nobody gets the Platform Admin role, invites are not offered and approved domains join nobody.

## Discussion
- **Question raised:** how should LearnTrack trust these addresses?
  - **Outcome:** the project owner asked for LearnTrack to trust inbuxa email addresses.
- **Technical points:** proposed by the assistant; the project owner has not discussed them yet.
  - Options: trust every address from the configured issuer, or only listed domains. Listed domains were chosen, so that an address outside the mail server's own domains never gains a role.
  - The setting is off by default. Domains match exactly, without subdomains.
  - An explicit `email_verified: false` is respected.

## Decision
`LEARNTRACK_OIDC_TRUSTED_EMAIL_DOMAINS` lists email domains. An `email` claim in one of them counts as verified when the token has no `email_verified` claim.

## Consequences
- Positive: Platform Admin, invites and domain joining work with inbuxa.
- Negative / trade-offs: LearnTrack relies on the provider not letting people choose their own address in those domains. It must not be set for a provider that does, such as Microsoft Entra ID, where `email` can be edited by another tenant's administrator.

## Follow-ups
- Remove the setting from a deployment if inbuxa starts sending `email_verified`.
