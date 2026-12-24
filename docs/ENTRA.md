# Sign in with Microsoft Entra ID

This guide registers LearnTrack in Microsoft Entra ID and fills in the three sign-in settings:

| Variable | Value from Entra |
|---|---|
| `OIDC_ISSUER_URL` | `https://login.microsoftonline.com/<Directory (tenant) ID>/v2.0` |
| `OIDC_CLIENT_ID` | the app's **Application (client) ID** |
| `OIDC_CLIENT_SECRET` | the **Value** of a client secret |

LearnTrack signs in with the authorization code flow plus PKCE, as a confidential **Web** client: the API exchanges the code server-side and authenticates with the secret. It asks for the scopes `openid email profile`. See [ADR-16](ADRs/ADR_16_Phase_3_OIDC_Sign_In.md) for the design.

**You need** an account that can register applications in the tenant (by default any member can; otherwise at least the *Application Developer* role), and the address LearnTrack runs at:

| Where LearnTrack runs | Redirect URI to register |
|---|---|
| Container stack, default (`PUBLIC_URL=https://localhost:8443`) | `https://localhost:8443/auth/callback` |
| Container stack on a real host name | `<PUBLIC_URL>/auth/callback`, for example `https://learntrack.example.com/auth/callback` |
| From source with `uv run` (API on port 8000) | `http://localhost:8000/auth/callback`, see [Running from source](#running-from-source) |

Steps 1–4 use the Entra admin center. [Register with Azure CLI](#register-with-azure-cli) does the same steps as a script and also fills in `deploy/.env`.

## 1. Register the application

1. Sign in to the [Microsoft Entra admin center](https://entra.microsoft.com).
2. Go to **Entra ID → App registrations → New registration**.
3. Fill in:
   - **Name:** `LearnTrack` (users see it on the consent screen).
   - **Supported account types:** **Accounts in this organizational directory only (single tenant)**. See [Why single tenant](#why-single-tenant).
   - **Redirect URI:** platform **Web**, and the URI from the table above.
4. Select **Register**.

Choose **Web**, not *Single-page application* or *Mobile and desktop*: only Web lets the server redeem the code with a secret.

## 2. Copy the two IDs

On the app's **Overview** page:

- **Directory (tenant) ID**, a GUID. It goes into the issuer URL: `https://login.microsoftonline.com/<that GUID>/v2.0`.
  Use the GUID, not a domain name such as `contoso.onmicrosoft.com`: the provider always reports its issuer with the GUID, and LearnTrack refuses an issuer that differs from `OIDC_ISSUER_URL` by even one character.
- **Application (client) ID**, a GUID. This is `OIDC_CLIENT_ID`.

## 3. Create a client secret

1. Go to **Certificates & secrets → Client secrets → New client secret**.
2. Enter a description (for example `learntrack-stack`) and an expiry. Entra allows at most 24 months, and Microsoft recommends less than 12.
3. Select **Add**, then copy the **Value** column right away. Entra shows it only once. Don't copy the **Secret ID**; that's only a label.

This value is `OIDC_CLIENT_SECRET`. Note the expiry date: when the secret expires, sign-in stops with "The sign-in provider refused the code (401)". To rotate, create a second secret, put it in the settings, restart the API, then delete the old one.

## 4. Check the token settings

No API permissions need to be added. `openid`, `email` and `profile` are OpenID Connect scopes that Entra asks for at sign-in, and LearnTrack calls no Microsoft API. Users may see a consent screen the first time, unless an admin grants consent for the organisation (**API permissions → Grant admin consent**; the scopes are listed there under *Microsoft Graph* once requested). The default *User.Read* permission can stay or go: LearnTrack doesn't use it.

What LearnTrack takes from the ID token:

| LearnTrack uses | Entra claim | Notes |
|---|---|---|
| The user's identity | `iss` + `sub` | Stable per user and app. |
| Email | `email`, or `preferred_username` (usually the UPN) when there is no `email` | Entra sends `email` only when the user has an email address (the *mail* attribute). |
| Display name | `name` | |
| "Email verified" | `xms_edov` (or the standard `email_verified`) | Entra never sends `email_verified`. Add the optional claim `xms_edov` as below; without it nobody can join an organisation or be Platform Admin. |

**Add the optional claims `email` and `xms_edov`** to the ID token:

1. Go to **Token configuration → Add optional claim**.
2. Select token type **ID**, tick **email** and **xms_edov**, and select **Add**.
3. If Entra asks to turn on the Microsoft Graph email permission, tick it and confirm.

`xms_edov` ("email domain owner verified") is `true` when the email's domain is a verified domain of the tenant the account lives in. LearnTrack then trusts the email, just as it trusts `email_verified: true` from other providers:

- **Invites** and **email-domain mappings** (Organisation page) can bring the user into an organisation: a mapped domain at their first sign-in, an invite once they accept it. A domain mapping must name this tenant's issuer, `https://login.microsoftonline.com/<tenant-id>/v2.0`.
- **`LEARNTRACK_PLATFORM_ADMINS`** works with that user's email.

It is `false` or absent when the domain isn't verified, for example for some guest accounts (Microsoft's docs: SAML/WS-Fed and Facebook guests never have verified domains). Those users still sign in, into a personal workspace. LearnTrack never treats `preferred_username` (the UPN) as a verified email, even when it looks like one.

Optional: to let only some people sign in, go to **Entra ID → Enterprise applications → LearnTrack → Properties**, set **Assignment required?** to **Yes**, and assign users or groups under **Users and groups**.

## Register with Azure CLI

This does steps 1–4 and the `deploy/.env` part of step 5 from a terminal. You need [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) and PowerShell 7 (`pwsh`). Run the blocks one after another **in the same PowerShell window**, from the repository root: they share variables (`$appId`, `$tenantId`, ...).

**a. Sign in** to the tenant that will hold the app. `--allow-no-subscriptions` lets you sign in when the account has no Azure subscription, which this setup doesn't need.

```powershell
az login --tenant <tenant-id or contoso.onmicrosoft.com> --allow-no-subscriptions
```

```powershell
$tenantId = az account show --query tenantId -o tsv; $redirect = "https://localhost:8443/auth/callback"; "Tenant: $tenantId"
```

Change `$redirect` if LearnTrack runs elsewhere (see the table at the top).

**b. Describe the optional claims and scopes** in two small files. The claims are `email` and `xms_edov` (step 4). The scopes are the three that LearnTrack requests, declared on Microsoft Graph (`00000003-…`) so they appear under **API permissions** and admin consent can cover them: `openid` `37f7f235-…`, `email` `64a6cdd6-…`, `profile` `14dad69e-…` (IDs from the [Graph permissions reference](https://learn.microsoft.com/graph/permissions-reference)).

```powershell
$cfg = New-Item -ItemType Directory -Force (Join-Path $env:TEMP "learntrack-entra")
@'
{"idToken": [{"name": "email", "essential": false}, {"name": "xms_edov", "essential": false}]}
'@ | Set-Content -Encoding utf8NoBOM (Join-Path $cfg "claims.json")
@'
[{"resourceAppId": "00000003-0000-0000-c000-000000000000", "resourceAccess": [
  {"id": "37f7f235-527c-4136-accd-4a02d197296e", "type": "Scope"},
  {"id": "64a6cdd6-aab1-4aaf-94b8-3cc8405e90d0", "type": "Scope"},
  {"id": "14dad69e-099b-42c9-810b-d002981feec1", "type": "Scope"}]}]
'@ | Set-Content -Encoding utf8NoBOM (Join-Path $cfg "scopes.json")
```

**c. Register the app** (single tenant, Web redirect URI, optional claims, scopes) and create its service principal, the **Enterprise application** that users sign in to. The admin center creates the service principal by itself; the CLI doesn't.

```powershell
$appId = az ad app create --display-name LearnTrack --sign-in-audience AzureADMyOrg --web-redirect-uris $redirect --optional-claims "@$cfg/claims.json" --required-resource-accesses "@$cfg/scopes.json" --query appId -o tsv; "Application (client) ID: $appId"
```

```powershell
az ad sp create --id $appId --query id -o tsv
```

**d. Create a client secret and write all three variables into `deploy/.env`.** The secret goes straight into the file and is never printed. The script sets six months of validity (Entra allows at most 24, Microsoft recommends under 12). It also removes `COMPOSE_PROFILES`, which in this project only turns on the local mock provider. Azure CLI prints a warning that the output contains credentials; that output is the `$secret` variable, which the script clears at the end.

```powershell
$secret = az ad app credential reset --id $appId --append --display-name learntrack-stack --end-date (Get-Date).AddMonths(6).ToString("yyyy-MM-dd") --query password -o tsv; $envFile = "deploy/.env"; $keep = Get-Content $envFile | Where-Object { $_ -notmatch '^(OIDC_ISSUER_URL|OIDC_CLIENT_ID|OIDC_CLIENT_SECRET|COMPOSE_PROFILES)=' }; $keep + @("OIDC_ISSUER_URL=https://login.microsoftonline.com/$tenantId/v2.0", "OIDC_CLIENT_ID=$appId", "OIDC_CLIENT_SECRET=$secret") | Set-Content -Encoding ascii $envFile; Remove-Variable secret; "deploy/.env updated"
```

Running from source instead of the stack? Print the secret once with `--query password -o tsv` alone, and keep it out of your shell history and screen recordings.

**e. Optional: grant consent for the whole organisation**, so users don't see a consent screen. This needs an admin role (*Cloud Application Administrator* or higher).

```powershell
az ad app permission admin-consent --id $appId
```

**f. Optional: let only assigned users sign in.** Turn on *Assignment required* and assign one user. To assign a group, use the group's object ID as `principalId`. The all-zero `appRoleId` is the default role "User".

```powershell
$spId = az ad sp show --id $appId --query id -o tsv; az ad sp update --id $spId --set appRoleAssignmentRequired=true
```

```powershell
$userId = az ad user show --id pat@contoso.com --query id -o tsv; @{ principalId = $userId; resourceId = $spId; appRoleId = "00000000-0000-0000-0000-000000000000" } | ConvertTo-Json | Set-Content -Encoding utf8NoBOM "$cfg/assign.json"; az rest --method POST --uri "https://graph.microsoft.com/v1.0/servicePrincipals/$spId/appRoleAssignedTo" --body "@$cfg/assign.json" --headers "Content-Type=application/json"
```

**g. Check the registration, then apply it:**

```powershell
az ad app show --id $appId --query "{appId: appId, audience: signInAudience, redirectUris: web.redirectUris, idTokenClaims: optionalClaims.idToken[].name}"
```

```powershell
docker compose -f deploy/docker-compose.yml up -d
```

You should see `AzureADMyOrg`, your redirect URI, and `email` and `xms_edov`. If the local mock provider was running, stop it too: `docker compose -f deploy/docker-compose.yml --profile oidc stop mock-oidc`. Then sign in as in step 6.

**Later:**

| To | Run |
|---|---|
| Find the app again in a new window | `$appId = az ad app list --display-name LearnTrack --query "[0].appId" -o tsv` |
| Also allow running from source | `az ad app update --id $appId --web-redirect-uris https://localhost:8443/auth/callback http://localhost:8000/auth/callback` (the list replaces the old one) |
| See secrets and their expiry | `az ad app credential list --id $appId --query "[].{name: displayName, keyId: keyId, expires: endDateTime}" -o table` |
| Rotate the secret | Run block **d** again (`--append` keeps the old secret working), restart with `up -d`, check sign-in, then `az ad app credential delete --id $appId --key-id <old keyId>` |
| Remove everything | `az ad app delete --id $appId` (also deletes the service principal) |

## 5. Fill in the variables

### Container stack (`deploy/.env`)

Edit `deploy/.env` (made by `pwsh deploy/init-env.ps1`, see the README section *Run the full container stack*):

```
OIDC_ISSUER_URL=https://login.microsoftonline.com/<tenant-id>/v2.0
OIDC_CLIENT_ID=<application-client-id>
OIDC_CLIENT_SECRET=<client-secret-value>
LEARNTRACK_DEV_LOGIN=false
```

- Write the values without quotes. Entra secrets use letters, digits and `~ . _ -`; if one ever contains `$`, write it as `$$`, because compose expands `$` in `.env` files.
- If you used the local mock provider before, delete the line `COMPOSE_PROFILES=oidc` (or stop the mock with `docker compose -f deploy/docker-compose.yml --profile oidc stop mock-oidc`).
- Leave `PUBLIC_URL` matching the redirect URI you registered. With a real host name, change both together.

Apply the change. This recreates the API container with the new settings:

```powershell
docker compose -f deploy/docker-compose.yml up -d
```

`deploy/.env` is git-ignored. Never commit it; the client secret is a password.

### Running from source

Set the same three variables, plus a session key, in the terminal that starts the API (or in a `.env` file at the repository root, which is also git-ignored):

```powershell
$k = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($k); $env:SESSION_ENCRYPTION_KEY = [Convert]::ToBase64String($k); $env:OIDC_ISSUER_URL = "https://login.microsoftonline.com/<tenant-id>/v2.0"; $env:OIDC_CLIENT_ID = "<application-client-id>"; $env:OIDC_CLIENT_SECRET = "<client-secret-value>"; $env:LEARNTRACK_COOKIE_SECURE = "false"; $env:LEARNTRACK_PUBLIC_API_URL = "http://localhost:8000"; $env:LEARNTRACK_UI_URL = "http://localhost:8502"; uv run uvicorn backend.api.app:app --host 127.0.0.1 --port 8000
```

Then start the UI as in the README (`$env:LEARNTRACK_DATA = "api"; uv run streamlit run app_ui/main.py --server.port 8502`) and open **http://localhost:8502**.

Why `localhost` here, when the rest of the README uses `127.0.0.1`: Entra accepts an `http://` redirect URI only for the literal name `localhost`. The portal refuses `http://127.0.0.1:...`. You can add `http://127.0.0.1:8000/auth/callback` by editing `replyUrlsWithType` in the app's **Manifest** and keep the README's `127.0.0.1` addresses; otherwise use `localhost` everywhere, as above. On Windows `localhost` makes each server-side call a few seconds slower.

## 6. Check it

1. Open LearnTrack (https://localhost:8443 for the stack) and select **Sign in**.
2. You land on `login.microsoftonline.com`, sign in, and possibly consent.
3. You come back signed in. The first sign-in creates a personal workspace and opens the first-run wizard.

If it fails, the API log says why:

```powershell
docker compose -f deploy/docker-compose.yml logs --tail 50 backend-api
```

| Symptom | Cause and fix |
|---|---|
| `AADSTS50011` on the Microsoft page: the reply URL doesn't match | The redirect URI is not registered exactly. Compare it with `<PUBLIC_URL>/auth/callback`: scheme, host, port and path. |
| `AADSTS700016`: application not found in the directory | `OIDC_CLIENT_ID` is wrong, or the issuer names another tenant. |
| "Provider says its issuer is …" | `OIDC_ISSUER_URL` is not exactly `https://login.microsoftonline.com/<tenant GUID>/v2.0`. A domain name, `common`, `organizations`, a missing `/v2.0` or the v1 URL all fail. |
| "The sign-in provider refused the code (401)" | The client secret is wrong (often the **Secret ID** was copied instead of the **Value**) or has expired. Check the **Expires** column under **Certificates & secrets**, and create a new one if needed (step 3). |
| "The ID token was rejected (…aud…)" | `OIDC_CLIENT_ID` doesn't match the app the token was issued for. |
| "Sign-in isn't configured yet" | The API didn't get `OIDC_ISSUER_URL`. Run `up -d` after editing `deploy/.env`. |
| Signed in, but into a personal workspace instead of the organisation, or Platform Admin doesn't apply | The ID token had no `email` or no `xms_edov: true`: add both optional claims (step 4), and check that the user's email domain is verified in the tenant. A domain mapping must use exactly the `OIDC_ISSUER_URL` value as its issuer. Platform Admin is re-checked at every sign-in, so signing out and in again is enough. Joining an organisation happens only at a user's **first** sign-in: a user who already has a personal workspace stays there. |

## 7. Test `xms_edov`

Three levels, from no setup at all to your real tenant. The rule they check (`identity_from_claims` in `backend/auth/oidc.py`): an email counts as verified only when the token has an `email` claim **and** either `email_verified: true` or `xms_edov: true`. A verified email is what lets a user join an organisation by invite or domain at their first sign-in, and what makes `LEARNTRACK_PLATFORM_ADMINS` apply.

### a. Unit tests (no Docker, no Entra)

```powershell
uv run pytest -q tests/test_auth.py -k "verified or upn"
```

11 tests should pass. They cover `xms_edov` as a boolean and as the string `"true"`, `false` and absent values, and a `preferred_username` (UPN) with `xms_edov: true`, which must **not** count.

### b. End to end with the local mock provider (no Entra)

The mock accepts any claims you type, so it can send a token shaped like Entra's: an `email` and `xms_edov`, without `email_verified`.

1. Set up the container stack with the mock provider, as in the README section *Run the full container stack*, step 2: `COMPOSE_PROFILES=oidc`, `OIDC_ISSUER_URL=http://oidc.localhost:8090/learntrack`, `OIDC_CLIENT_ID=learntrack-local`, `LEARNTRACK_SEED_DEMO=true`. The demo seed maps the domain `kestrel.example` to that issuer.
2. Start it, or apply the settings: `docker compose -f deploy/docker-compose.yml up -d`.
3. Open https://localhost:8443 in Edge, Chrome or Firefox and select **Sign in**. On the mock's page, enter any user name and paste the claims of one case below. Use a **new email for each case**: joining happens only at a user's first sign-in.

| Case | Claims | Expected |
|---|---|---|
| Entra-like, verified | `{"email": "pat1@kestrel.example", "xms_edov": true, "name": "Pat One"}` | Joins **Kestrel Labs** as a Learner: no first-run wizard, and **Settings → Your data** says "You are a Learner at Kestrel Labs". |
| Entra-like, not verified | `{"email": "pat2@kestrel.example", "name": "Pat Two"}` | A personal workspace and the first-run wizard. |
| UPN only | `{"preferred_username": "pat3@kestrel.example", "xms_edov": true, "name": "Pat Three"}` | A personal workspace: `xms_edov` doesn't make a UPN a verified email. |

Sign out between cases (sidebar). To compare all three in the database:

```powershell
docker compose -f deploy/docker-compose.yml exec postgres-db psql -U migrator_admin -d learntrack -c "select u.email, u.email_verified, t.name as workspace from users u join tenants t on t.id = u.tenant_id where u.email like 'pat_@kestrel.example' order by u.created_at"
```

Expected: `pat1` `t` Kestrel Labs; `pat2` `f` and `pat3` `f`, each in their own workspace.

**Platform Admin:** add `LEARNTRACK_PLATFORM_ADMINS=pat4@kestrel.example` to `deploy/.env` and run `up -d`. Sign in with `{"email": "pat4@kestrel.example", "xms_edov": true}`: the **Platform** page appears in the sidebar. Sign out, then sign in as the same user (same user name) with `{"email": "pat4@kestrel.example"}`: the page is gone. The verified flag is re-read at every sign-in.

### c. With your Entra tenant

After steps 1–6 (including the optional claims `email` and `xms_edov` from step 4):

1. **Check the user you test with.** The `email` claim comes from the user's *mail* attribute, and `xms_edov` is true only when that address's domain is a verified domain of the tenant:

   ```powershell
   az ad user show --id <user@contoso.com> --query "{mail: mail, upn: userPrincipalName}"
   ```

   ```powershell
   az rest --method GET --uri "https://graph.microsoft.com/v1.0/organization" --query "value[0].verifiedDomains[].name"
   ```

   `mail` must be set, and its domain must be in the second list. A user without a mailbox often has no `mail`; give them one, or test with another user.
2. **Platform Admin** is the quickest proof. Put that user's `mail` in `LEARNTRACK_PLATFORM_ADMINS` in `deploy/.env`, run `up -d`, and sign in. The **Platform** page in the sidebar means LearnTrack accepted `xms_edov`.
3. **Check what was stored:**

   ```powershell
   docker compose -f deploy/docker-compose.yml exec postgres-db psql -U migrator_admin -d learntrack -c "select u.email, u.email_verified, t.name as workspace from users u join tenants t on t.id = u.tenant_id where u.oidc_issuer like 'https://login.microsoftonline.com/%' order by u.created_at desc limit 5"
   ```

   `email_verified` = `t` for that user means the token carried `email` and `xms_edov: true`. `f` means one of them was missing: check step 4 (both optional claims, token type **ID**) and point 1 above, then sign out and in again. The flag is updated at every sign-in.
4. **Domain join (optional).** As the Platform Admin from point 2, open **Platform** and create an organisation. Set **Email domain** to one of the tenant's verified domains and **Sign-in provider issuer** to exactly the `OIDC_ISSUER_URL` value. (An existing organisation's Tenant Admin can add the same under **Organisation → Sign-in & invites → Email domains**.) A user from that domain who has **never** signed in to LearnTrack then joins it as a Learner at their first sign-in. Users who already signed in keep their personal workspace.

The test users from levels b and c stay in the stack's database. Remove them with `docker compose -f deploy/docker-compose.yml down -v` only if you also want to lose all other data; otherwise leave them.

## Why single tenant

LearnTrack checks that the token issuer equals `OIDC_ISSUER_URL` exactly. The shared multi-tenant endpoints (`common`, `organizations`) report the issuer as a template, `https://login.microsoftonline.com/{tenantid}/v2.0`, and each user's token carries their own tenant's issuer, so no single value matches. Multi-tenant or personal Microsoft account sign-in needs code that checks the issuer per tenant; it isn't supported yet.

## Sources

- [Register an application](https://learn.microsoft.com/entra/identity-platform/quickstart-register-app)
- [Redirect URI restrictions](https://learn.microsoft.com/entra/identity-platform/reply-url) (`http` only for `localhost`; `127.0.0.1` through the manifest)
- [Add credentials](https://learn.microsoft.com/entra/identity-platform/how-to-add-credentials) (secret lifetime)
- [ID token claims](https://learn.microsoft.com/entra/identity-platform/id-token-claims-reference) and [optional claims](https://learn.microsoft.com/entra/identity-platform/optional-claims-reference) (`email`, `preferred_username`, `xms_edov`)
