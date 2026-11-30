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

- **Invites** and **email-domain mappings** (Organisation page) can join the user to an organisation at their first sign-in. A domain mapping must name this tenant's issuer, `https://login.microsoftonline.com/<tenant-id>/v2.0`.
- **`LEARNTRACK_PLATFORM_ADMINS`** works with that user's email.

It is `false` or absent when the domain isn't verified, for example for some guest accounts (Microsoft's docs: SAML/WS-Fed and Facebook guests never have verified domains). Those users still sign in, into a personal workspace. LearnTrack never treats `preferred_username` (the UPN) as a verified email, even when it looks like one.

Optional: to let only some people sign in, go to **Entra ID → Enterprise applications → LearnTrack → Properties**, set **Assignment required?** to **Yes**, and assign users or groups under **Users and groups**.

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

## Why single tenant

LearnTrack checks that the token issuer equals `OIDC_ISSUER_URL` exactly. The shared multi-tenant endpoints (`common`, `organizations`) report the issuer as a template, `https://login.microsoftonline.com/{tenantid}/v2.0`, and each user's token carries their own tenant's issuer, so no single value matches. Multi-tenant or personal Microsoft account sign-in needs code that checks the issuer per tenant; it isn't supported yet.

## Sources

- [Register an application](https://learn.microsoft.com/entra/identity-platform/quickstart-register-app)
- [Redirect URI restrictions](https://learn.microsoft.com/entra/identity-platform/reply-url) (`http` only for `localhost`; `127.0.0.1` through the manifest)
- [Add credentials](https://learn.microsoft.com/entra/identity-platform/how-to-add-credentials) (secret lifetime)
- [ID token claims](https://learn.microsoft.com/entra/identity-platform/id-token-claims-reference) and [optional claims](https://learn.microsoft.com/entra/identity-platform/optional-claims-reference) (`email`, `preferred_username`, `xms_edov`)
