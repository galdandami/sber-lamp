"""Обмен SberID access_token на companion (smarthome) token.

Endpoint: GET `<companion_base>/v13/smarthome/token` с Bearer SberID + User-Agent.
Этот companion-токен — то, чем подписываются ВСЕ запросы к gateway.

Реальный production endpoint (подтверждено sister-integration ha-sberdevices):
`https://companion.devices.sberbank.ru/v13/smarthome/token`. User-Agent
обязателен — без него бекенд возвращает HTTP 400.

Сеть к Sber-хостам нестабильна (TLS-коннекты периодически отваливаются),
поэтому NetworkError-повторы встроены прямо сюда.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from ..const import COMPANION_BASE_URL, COMPANION_TOKEN_PATH, DEFAULT_USER_AGENT
from ..exceptions import ApiError, AuthError, NetworkError
from .tokens import CompanionTokens

_LOGGER = logging.getLogger(__name__)

_NET_RETRIES: int = 2
_NET_BACKOFF_S: tuple[float, ...] = (0.5,)


async def exchange_for_companion_token(
    http: httpx.AsyncClient,
    sberid_access_token: str,
    *,
    endpoint: str = COMPANION_BASE_URL + COMPANION_TOKEN_PATH,
    user_agent: str = DEFAULT_USER_AGENT,
) -> CompanionTokens:
    """Step 3: SberID access → companion token (для gateway/v1/*).

    Args:
        http: shared httpx.AsyncClient.
        sberid_access_token: access_token из `exchange_code_for_tokens()`.
        endpoint: полный URL `/v13/smarthome/token`. Override для тестов.
        user_agent: User-Agent — обязателен, бекенд требует Salute UA.

    Returns:
        CompanionTokens с access_token (для Bearer), опц. refresh_token, expires_in.
    """
    headers = {
        "Authorization": f"Bearer {sberid_access_token}",
        "User-Agent": user_agent,
        "Accept": "application/json",
    }
    last_err: NetworkError | None = None
    for attempt in range(1, _NET_RETRIES + 1):
        try:
            resp = await http.get(endpoint, headers=headers)
            break
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPError) as err:
            last_err = NetworkError(f"Failed to reach {endpoint}: {err}")
            if attempt < _NET_RETRIES:
                _LOGGER.info(
                    "companion exchange network error (attempt %s/%s), retrying in %ss: %s",
                    attempt,
                    _NET_RETRIES,
                    _NET_BACKOFF_S[attempt - 1],
                    err,
                )
                await asyncio.sleep(_NET_BACKOFF_S[attempt - 1])
    else:
        assert last_err is not None
        raise last_err

    if resp.status_code == 200:
        try:
            payload = resp.json()
        except ValueError as err:
            raise AuthError(f"Companion endpoint returned non-JSON: {err}") from err
        return _parse_companion_payload(payload)

    # 401/403 — bad SberID token (нужен refresh SberID)
    payload = _safe_json(resp)
    if resp.status_code in (401, 403):
        raise AuthError(
            f"Companion exchange rejected ({resp.status_code}): {payload or resp.text[:200]}"
        )
    raise ApiError(
        resp.status_code,
        message=str(payload or resp.text[:200] or "companion exchange failed"),
        payload=payload,
    )


def _parse_companion_payload(payload: dict) -> CompanionTokens:
    """Распарсить ответ companion endpoint.

    Поддерживается два формата:
    - **Modern** (OAuth2-style): `{"access_token": "...", "expires_in": ..., ...}`
    - **Legacy**: `{"token": "..."}` — старый формат, использовался до 2026.
      `expires_in` неизвестен → дефолт 24h.
    """
    if "access_token" in payload:
        return CompanionTokens.from_dict(payload)
    if "token" in payload:
        return CompanionTokens(access_token=payload["token"])
    raise AuthError(f"Companion response missing access_token/token: {payload}")


def _safe_json(resp: httpx.Response) -> dict | None:
    try:
        data = resp.json()
        return data if isinstance(data, dict) else None
    except ValueError:
        return None
