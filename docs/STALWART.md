# Sign in with Stalwart

[Stalwart](https://stalw.art) is a mail and collaboration server with a built-in OAuth 2.0 authorization server that is also an OpenID Connect provider. LearnTrack can use it like any other OIDC provider: people sign in with their mail account.

> **Not tested yet.** This guide is based on Stalwart's documentation (pages listed under [Sources](#sources)) and on what LearnTrack's API requires. Nobody has signed in to LearnTrack through a real Stalwart server yet. Points the documentation leaves open are marked **Check**.

You fill in the same three settings as for any provider:

| Variable | Value from Stalwart |
|---|---|
| `OIDC_ISSUER_URL` | The server's public URL, e.g. `https://mail.example.com`. It must equal the `issuer` in Stalwart's discovery document, character for character. |
| `OIDC_CLIENT_ID` | The `client_id` returned when LearnTrack is registered. |
| `OIDC_CLIENT_SECRET` | The `client_secret` returned with it (confidential client), or empty (public client). |

## What LearnTrack needs, and what Stalwart offers

| LearnTrack's API needs | Stalwart, per its documentation |
|---|---|
| Discovery at `<issuer>/.well-known/openid-configuration` | Yes. The issuer is the server's public https URL; without one configured, Stalwart uses the request's host. |
| Authorization code flow with PKCE S256 | Yes. `response_type=code` is the only browser flow, and PKCE accepts S256 only (it is required for clients without a secret). |
| The client secret sent with HTTP Basic | Yes: `client_secret_basic`, as well as `client_secret_post` and `none` (public clients). |
| An asymmetrically signed ID token | Yes: ES256 by default (a P-256 key generated at installation). ES384, PS256/384/512 and RS256/384/512 are also possible. **Don't choose HS256/384/512**: the JWKS is then empty, and LearnTrack refuses HMAC-signed tokens. |
| `sub`, `aud` = client id, `nonce`, `exp` | Yes. `sub` is the account id. |
| `email` | Yes: the account's primary address. `preferred_username` is the account name. |
| `name` | **No**, not in the ID token. LearnTrack's first-run wizard asks for a display name instead. |
| `email_verified` (to join organisations, or be Platform Admin) | **No**, not in the ID token. See [Limitation](#limitation-no-verified-email). |
| Scopes `openid email profile` | Stalwart knows `openid` and ignores unknown scopes such as `email` and `profile`, and still returns the email with `openid`. **Check:** if your Stalwart rejects them instead, set `LEARNTRACK_OIDC_SCOPES=openid`. |

Endpoints, for reference. LearnTrack finds all of them through discovery, so you never enter them:

| Endpoint | Path |
|---|---|
| Discovery | `/.well-known/openid-configuration` |
| Authorization (sign-in page) | `/login` |
| Token | `/auth/token` |
| Keys (JWKS) | `/auth/jwks.json` |
| Userinfo | `/auth/userinfo` |
| Logout | `/auth/logout` |
| Client registration | `/auth/register` |

## 1. Check the Stalwart server

1. **Your version provides an OpenID Connect provider.** The documentation doesn't say which release added it. Open the discovery document:

   ```powershell
   Invoke-RestMethod https://mail.example.com/.well-known/openid-configuration | Select-Object issuer, authorization_endpoint, token_endpoint, jwks_uri, id_token_signing_alg_values_supported, code_challenge_methods_supported, token_endpoint_auth_methods_supported
   ```

   You should see an `issuer`, `S256`, `client_secret_basic`, and an algorithm such as `ES256` or `RS256`. A 404 means this Stalwart version has no OpenID Connect provider.
2. **The `issuer` is the address people use.** If it shows an internal host name, set the server's public URL in Stalwart's settings. **Check:** the setting's name is not on the documentation pages read for this guide; see Stalwart's general server settings.
3. **The signing algorithm is asymmetric.** In the web admin: **Settings → Authentication → OIDC Provider**, `signatureAlgorithm`. Keep the default `es256`, or use `rs256`. Changing the key or the algorithm invalidates ID tokens already issued.

## 2. Register LearnTrack as a client

The redirect URI is `<PUBLIC_URL>/auth/callback`: `https://localhost:8443/auth/callback` for the container stack with its defaults.

### Option A: confidential client with a secret (recommended)

LearnTrack's API exchanges the code on the server, so it can keep a secret. Register through Stalwart's client registration endpoint. Registering a confidential client must be authenticated, for example with an API key that has the `sysOAuthClientCreate` permission.

```powershell
$body = @{ client_name = "LearnTrack"; redirect_uris = @("https://localhost:8443/auth/callback"); token_endpoint_auth_method = "client_secret_basic"; grant_types = @("authorization_code"); response_types = @("code"); scope = "openid" } | ConvertTo-Json
```

```powershell
$client = Invoke-RestMethod -Method Post -Uri https://mail.example.com/auth/register -Headers @{ Authorization = "Bearer <api-key>" } -ContentType "application/json" -Body $body; $client.client_id
```

- **Check:** the documentation names the permission but not the exact form of the `Authorization` header for an API key. `Bearer <api-key>` is an assumption.
- The response contains `client_id` and `client_secret`. **The secret is shown only once** (Stalwart stores it hashed). It doesn't expire (`client_secret_expires_at: 0`).
- Write it straight into `deploy/.env` (next step) instead of printing it. Afterwards, run `Remove-Variable client`.

Stalwart's web admin also manages clients, under **Management → Directory → OAuth Clients**, and so does `stalwart-cli create OAuthClient`, with fields such as `clientId` and `redirectUris`. **Check:** the documentation doesn't say whether that path creates a client secret.

### Option B: public client, no secret

Register with `"token_endpoint_auth_method": "none"`. Stalwart returns a `client_id` starting with `swc1.` and no secret, and then requires PKCE, which LearnTrack always sends. Leave `OIDC_CLIENT_SECRET` empty. This works, but anyone who knows the client ID can start a sign-in to LearnTrack's redirect URI, so prefer option A for a shared deployment.

Redirect URIs registered this way must be `https`, loopback, or a private-use scheme. Loopback URIs match any port.

## 3. Fill in the variables

### Container stack (`deploy/.env`)

```
OIDC_ISSUER_URL=https://mail.example.com
OIDC_CLIENT_ID=<client_id>
OIDC_CLIENT_SECRET=<client_secret, or empty for option B>
LEARNTRACK_DEV_LOGIN=false
```

To write them straight from the registration result in step 2, run this in the same PowerShell window, from the repository root:

```powershell
$envFile = "deploy/.env"; $keep = Get-Content $envFile | Where-Object { $_ -notmatch '^(OIDC_ISSUER_URL|OIDC_CLIENT_ID|OIDC_CLIENT_SECRET|COMPOSE_PROFILES)=' }; $keep + @("OIDC_ISSUER_URL=https://mail.example.com", "OIDC_CLIENT_ID=$($client.client_id)", "OIDC_CLIENT_SECRET=$($client.client_secret)") | Set-Content -Encoding ascii $envFile; Remove-Variable client; "deploy/.env updated"
```

This also removes `COMPOSE_PROFILES=oidc` (the local mock provider). If the mock was running, stop it: `docker compose -f deploy/docker-compose.yml --profile oidc stop mock-oidc`. Then apply:

```powershell
docker compose -f deploy/docker-compose.yml up -d
```

### Running from source

Set the same variables, plus `SESSION_ENCRYPTION_KEY`, `LEARNTRACK_COOKIE_SECURE=false` and the browser-facing URLs, as in the README section *Sign in with OIDC*. With option B and a loopback redirect URI, `http://127.0.0.1:8000/auth/callback` is accepted. With option A, register that URI as well. **Check:** whether Stalwart accepts plain `http` loopback URIs for confidential clients.

## 4. Reachability: one URL for the browser and the API

The issuer URL must work from both sides:
- **the browser** goes to Stalwart's `/login` page;
- **the API** fetches discovery, the keys and the token over the network. In the container stack that is the `backend-api` container, which has outbound internet access.

| Where Stalwart runs | Works as is? |
|---|---|
| A server with a public host name and a certificate from a public CA | Yes. |
| A server with an internal CA or a self-signed certificate | Not as is: the API verifies certificates against the public CA bundle and refuses the connection. Use a certificate from a public CA (Stalwart supports ACME), or add the CA to the API container's trust store. |
| The same machine as LearnTrack, in Docker | Not as is. Inside a container, `localhost` is the container itself, so the issuer needs a name that resolves to Stalwart on both sides, like the stack's mock provider (`oidc.localhost` in `deploy/docker-compose.yml`, see ADR-19). That isn't set up for Stalwart. |

## 5. Sign in

Open LearnTrack and select **Sign in**. You land on Stalwart's `/login` page, sign in with a mail account (Stalwart may show a consent page), and come back signed in. The first sign-in creates a personal workspace and opens the first-run wizard, which asks for a display name because Stalwart sends no `name`.

The API log shows why a sign-in failed:

```powershell
docker compose -f deploy/docker-compose.yml logs --tail 50 backend-api
```

| Symptom | Likely cause |
|---|---|
| "Provider says its issuer is …" | `OIDC_ISSUER_URL` differs from the discovery `issuer`. Use the value from step 1 exactly. |
| "OIDC discovery failed" | The API can't reach Stalwart, or doesn't trust its certificate (step 4). |
| Stalwart reports a redirect URI mismatch | The registered redirect URI isn't exactly `<PUBLIC_URL>/auth/callback`. |
| Stalwart reports an invalid scope | Set `LEARNTRACK_OIDC_SCOPES=openid` for the API. |
| "The sign-in provider refused the code (401)" | Wrong client secret, or a public client registered while a secret is set (or the other way round). |
| "The ID token signature is not valid" | Stalwart signs with HS256. Switch to `es256` or `rs256` (step 1). |

Sign-out ends only the LearnTrack session. Stalwart's `/auth/logout` ends no Stalwart session either, so the next **Sign in** may go through without asking for the password again.

## Limitation: no verified email

LearnTrack trusts an email only when the provider says it's verified: `email_verified: true`, or Entra's `xms_edov` (ADR-18). Stalwart's ID token carries neither, so today, with Stalwart:

- everyone gets a **personal workspace**: invites and email-domain mappings never join them to an organisation;
- **`LEARNTRACK_PLATFORM_ADMINS` doesn't apply** to Stalwart users.

The email in a Stalwart token is the account's own mailbox on a server you run, so trusting it is reasonable. Doing that would take a code change: a per-deployment setting that marks this issuer's emails as verified. It hasn't been made.

## Sources

Stalwart documentation, read on 2026-11-30:
- [Authentication overview](https://stalw.art/docs/auth/)
- [OpenID Connect](https://stalw.art/docs/auth/oauth/openid-connect/)
- [Endpoints](https://stalw.art/docs/auth/oauth/endpoints/)
- [Registering clients](https://stalw.art/docs/auth/oauth/register-client/)
- [Authorization](https://stalw.art/docs/auth/oauth/authorization/)
- [Tokens](https://stalw.art/docs/auth/oauth/tokens/)
- [Scopes](https://stalw.art/docs/auth/oauth/scopes/)

Not to be confused with [Stalwart's OIDC directory](https://stalw.art/docs/auth/directories/oidc/), where Stalwart itself signs in through an external provider.
