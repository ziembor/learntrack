"""OpenID Connect relying party: discovery, authorization URL, code exchange, ID-token validation (ADR-16).

Any provider with discovery works (Entra ID, Google, Okta, the local mock). GitHub does not issue ID
tokens and is not supported here.
"""

import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

# Asymmetric only: never "none", never HS* (which would let the client secret mint tokens).
ALLOWED_ALGS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA")
CACHE_SECONDS = 3600
LEEWAY_SECONDS = 60


class OidcError(Exception):
    """The provider answered, but not in a way we can accept. Message is safe to show the user."""


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str
    email: str | None
    name: str | None
    email_verified: bool = False  # only a verified email may join an organisation (ADR-18)


class OidcClient:
    def __init__(self, http: httpx.AsyncClient, issuer: str, client_id: str, client_secret: str | None,
                 redirect_uri: str, scopes: str, trusted_email_domains: frozenset[str] = frozenset()) -> None:
        self.http = http
        self.issuer = issuer.rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret or None
        self.redirect_uri = redirect_uri
        self.scopes = scopes
        self.trusted_email_domains = trusted_email_domains
        self._meta: dict[str, Any] | None = None
        self._keys: KeySet | None = None
        self._fetched = 0.0

    # ---- discovery ------------------------------------------------------------------
    async def metadata(self, refresh: bool = False) -> dict[str, Any]:
        if refresh or self._meta is None or time.monotonic() - self._fetched > CACHE_SECONDS:
            r = await self.http.get(f"{self.issuer}/.well-known/openid-configuration")
            r.raise_for_status()
            meta = r.json()
            if meta.get("issuer", "").rstrip("/") != self.issuer:
                raise OidcError(f"Provider says its issuer is {meta.get('issuer')!r}, expected {self.issuer!r}.")
            if "S256" not in meta.get("code_challenge_methods_supported", ["S256"]):
                raise OidcError("Provider does not support PKCE S256.")
            jwks = (await self.http.get(meta["jwks_uri"])).raise_for_status().json()
            self._meta, self._keys, self._fetched = meta, KeySet.import_key_set(jwks), time.monotonic()
        return self._meta

    # ---- step 1: send the browser to the provider -------------------------------------
    async def authorization_url(self, state: str, nonce: str, code_challenge: str) -> str:
        meta = await self.metadata()
        query = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": self.scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{meta['authorization_endpoint']}?{urlencode(query)}"

    # ---- step 2: code -> tokens -> verified identity ----------------------------------
    async def exchange(self, code: str, code_verifier: str) -> dict[str, Any]:
        meta = await self.metadata()
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect_uri,
                "code_verifier": code_verifier, "client_id": self.client_id}
        auth = (self.client_id, self.client_secret) if self.client_secret else None
        r = await self.http.post(meta["token_endpoint"], data=form, auth=auth,
                                 headers={"Accept": "application/json"})
        if r.status_code != 200:
            raise OidcError(f"The sign-in provider refused the code ({r.status_code}).")
        tokens = r.json()
        if not tokens.get("id_token"):
            raise OidcError("The sign-in provider returned no ID token.")
        return tokens

    async def verify_id_token(self, id_token: str, nonce: str) -> Identity:
        await self.metadata()
        try:
            token = jwt.decode(id_token, self._keys, algorithms=ALLOWED_ALGS)
        except (JoseError, ValueError):
            # Unknown key id after a key rollover: refetch the JWKS once.
            await self.metadata(refresh=True)
            try:
                token = jwt.decode(id_token, self._keys, algorithms=ALLOWED_ALGS)
            except (JoseError, ValueError) as exc:
                raise OidcError("The ID token signature is not valid.") from exc
        claims = token.claims
        registry = jwt.JWTClaimsRegistry(
            leeway=LEEWAY_SECONDS,
            iss={"essential": True, "value": self.issuer},
            aud={"essential": True, "value": self.client_id},
            sub={"essential": True},
            exp={"essential": True},
            nonce={"essential": True, "value": nonce},
        )
        try:
            registry.validate(claims)
        except JoseError as exc:
            raise OidcError(f"The ID token was rejected ({exc.error}).") from exc
        aud = claims["aud"]
        if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != self.client_id:
            raise OidcError("The ID token was issued to another client (azp).")
        return identity_from_claims(self.issuer, claims, self.trusted_email_domains)


def _is_true(value: Any) -> bool:
    return value is True or (isinstance(value, str) and value.lower() == "true")


def identity_from_claims(issuer: str, claims: dict[str, Any],
                         trusted_email_domains: frozenset[str] = frozenset()) -> Identity:
    """Map validated ID-token claims to an Identity.

    The email counts as verified only when the `email` claim itself is present (never `preferred_username`,
    which Entra fills with the UPN) and the provider vouches for it with either:
      - `email_verified: true` (the OpenID Connect standard: Google, Okta, the mock provider), or
      - `xms_edov: true`, Microsoft Entra's optional claim "email domain owner verified": the email's domain
        is verified by the tenant the account lives in. Entra never sends `email_verified`.

    A provider that sends neither (inbuxa) can be trusted per email domain (ADR-30). An explicit
    `email_verified: false` still wins.
    """
    email = claims.get("email")
    trusted = ("email_verified" not in claims and isinstance(email, str)
               and email.strip().lower().rpartition("@")[2] in trusted_email_domains)
    return Identity(
        issuer=issuer,
        subject=str(claims["sub"]),
        email=email or claims.get("preferred_username"),
        name=claims.get("name"),
        email_verified=bool(email) and (
            _is_true(claims.get("email_verified")) or _is_true(claims.get("xms_edov")) or trusted),
    )
