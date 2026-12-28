"""The Myline client: login, 2FA, session renewal, retries."""

from __future__ import annotations

import asyncio

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.eon_myline.api import (
    EonAuthError,
    EonClient,
    EonConnectionError,
    EonMfaRequired,
    EonReauthRequired,
    TokenSet,
    verify_signature,
)
from custom_components.eon_myline.const import (
    PATH_BALANCE,
    PATH_LOGIN,
    PATH_MFA_LOGIN,
    PATH_MFA_RESEND,
    PATH_REFRESH,
)

from .conftest import MFA_ANSWER, PASSWORD, USER, token_answer, url


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


async def _nosleep(_):
    await asyncio.sleep(0)


def make(hass, token=None, saved=None, clock=None):
    return EonClient(
        async_get_clientsession(hass),
        USER,
        PASSWORD,
        token,
        (saved.append if saved is not None else None),
        clock=clock or Clock(),
        sleep=_nosleep,
    )


def calls(aioclient_mock, path):
    return [c for c in aioclient_mock.mock_calls if str(c[1]).split("?")[0] == url(path)]


async def test_login_mobile(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), json=token_answer())
    saved: list[TokenSet] = []
    clock = Clock()
    client = make(hass, saved=saved, clock=clock)
    token = await client.login()
    assert token.access_token == "acc-1" and token.refresh_token == "ref-1"
    assert token.expires_at == clock.now + 3600 and not token.mfa
    assert saved == [token]
    body = calls(aioclient_mock, PATH_LOGIN["mobile"])[0][2]
    assert body["verify"] == verify_signature(USER)
    assert len(body["verify"]) == 32


async def test_login_falls_back_to_web_on_header_error(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=400, json={"code": "6075"})
    aioclient_mock.post(url(PATH_LOGIN["web"]), json={"accessToken": "web-1", "expiresIn": 1800})
    token = await make(hass).login()
    assert token.flow == "web" and token.access_token == "web-1"


async def test_bad_credentials(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=400, json={"code": "6101"})
    with pytest.raises(EonAuthError):
        await make(hass).login()


async def test_login_server_down(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=503)
    with pytest.raises(EonConnectionError):
        await make(hass).login()


async def test_mfa_login_and_resend(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=400, json=MFA_ANSWER)
    aioclient_mock.post(url(PATH_MFA_RESEND), json={"description": "mfa-uuid-2"})
    aioclient_mock.post(url(PATH_MFA_LOGIN["mobile"]), json=token_answer("acc-m", "ref-m"))
    client = make(hass)
    with pytest.raises(EonMfaRequired) as err:
        await client.login()
    challenge = err.value.challenge
    assert challenge.uuid == "mfa-uuid-1" and challenge.recipient == "t***@example.com"
    await client.resend_mfa(challenge)
    assert challenge.uuid == "mfa-uuid-2"
    token = await client.complete_mfa(challenge, " 123456 ")
    assert token.mfa and token.access_token == "acc-m"
    body = calls(aioclient_mock, PATH_MFA_LOGIN["mobile"])[0][2]
    assert body["uuid"] == "mfa-uuid-2" and body["code"] == "123456"


async def test_mfa_wrong_code(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_MFA_LOGIN["mobile"]), status=400, json={"code": "6055"})
    from custom_components.eon_myline.api import MfaChallenge

    with pytest.raises(EonAuthError):
        await make(hass).complete_mfa(MfaChallenge(uuid="u", flow="mobile"), "1")


def _token(clock, left, mfa=False):
    return TokenSet("acc-old", "ref-old", expires_at=clock.now + left, mfa=mfa)


async def test_fresh_token_is_kept(hass, aioclient_mock):
    clock = Clock()
    client = make(hass, _token(clock, 3000), clock=clock)
    assert (await client.ensure_token()).access_token == "acc-old"
    assert aioclient_mock.call_count == 0


async def test_refresh_before_expiry(hass, aioclient_mock):
    """5 minutes before the end the refresh token renews the session (no login, no 2FA)."""
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), json=token_answer("acc-2", "ref-2"))
    clock = Clock()
    saved: list[TokenSet] = []
    client = make(hass, _token(clock, 200, mfa=True), saved=saved, clock=clock)
    token = await client.ensure_token()
    assert token.access_token == "acc-2" and token.refresh_token == "ref-2"
    assert token.mfa  # still known as a 2FA account
    assert saved[-1] is token
    assert calls(aioclient_mock, PATH_REFRESH["mobile"])[0][2] == {"refreshToken": "ref-old"}
    assert not calls(aioclient_mock, PATH_LOGIN["mobile"])


async def test_refresh_keeps_old_refresh_token(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), json={"access_token": "acc-3"})
    clock = Clock()
    client = make(hass, _token(clock, -10), clock=clock)
    token = await client.ensure_token()
    assert token.access_token == "acc-3" and token.refresh_token == "ref-old"


async def test_web_refresh_used_when_mobile_refused(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), status=401)
    aioclient_mock.post(url(PATH_REFRESH["web"]), json={"accessToken": "acc-w"})
    clock = Clock()
    token = await make(hass, _token(clock, -10), clock=clock).ensure_token()
    assert token.access_token == "acc-w"
    assert calls(aioclient_mock, PATH_REFRESH["web"])[0][2] == {"token": "acc-old"}


async def test_relogin_without_2fa(hass, aioclient_mock):
    """Refresh refused, account without 2FA: log in again with the stored password."""
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), status=401)
    aioclient_mock.post(url(PATH_REFRESH["web"]), status=401)
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), json=token_answer("acc-new"))
    clock = Clock()
    token = await make(hass, _token(clock, -10), clock=clock).ensure_token()
    assert token.access_token == "acc-new"


async def test_2fa_account_asks_user_instead_of_relogin(hass, aioclient_mock):
    """Refresh refused, 2FA account: no background login (it would only e-mail a code)."""
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), status=401)
    aioclient_mock.post(url(PATH_REFRESH["web"]), status=401)
    clock = Clock()
    with pytest.raises(EonReauthRequired):
        await make(hass, _token(clock, -10, mfa=True), clock=clock).ensure_token()
    assert not calls(aioclient_mock, PATH_LOGIN["mobile"])


async def test_account_turned_on_2fa(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), status=401)
    aioclient_mock.post(url(PATH_REFRESH["web"]), status=401)
    aioclient_mock.post(url(PATH_LOGIN["mobile"]), status=400, json=MFA_ANSWER)
    clock = Clock()
    with pytest.raises(EonReauthRequired):
        await make(hass, _token(clock, -10), clock=clock).ensure_token()


async def test_parallel_requests_refresh_once(hass, aioclient_mock):
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), json=token_answer("acc-2"))
    clock = Clock()
    client = make(hass, _token(clock, -10), clock=clock)
    await asyncio.gather(*(client.ensure_token() for _ in range(5)))
    assert len(calls(aioclient_mock, PATH_REFRESH["mobile"])) == 1


async def test_401_renews_and_retries(hass, aioclient_mock):
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMockResponse,
    )

    answers = [401, 200]

    async def side_effect(method, u, data):
        status = answers.pop(0)
        return AiohttpClientMockResponse(method, u, status=status, json={"balance": 1})

    clock = Clock()
    client = make(hass, _token(clock, 3000), clock=clock)
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), json=token_answer("acc-2"))
    aioclient_mock.get(url(PATH_BALANCE), side_effect=side_effect)
    assert await client.invoice_balance("1") == {"balance": 1}
    balance_calls = calls(aioclient_mock, PATH_BALANCE)
    assert len(balance_calls) == 2
    assert balance_calls[1][3]["Authorization"] == "Bearer acc-2"


async def test_401_after_renewal_needs_user(hass, aioclient_mock):
    clock = Clock()
    client = make(hass, _token(clock, 3000), clock=clock)
    aioclient_mock.post(url(PATH_REFRESH["mobile"]), json=token_answer("acc-2"))
    aioclient_mock.get(url(PATH_BALANCE), status=401)
    with pytest.raises(EonReauthRequired):
        await client.invoice_balance("1")
    assert len(calls(aioclient_mock, PATH_REFRESH["mobile"])) == 1


async def test_retry_on_server_error(hass, aioclient_mock):
    clock = Clock()
    client = make(hass, _token(clock, 3000), clock=clock)
    aioclient_mock.get(url(PATH_BALANCE), status=503)
    with pytest.raises(EonConnectionError):
        await client.invoice_balance("1")
    assert len(calls(aioclient_mock, PATH_BALANCE)) == 3


async def test_token_roundtrip():
    token = TokenSet("a", "r", expires_at=5.0, flow="web", mfa=True)
    assert TokenSet.from_dict(token.as_dict()) == token
    assert TokenSet.from_dict({}) is None
    assert TokenSet.from_dict(None) is None
