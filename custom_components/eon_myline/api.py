"""Small async client for the E.ON Myline (Romania) API.

Session handling, the part the old integrations got wrong:

* the access token lives about an hour; it is refreshed ``TOKEN_REFRESH_MARGIN``
  seconds before it runs out, with the refresh token (mobile flow) or with the
  access token itself (web flow);
* every new token set is handed to ``on_token_update`` so the integration can
  store it in the config entry: after a Home Assistant restart the session goes
  on from the stored refresh token, without logging in again (and without a new
  2FA code);
* when the refresh is refused, an account without 2FA logs in again on its own
  with the stored e-mail and password;
* an account with 2FA cannot get a code in the background, so the client raises
  :class:`EonReauthRequired` and Home Assistant shows the "re-authenticate"
  card. It never logs in repeatedly in the background (that only floods the
  mailbox with codes).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any

import aiohttp

from .const import (
    API_BASE,
    CODE_BAD_CREDENTIALS,
    CODE_INVALID_HEADER,
    CODE_MFA_REQUIRED,
    FLOW_MOBILE,
    FLOW_WEB,
    MOBILE_SUBSCRIPTION_KEY,
    MOBILE_VERIFY_SECRET,
    PATH_BALANCE,
    PATH_BALANCE_PROSUM,
    PATH_CONTRACT_DETAILS,
    PATH_CONTRACTS,
    PATH_GRAPHIC,
    PATH_INVOICES,
    PATH_LOGIN,
    PATH_METER_HISTORY,
    PATH_METER_INDEX,
    PATH_MFA_LOGIN,
    PATH_MFA_RESEND,
    PATH_PAYMENTS,
    PATH_REFRESH,
    PATH_USER_DETAILS,
    REQUEST_RETRIES,
    REQUEST_TIMEOUT,
    TOKEN_DEFAULT_LIFETIME,
    TOKEN_REFRESH_MARGIN,
    WEB_SUBSCRIPTION_KEY,
)

_LOGGER = logging.getLogger(__name__)

_HEADERS: dict[str, dict[str, str]] = {
    FLOW_MOBILE: {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Ocp-Apim-Subscription-Key": MOBILE_SUBSCRIPTION_KEY,
        "User-Agent": "EON Myline/Android",
        # Since 09.2026 the gateway answers 400 / 6075 without this header.
        "x-client-source": "mylineWeb",
    },
    FLOW_WEB: {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Ocp-Apim-Subscription-Key": WEB_SUBSCRIPTION_KEY,
        "Origin": "https://www.eon.ro",
        "Referer": "https://www.eon.ro/myline/login",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/141.0 Safari/537.36"
        ),
        "x-client-source": "mylineWeb",
    },
}

_RETRY_STATUSES = {429, 500, 502, 503, 504}


class EonError(Exception):
    """Base error."""


class EonConnectionError(EonError):
    """The server could not be reached or kept failing (worth retrying later)."""


class EonApiError(EonError):
    """The server answered with an unexpected error."""

    def __init__(self, message: str, status: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class EonAuthError(EonError):
    """E-mail or password refused."""


class EonReauthRequired(EonError):
    """The session ended and only the user can start a new one (2FA code needed)."""


@dataclass
class MfaChallenge:
    """A pending two-factor login."""

    uuid: str
    flow: str
    type: str = "EMAIL"
    recipient: str = ""
    validity: int = 60


class EonMfaRequired(EonError):
    """The login needs the code E.ON just sent by e-mail / SMS."""

    def __init__(self, challenge: MfaChallenge) -> None:
        super().__init__("two-factor code required")
        self.challenge = challenge


@dataclass
class TokenSet:
    """Tokens of one Myline session (stored in the config entry)."""

    access_token: str
    refresh_token: str | None = None
    token_type: str = "Bearer"
    expires_at: float = 0.0
    flow: str = FLOW_MOBILE
    # True when the account asked for a 2FA code at login: a lost session can
    # then only be restored by the user.
    mfa: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """Serialize for the config entry."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> TokenSet | None:
        """Read a stored token set (None if missing or broken)."""
        if not isinstance(data, dict) or not data.get("access_token"):
            return None
        return cls(
            access_token=str(data["access_token"]),
            refresh_token=data.get("refresh_token"),
            token_type=data.get("token_type") or "Bearer",
            expires_at=float(data.get("expires_at") or 0),
            flow=FLOW_WEB if data.get("flow") == FLOW_WEB else FLOW_MOBILE,
            mfa=bool(data.get("mfa")),
            extra=dict(data.get("extra") or {}),
        )


def verify_signature(username: str) -> str:
    """The ``verify`` field of the mobile login (HMAC-MD5 of the e-mail)."""
    return hmac.new(MOBILE_VERIFY_SECRET.encode(), username.encode(), hashlib.md5).hexdigest()


def _error_code(data: Any) -> str | None:
    if isinstance(data, dict):
        code = data.get("code") or data.get("errorCode")
        if code is not None:
            return str(code)
    return None


class EonClient:
    """Myline API client bound to one account."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        token: TokenSet | None = None,
        on_token_update: Callable[[TokenSet], None] | None = None,
        *,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        base_url: str = API_BASE,
    ) -> None:
        self._session = session
        self._username = username.strip()
        self._password = password
        self._token = token
        self._on_token_update = on_token_update
        self._clock = clock or (lambda: time.time())
        self._sleep = sleep
        self._base = base_url.rstrip("/")
        self._lock = asyncio.Lock()
        self._timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)

    # ------------------------------------------------------------------ token

    @property
    def token(self) -> TokenSet | None:
        """Current token set."""
        return self._token

    def _token_fresh(self) -> bool:
        return (
            self._token is not None
            and self._token.expires_at - TOKEN_REFRESH_MARGIN > self._clock()
        )

    def _store(self, data: dict[str, Any], flow: str, mfa: bool) -> TokenSet:
        access = data.get("access_token") or data.get("accessToken") or data.get("token")
        if not access:
            raise EonApiError("answer without access token")
        lifetime = data.get("expires_in") or data.get("expiresIn") or TOKEN_DEFAULT_LIFETIME
        try:
            lifetime = int(lifetime)
        except (TypeError, ValueError):
            lifetime = TOKEN_DEFAULT_LIFETIME
        previous_refresh = self._token.refresh_token if self._token else None
        self._token = TokenSet(
            access_token=str(access),
            refresh_token=data.get("refresh_token") or data.get("refreshToken") or previous_refresh,
            token_type=data.get("token_type") or data.get("tokenType") or "Bearer",
            expires_at=self._clock() + lifetime,
            flow=flow,
            mfa=mfa,
        )
        if self._on_token_update is not None:
            self._on_token_update(self._token)
        return self._token

    # ------------------------------------------------------------------ http

    async def _post_json(self, path: str, payload: dict[str, Any], flow: str) -> tuple[int, Any]:
        """POST without Authorization (login / refresh / 2FA)."""
        url = f"{self._base}{path}"
        try:
            async with self._session.post(
                url, json=payload, headers=_HEADERS[flow], timeout=self._timeout
            ) as resp:
                try:
                    data = await resp.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError):
                    data = None
                return resp.status, data
        except (TimeoutError, aiohttp.ClientError) as err:
            raise EonConnectionError(f"{path}: {err}") from err

    # ------------------------------------------------------------------ auth

    async def login(self) -> TokenSet:
        """Log in with e-mail and password.

        Raises :class:`EonMfaRequired` when a code was sent, :class:`EonAuthError`
        when the credentials are refused.
        """
        last_error: EonError | None = None
        for flow in (FLOW_MOBILE, FLOW_WEB):
            if flow == FLOW_MOBILE:
                payload: dict[str, Any] = {
                    "username": self._username,
                    "password": self._password,
                    "verify": verify_signature(self._username),
                }
            else:
                payload = {
                    "username": self._username,
                    "password": self._password,
                    "rememberMe": True,
                }
            status, data = await self._post_json(PATH_LOGIN[flow], payload, flow)
            code = _error_code(data)
            if status == 200 and isinstance(data, dict):
                return self._store(data, flow, mfa=False)
            if status == 400 and code == CODE_MFA_REQUIRED:
                raise EonMfaRequired(
                    MfaChallenge(
                        uuid=str(data.get("description") or ""),
                        flow=flow,
                        type=str(data.get("secondFactorType") or "EMAIL"),
                        recipient=str(data.get("secondFactorRecipient") or ""),
                        validity=int(data.get("secondFactorValidity") or 60),
                    )
                )
            if code == CODE_INVALID_HEADER:
                # The gateway refused this client's headers: try the web flow.
                last_error = EonApiError("headers refused", status, code)
                continue
            if code == CODE_BAD_CREDENTIALS or status in (401, 403):
                raise EonAuthError("invalid credentials")
            last_error = EonApiError(f"login failed (HTTP {status})", status, code)
            if status >= 500 or status == 429:
                raise EonConnectionError(str(last_error))
        raise last_error or EonApiError("login failed")

    async def complete_mfa(self, challenge: MfaChallenge, code: str) -> TokenSet:
        """Finish a two-factor login with the received code."""
        payload: dict[str, Any] = {"uuid": challenge.uuid, "code": code.strip()}
        if challenge.flow == FLOW_MOBILE:
            payload.update({"interval": None, "type": None})
        status, data = await self._post_json(
            PATH_MFA_LOGIN[challenge.flow], payload, challenge.flow
        )
        if status == 200 and isinstance(data, dict):
            return self._store(data, challenge.flow, mfa=True)
        if status >= 500 or status == 429:
            raise EonConnectionError(f"2FA failed (HTTP {status})")
        raise EonAuthError("invalid 2FA code")

    async def resend_mfa(self, challenge: MfaChallenge) -> None:
        """Ask E.ON to send the code again."""
        status, data = await self._post_json(
            PATH_MFA_RESEND,
            {
                "uuid": challenge.uuid,
                "secondFactorValidity": None,
                "type": challenge.type,
                "action": "AUTHORIZATION",
                "recipient": None,
            },
            challenge.flow,
        )
        if status != 200:
            raise EonApiError(f"resend failed (HTTP {status})", status)
        if isinstance(data, dict) and data.get("description"):
            challenge.uuid = str(data["description"])

    async def _refresh(self) -> bool:
        token = self._token
        if token is None:
            return False
        attempts: list[tuple[str, dict[str, Any]]] = []
        if token.flow == FLOW_MOBILE and token.refresh_token:
            attempts.append((PATH_REFRESH[FLOW_MOBILE], {"refreshToken": token.refresh_token}))
        attempts.append((PATH_REFRESH[FLOW_WEB], {"token": token.access_token}))
        for path, payload in attempts:
            status, data = await self._post_json(path, payload, token.flow)
            if status == 200 and isinstance(data, dict):
                try:
                    self._store(data, token.flow, mfa=token.mfa)
                except EonApiError:
                    continue
                _LOGGER.debug("Myline session refreshed (%s)", path)
                return True
            _LOGGER.debug("Refresh %s refused: HTTP %s", path, status)
        return False

    async def ensure_token(self, *, force: bool = False) -> TokenSet:
        """Return a usable token: keep, refresh, or log in again."""
        if not force and self._token_fresh():
            assert self._token is not None
            return self._token
        async with self._lock:
            if not force and self._token_fresh():
                assert self._token is not None
                return self._token
            if await self._refresh():
                assert self._token is not None
                return self._token
            if self._token is not None and self._token.mfa:
                # A new login would only e-mail a code nobody can type here.
                raise EonReauthRequired("session expired, 2FA code needed")
            try:
                return await self.login()
            except EonMfaRequired as err:
                raise EonReauthRequired("account now asks for a 2FA code") from err
            except EonAuthError as err:
                raise EonReauthRequired("password refused") from err

    # ------------------------------------------------------------------ data

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self._base}{path}"
        renewed = False
        attempt = 0
        while True:
            token = await self.ensure_token()
            headers = {
                **_HEADERS[token.flow],
                "Authorization": f"{token.token_type} {token.access_token}",
            }
            try:
                async with self._session.get(
                    url, params=params, headers=headers, timeout=self._timeout
                ) as resp:
                    status = resp.status
                    data = await resp.json(content_type=None) if status == 200 else None
            except (TimeoutError, aiohttp.ClientError, ValueError) as err:
                status, data = 0, None
                error: Exception | None = err
            else:
                error = None

            if status == 200:
                return data
            if status == 401 and not renewed:
                renewed = True
                await self.ensure_token(force=True)
                continue
            if status == 401:
                raise EonReauthRequired("token refused after renewal")
            if status == 0 or status in _RETRY_STATUSES:
                attempt += 1
                if attempt >= REQUEST_RETRIES:
                    raise EonConnectionError(f"{path}: {error or f'HTTP {status}'}")
                await self._sleep(2 ** (attempt - 1))
                continue
            raise EonApiError(f"{path}: HTTP {status}", status)

    async def user_details(self) -> dict[str, Any]:
        """Account owner details."""
        data = await self._get(PATH_USER_DETAILS)
        return data if isinstance(data, dict) else {}

    async def contracts(self, collective: str | None = None) -> list[dict[str, Any]]:
        """Contracts of the account (or the sub-contracts of a DUO contract)."""
        params = {"collectiveContract": collective} if collective else None
        data = await self._get(PATH_CONTRACTS, params)
        if isinstance(data, dict):
            data = data.get("list") or data.get("contracts") or []
        return [c for c in data or [] if isinstance(c, dict) and c.get("accountContract")]

    async def invoices_unpaid(self, contract: str) -> list[dict[str, Any]]:
        """Unpaid invoices."""
        data = await self._get(PATH_INVOICES, {"accountContract": contract, "status": "unpaid"})
        if isinstance(data, dict):
            data = data.get("list") or []
        return [i for i in data or [] if isinstance(i, dict)]

    async def invoice_balance(self, contract: str) -> dict[str, Any]:
        """Balance of the contract."""
        data = await self._get(PATH_BALANCE, {"accountContract": contract})
        return data if isinstance(data, dict) else {}

    async def invoice_balance_prosum(self, contract: str) -> dict[str, Any]:
        """Balance of a prosumer contract."""
        data = await self._get(PATH_BALANCE_PROSUM, {"accountContract": contract})
        return data if isinstance(data, dict) else {}

    async def meter_index(self, contract: str) -> dict[str, Any]:
        """Meters, their last index and the reading window."""
        data = await self._get(PATH_METER_INDEX.format(contract=contract))
        return data if isinstance(data, dict) else {}

    async def graphic_consumption(self, contract: str) -> dict[str, Any]:
        """Monthly consumption."""
        data = await self._get(PATH_GRAPHIC.format(contract=contract))
        return data if isinstance(data, dict) else {}

    async def meter_history(self, contract: str) -> dict[str, Any]:
        """Past meter readings, grouped by year."""
        data = await self._get(PATH_METER_HISTORY.format(contract=contract))
        return data if isinstance(data, dict) else {}

    async def contract_details(self, contract: str) -> dict[str, Any]:
        """Details of one (sub-)contract, with the contractual price."""
        data = await self._get(PATH_CONTRACT_DETAILS.format(contract=contract))
        return data if isinstance(data, dict) else {}

    async def payments(self, contract: str, pages: int = 1) -> list[dict[str, Any]]:
        """Payments made for the contract, newest pages first."""
        out: list[dict[str, Any]] = []
        for page in range(1, max(1, pages) + 1):
            data = await self._get(PATH_PAYMENTS, {"accountContract": contract, "page": page})
            if isinstance(data, list):
                out.extend(p for p in data if isinstance(p, dict))
                break
            if not isinstance(data, dict):
                break
            out.extend(p for p in data.get("list") or [] if isinstance(p, dict))
            if not data.get("hasNext"):
                break
        return out
