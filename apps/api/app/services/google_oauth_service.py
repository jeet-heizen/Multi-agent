from __future__ import annotations

import anyio
import base64
import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta

from jose import JWTError, jwt

from app.core.settings import settings

logger = logging.getLogger(__name__)
from app.db.client import prisma
from app.utils.crypto import decrypt_str, derive_aes256_key, encrypt_str

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.labels",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar",
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
]


# ---------------------------------------------------------------------------
# PKCE helpers
# ---------------------------------------------------------------------------

def _generate_pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, code_challenge) using S256 method."""
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode()).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return code_verifier, code_challenge


# ---------------------------------------------------------------------------
# State token helpers (CSRF protection across OAuth redirect)
# ---------------------------------------------------------------------------

def create_oauth_state_token(*, user_id: str, code_verifier: str) -> str:
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    payload = {
        "sub": user_id,
        "type": "google_oauth_state",
        "exp": int(expires_at.timestamp()),
        "cv": code_verifier,
    }
    return jwt.encode(payload, settings.APP_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def verify_oauth_state_token(state: str) -> tuple[str, str]:
    """Verify state JWT and return (user_id, code_verifier). Raises ValueError on failure."""
    try:
        payload = jwt.decode(
            state,
            settings.APP_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require_sub": True},
        )
    except JWTError as exc:
        raise ValueError("Invalid or expired OAuth state") from exc

    if payload.get("type") != "google_oauth_state":
        raise ValueError("Wrong token type")

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise ValueError("Missing user_id in state")

    cv = payload.get("cv")
    if not isinstance(cv, str) or not cv:
        raise ValueError("Missing code_verifier in state")

    return sub, cv


# ---------------------------------------------------------------------------
# OAuth flow helpers
# ---------------------------------------------------------------------------

def _build_flow():
    import os
    # Required for OAuth over plain HTTP (localhost dev). Safe to set globally.
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

    from google_auth_oauthlib.flow import Flow
    return Flow.from_client_config(
        client_config={
            "web": {
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [settings.GOOGLE_REDIRECT_URI],
            }
        },
        scopes=SCOPES,
        redirect_uri=settings.GOOGLE_REDIRECT_URI,
    )


def get_authorization_url(*, user_id: str) -> str:
    """Return the Google OAuth consent URL for the given user."""
    code_verifier, code_challenge = _generate_pkce_pair()
    flow = _build_flow()
    state = create_oauth_state_token(user_id=user_id, code_verifier=code_verifier)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
        code_challenge=code_challenge,
        code_challenge_method="S256",
    )
    return auth_url


# ---------------------------------------------------------------------------
# Token exchange and storage
# ---------------------------------------------------------------------------

async def exchange_code_and_store(*, code: str, state: str) -> str:
    """Exchange OAuth code for tokens, store encrypted. Returns user_id."""
    user_id, code_verifier = verify_oauth_state_token(state)

    def _exchange():
        import os
        # Allow HTTP redirect URIs for local development (oauthlib strict check)
        os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")
        # Google normalises scope aliases (e.g. "email" → full URI); allow that.
        os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

        cid = settings.GOOGLE_CLIENT_ID or ""
        csec = settings.GOOGLE_CLIENT_SECRET or ""
        logger.info(
            "OAuth exchange — client_id: %s...%s  secret: %s...%s  redirect_uri: %s",
            cid[:12], cid[-6:],
            csec[:6], csec[-4:],
            settings.GOOGLE_REDIRECT_URI,
        )

        from googleapiclient.discovery import build as google_build
        flow = _build_flow()
        flow.fetch_token(code=code, code_verifier=code_verifier)
        creds = flow.credentials

        service = google_build("oauth2", "v2", credentials=creds)
        info = service.userinfo().get().execute()
        google_email = info.get("email", "")

        return creds, google_email

    creds, google_email = await anyio.to_thread.run_sync(_exchange)

    await _store_tokens(
        user_id=user_id,
        google_email=google_email,
        access_token=creds.token,
        refresh_token=creds.refresh_token or "",
        expires_at=creds.expiry,
        scope=" ".join(SCOPES),
    )
    return user_id


# ---------------------------------------------------------------------------
# Credential retrieval with auto-refresh
# ---------------------------------------------------------------------------

async def get_credentials(*, user_id: str):
    """Return valid google.oauth2.credentials.Credentials or None if not connected."""
    from google.oauth2.credentials import Credentials

    token_row = await prisma.googleoauthtoken.find_unique(where={"userId": user_id})
    if token_row is None:
        return None

    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    access_token = decrypt_str(key=aes_key, packed_b64=token_row.encryptedAccessToken)
    refresh_token = decrypt_str(key=aes_key, packed_b64=token_row.encryptedRefreshToken)

    # google-auth's utcnow() helper returns a naive datetime, so we normalise
    # stored expiry timestamps to be naive UTC as well to avoid naive/aware
    # comparison issues when checking creds.expired.
    expiry = token_row.accessTokenExpiresAt
    if expiry is not None and expiry.tzinfo is not None:
        expiry = expiry.replace(tzinfo=None)

    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        scopes=SCOPES,
        expiry=expiry,
    )

    if creds.expired and creds.refresh_token:
        def _refresh():
            from google.auth.transport.requests import Request
            creds.refresh(Request())

        await anyio.to_thread.run_sync(_refresh)
        await _store_tokens(
            user_id=user_id,
            google_email=token_row.googleEmail,
            access_token=creds.token,
            refresh_token=creds.refresh_token or refresh_token,
            expires_at=creds.expiry,
            scope=token_row.scope,
        )

    return creds


# ---------------------------------------------------------------------------
# App-level sender credentials (for send_email_from_app)
# ---------------------------------------------------------------------------

async def get_app_sender_credentials():
    """Return credentials for APP_GMAIL_SENDER, or None if not connected."""
    from google.oauth2.credentials import Credentials

    token_row = await prisma.googleoauthtoken.find_first(
        where={"googleEmail": settings.APP_GMAIL_SENDER}
    )
    if token_row is None:
        return None

    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    access_token = decrypt_str(key=aes_key, packed_b64=token_row.encryptedAccessToken)
    refresh_token = decrypt_str(key=aes_key, packed_b64=token_row.encryptedRefreshToken)

    expiry = token_row.accessTokenExpiresAt
    if expiry is not None and expiry.tzinfo is not None:
        expiry = expiry.replace(tzinfo=None)

    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        scopes=SCOPES,
        expiry=expiry,
    )

    if creds.expired and creds.refresh_token:
        def _refresh():
            from google.auth.transport.requests import Request
            creds.refresh(Request())

        await anyio.to_thread.run_sync(_refresh)
        await _store_tokens(
            user_id=token_row.userId,
            google_email=token_row.googleEmail,
            access_token=creds.token,
            refresh_token=creds.refresh_token or refresh_token,
            expires_at=creds.expiry,
            scope=token_row.scope,
        )

    return creds


# ---------------------------------------------------------------------------
# Status check
# ---------------------------------------------------------------------------

async def get_google_status(*, user_id: str) -> dict[str, object]:
    token_row = await prisma.googleoauthtoken.find_unique(where={"userId": user_id})
    if token_row is None:
        return {"connected": False, "email": None}
    return {"connected": True, "email": token_row.googleEmail}


# ---------------------------------------------------------------------------
# Revoke and disconnect
# ---------------------------------------------------------------------------

async def disconnect_google(*, user_id: str) -> None:
    token_row = await prisma.googleoauthtoken.find_unique(where={"userId": user_id})
    if token_row is None:
        return

    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    access_token = decrypt_str(key=aes_key, packed_b64=token_row.encryptedAccessToken)

    import httpx
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            await client.post(
                "https://oauth2.googleapis.com/revoke",
                params={"token": access_token},
            )
    except Exception:
        pass

    await prisma.googleoauthtoken.delete(where={"id": token_row.id})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

async def _store_tokens(
    *,
    user_id: str,
    google_email: str,
    access_token: str,
    refresh_token: str,
    expires_at: datetime | None,
    scope: str,
) -> None:
    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    enc_access = encrypt_str(key=aes_key, plaintext=access_token)
    enc_refresh = encrypt_str(key=aes_key, plaintext=refresh_token)
    expiry = expires_at or datetime.now(UTC)
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)

    existing = await prisma.googleoauthtoken.find_unique(where={"userId": user_id})
    if existing is None:
        await prisma.googleoauthtoken.create(data={
            "userId": user_id,
            "googleEmail": google_email,
            "encryptedAccessToken": enc_access,
            "encryptedRefreshToken": enc_refresh,
            "accessTokenExpiresAt": expiry,
            "scope": scope,
        })
    else:
        await prisma.googleoauthtoken.update(
            where={"id": existing.id},
            data={
                "googleEmail": google_email,
                "encryptedAccessToken": enc_access,
                "encryptedRefreshToken": enc_refresh,
                "accessTokenExpiresAt": expiry,
                "scope": scope,
            },
        )
