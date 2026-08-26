"""Hosted-mode client for the CLI.

Lets someone install the CLI and review repositories without holding a Gemini or
Groq key of their own: the review runs on the CodeSentinel server using its
provider credentials. The only credential stored locally is the user's own
CodeSentinel session token.

Depends solely on the standard library plus httpx (already required), so hosted
mode works even when the optional analyser extras are not installed.
"""

from __future__ import annotations

import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

DEFAULT_API = "https://code-review-bdn2.vercel.app"
_TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)


class RemoteError(RuntimeError):
    """Raised when the hosted service cannot complete a request."""


def config_dir() -> Path:
    path = Path(os.environ.get("CODESENTRY_HOME", Path.home() / ".codesentry"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _credentials_path() -> Path:
    return config_dir() / "credentials.json"


@dataclass(frozen=True)
class Credentials:
    api_url: str
    access_token: str
    refresh_token: str | None
    email: str | None

    @property
    def masked(self) -> str:
        tail = self.access_token[-4:] if len(self.access_token) > 4 else "****"
        return f"••••{tail}"


def save_credentials(creds: Credentials) -> Path:
    path = _credentials_path()
    payload = {
        "api_url": creds.api_url,
        "access_token": creds.access_token,
        "refresh_token": creds.refresh_token,
        "email": creds.email,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    # Owner-only: this file grants access to the account.
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return path


def load_credentials() -> Credentials | None:
    """Read stored credentials, preferring environment overrides for CI."""
    env_token = os.environ.get("CODESENTRY_TOKEN")
    if env_token:
        return Credentials(
            api_url=os.environ.get("CODESENTRY_API_URL", DEFAULT_API).rstrip("/"),
            access_token=env_token.strip(),
            refresh_token=None,
            email=None,
        )

    path = _credentials_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    token = data.get("access_token")
    if not isinstance(token, str) or not token:
        return None

    return Credentials(
        api_url=str(data.get("api_url") or DEFAULT_API).rstrip("/"),
        access_token=token,
        refresh_token=data.get("refresh_token"),
        email=data.get("email"),
    )


def clear_credentials() -> bool:
    path = _credentials_path()
    if path.exists():
        path.unlink()
        return True
    return False


def login_with_password(api_url: str, supabase_url: str, anon_key: str, email: str, password: str) -> Credentials:
    """Exchange email+password for a Supabase session.

    Only used when the user has set a password on their account; Google-only
    accounts should paste a token from the dashboard instead.
    """
    endpoint = f"{supabase_url.rstrip('/')}/auth/v1/token?grant_type=password"
    try:
        with httpx.Client(timeout=_TIMEOUT) as client:
            response = client.post(
                endpoint,
                headers={"apikey": anon_key, "Content-Type": "application/json"},
                json={"email": email, "password": password},
            )
    except httpx.HTTPError as exc:
        raise RemoteError(f"Could not reach the authentication service: {type(exc).__name__}") from exc

    if response.status_code >= 400:
        raise RemoteError("Sign-in failed. Check the email and password.")

    body = response.json()
    access = body.get("access_token")
    if not isinstance(access, str):
        raise RemoteError("The authentication service returned no access token.")

    return Credentials(
        api_url=api_url.rstrip("/"),
        access_token=access,
        refresh_token=body.get("refresh_token"),
        email=email,
    )


#: Bracketed-paste markers and any other ANSI escape sequence.
#
# zsh and most modern terminals enable bracketed paste, which wraps pasted text
# in ESC[200~ … ESC[201~. A hidden prompt reads those bytes literally, so the
# value fails validation and the trailing marker can leave the read waiting for
# a newline that never arrives — which is exactly the "pressing Enter does
# nothing" symptom.
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-Z\\-_]|\[20[01]~")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def normalise_token(raw: str) -> str:
    """Clean up a pasted token.

    Terminals and clipboards add noise: bracketed-paste escape sequences,
    surrounding quotes, a stray `Bearer ` prefix copied from documentation, and
    whitespace introduced when a long value soft-wraps. A JWT contains none of
    those, so removing them is safe and turns a baffling failure into a success.
    """
    token = _ANSI_ESCAPE.sub("", raw)
    token = _CONTROL_CHARS.sub("", token)
    token = token.strip()

    # Peel wrappers repeatedly: `bearer "<jwt>"` needs the prefix removed before
    # the quotes are reachable, and `"bearer <jwt>"` needs the reverse order.
    for _ in range(3):
        before = token
        token = token.strip().strip("'\"").strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        if token == before:
            break

    # A JWT never contains whitespace; drop any the terminal introduced.
    return "".join(token.split())


def looks_like_jwt(token: str) -> bool:
    """Three non-empty base64url segments separated by dots."""
    parts = token.split(".")
    if len(parts) != 3:
        return False
    return all(p and all(c.isalnum() or c in "-_" for c in p) for p in parts)


def verify(creds: Credentials) -> dict[str, Any]:
    """Check a token and return account details. Fast: no scan, no quota cost."""
    try:
        with httpx.Client(timeout=httpx.Timeout(connect=10.0, read=25.0, write=15.0, pool=10.0)) as client:
            response = client.get(
                f"{creds.api_url}/api/cli/whoami",
                headers={"Authorization": f"Bearer {creds.access_token}"},
            )
    except httpx.HTTPError as exc:
        raise RemoteError(
            f"Could not reach {creds.api_url} ({type(exc).__name__}). "
            "Check the URL with --api-url and your network connection."
        ) from exc

    if response.status_code == 404:
        raise RemoteError(
            f"{creds.api_url} has no /api/cli/whoami endpoint. "
            "The server is running an older build — redeploy it, or pass "
            "--api-url pointing at the current deployment."
        )
    if response.status_code == 401:
        raise RemoteError(
            _message(response)
            or "That token was rejected. Copy a fresh one from Settings -> Command line."
        )
    if response.status_code >= 400:
        raise RemoteError(_message(response) or f"Server returned {response.status_code}.")

    data = response.json()
    if not isinstance(data, dict):
        raise RemoteError("Unexpected response from the server.")
    return data


def review_remote(
    creds: Credentials, repository: str, pr_number: int | None = None
) -> dict[str, Any]:
    """Ask the hosted service to review a repository or pull request."""
    payload: dict[str, Any] = {"repository_url": repository}
    if pr_number:
        payload["pr_number"] = pr_number

    try:
        with httpx.Client(timeout=_TIMEOUT) as client:
            response = client.post(
                f"{creds.api_url}/api/cli/review",
                headers={
                    "Authorization": f"Bearer {creds.access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except httpx.HTTPError as exc:
        raise RemoteError(
            f"Could not reach {creds.api_url}: {type(exc).__name__}. "
            "Check the URL with --api-url, or your network."
        ) from exc

    if response.status_code == 401:
        raise RemoteError("Your session has expired. Run `codesentry login` again.")
    if response.status_code == 403:
        detail = _message(response)
        raise RemoteError(detail or "This account is not approved for scanning yet.")
    if response.status_code == 429:
        raise RemoteError(_message(response) or "Daily scan quota reached.")
    if response.status_code >= 400:
        raise RemoteError(_message(response) or f"Server returned {response.status_code}.")

    data = response.json()
    if not isinstance(data, dict):
        raise RemoteError("Unexpected response from the server.")
    return data


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    parts = [body.get("error"), body.get("message")]
    return " — ".join(str(p) for p in parts if p)
