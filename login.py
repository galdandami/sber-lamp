#!/usr/bin/env python3
"""Авторизация для управления умным домом Салют.

Путь 1 — вход по SMS-коду (без браузера, рекомендуется):
    python login.py sms 7XXXXXXXXXX     — отправить SMS на номер (без +)
    python login.py verify 123456       — ввести код из SMS, сохранить токены
    Если Sber запросит дополнительный фактор — придёт OTP на email,
    введите его той же командой: python login.py verify 123456

Путь 2 — вход через Сбер ID в браузере:
    python login.py gen                 — открыть ссылку в браузере
    python login.py complete URL        — вставить redirect URL (companionapp://...)
"""

import asyncio
import json
import sys
import time
import webbrowser
from pathlib import Path

import httpx

from aiosber import SberClient
from aiosber.auth import (
    CsafrontAuthManager,
    PkceParams,
    build_authorize_url,
    exchange_code_for_tokens,
    extract_code_from_redirect,
)
from aiosber.auth.csafront import (
    NextFactorRequired,
    exchange_authcode,
    get_smart_home_token,
    initialize_otp,
    send_otp,
    verify_otp,
)
from aiosber.auth.tokens import CsafrontTokens
from aiosber.transport import HttpTransport
from aiosber.transport.ssl import SslContextProvider

BASE = Path(__file__).parent
TOKENS_FILE = BASE / "tokens.json"
PENDING_FILE = BASE / "pending_login.json"


class FileCsafrontStore:
    """Хранилище CSAFront-токенов (для автообновления в lamp.py)."""

    def __init__(self) -> None:
        self._file = BASE / "csafront_tokens.json"

    async def load(self) -> CsafrontTokens | None:
        if not self._file.exists():
            return None
        return CsafrontTokens.from_dict(json.loads(self._file.read_text(encoding="utf-8")))

    async def save(self, tokens: CsafrontTokens) -> None:
        self._file.write_text(
            json.dumps(tokens.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    async def clear(self) -> None:
        if self._file.exists():
            self._file.unlink()


# =============================================================================
# Путь 1: SMS-OTP
# =============================================================================

async def cmd_sms(phone: str) -> None:
    pkce = PkceParams.generate()
    PENDING_FILE.write_text(
        json.dumps({"verifier": pkce.verifier, "challenge": pkce.challenge}),
        encoding="utf-8",
    )
    ssl_ctx = await SslContextProvider().get()
    async with httpx.AsyncClient(verify=ssl_ctx) as http:
        ouid = await send_otp(http, phone, pkce)
    PENDING_FILE.write_text(
        json.dumps(
            {"verifier": pkce.verifier, "ouid": ouid, "phone": phone, "step": "sms_otp"},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"SMS отправлен на +{phone}. Введите код: python login.py verify КОД")


async def _init_next_factor(
    http: httpx.AsyncClient, pending: dict, authenticators: list[dict]
) -> str | None:
    """Выбрать и инициализировать следующий фактор; вернуть его тип или None.

    Если Sber предлагает `email_otp` — отправляем OTP на email и сохраняем
    шаг в pending. Если только пароль (`sberid_srp_pass`) — возвращаем None,
    такой вход в скрипте невозможен (нужен путь 2 — браузер).
    """
    email = next((a for a in authenticators if a.get("type") == "email_otp"), None)
    if email is None:
        return None
    data = await initialize_otp(http, pending["ouid"], "email_otp")
    new_ouid = data.get("ouid") or pending["ouid"]
    pending["ouid"] = str(new_ouid)
    pending["step"] = "email_otp"
    PENDING_FILE.write_text(json.dumps(pending, ensure_ascii=False), encoding="utf-8")
    print(f"Требуется дополнительный фактор. OTP отправлен на email: {data.get('data') or ''}")
    return "email_otp"


async def cmd_verify(otp: str) -> int:
    if not PENDING_FILE.exists():
        print("Нет активной сессии. Сначала: python login.py sms НОМЕР", file=sys.stderr)
        return 1
    pending = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    pkce = PkceParams(verifier=pending["verifier"], challenge=pending.get("challenge", ""),
                      state="", nonce="")
    ssl_ctx = await SslContextProvider().get()
    async with httpx.AsyncClient(verify=ssl_ctx) as http:
        try:
            authcode = await verify_otp(
                http, pending["ouid"], otp, authenticator_type=pending.get("step", "sms_otp")
            )
        except NextFactorRequired as err:
            next_step = await _init_next_factor(http, pending, err.authenticators)
            if next_step is None:
                print(
                    "Sber требует пароль от Сбер ID. Такой вход из скрипта невозможен — "
                    "используйте путь 2: python login.py gen",
                    file=sys.stderr,
                )
                return 1
            print("Проверьте почту и введите код: python login.py verify КОД")
            return 1
        print("Код принят, получаю токены...")
        raw = await exchange_authcode(http, authcode, pkce)
        smart = await get_smart_home_token(http, raw["access_token"])

    tokens = CsafrontTokens(
        csafront_access_token=raw["access_token"],
        csafront_refresh_token=raw.get("refresh_token", ""),
        smart_home_token=smart,
        client_uuid=raw.get("client_uuid", ""),
        csafront_expires_in=int(raw.get("expires_in", 1800)),
        phone=pending.get("phone"),
    )
    await FileCsafrontStore().save(tokens)
    PENDING_FILE.unlink(missing_ok=True)
    print("Токены сохранены. Проверяю доступ к устройствам...")

    ssl_ctx = await SslContextProvider().get()
    http = httpx.AsyncClient(verify=ssl_ctx)
    auth = CsafrontAuthManager(http=http, store=FileCsafrontStore())
    transport = HttpTransport(http=http, auth=auth)
    client = SberClient(transport=transport)
    try:
        devices = await client.devices.list()
        print(f"Устройств в аккаунте: {len(devices)}")
        for d in devices:
            print(f"  {d.id}  {(d.display_name or '?'):<30}  {d.device_type_name or '?'}")
    finally:
        await client.aclose()
    return 0


# =============================================================================
# Путь 2: Сбер ID в браузере
# =============================================================================

async def cmd_gen() -> None:
    pkce = PkceParams.generate()
    PENDING_FILE.write_text(
        json.dumps(
            {"verifier": pkce.verifier, "state": pkce.state, "challenge": pkce.challenge},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    auth_url = build_authorize_url(pkce)
    print(auth_url)
    webbrowser.open(auth_url)
    print("Ссылка открыта в браузере. После входа скопируйте URL из адресной строки")
    print("(начинается с companionapp://) и выполните:")
    print(f"  python login.py complete \"ВАША_ССЫЛКА\"")


async def cmd_complete(redirect_url: str) -> int:
    if not PENDING_FILE.exists():
        print("Нет сохранённого запроса. Сначала: python login.py gen", file=sys.stderr)
        return 1
    pending = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    try:
        code = extract_code_from_redirect(redirect_url, expected_state=pending["state"])
    except Exception as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 1
    ssl_ctx = await SslContextProvider().get()
    async with httpx.AsyncClient(verify=ssl_ctx) as http:
        sberid = await exchange_code_for_tokens(http, code, pending["verifier"])
    print(f"Токены Сбер ID получены (живут {sberid.expires_in} c).")
    TOKENS_FILE.write_text(
        json.dumps(sberid.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Токены сохранены в {TOKENS_FILE}")

    client = await SberClient.from_oauth_setup(sberid_tokens=sberid)
    try:
        for attempt in range(1, 4):
            try:
                devices = await client.devices.list()
                break
            except Exception:
                if attempt == 3:
                    raise
                print(f"Сеть к Салюту нестабильна, повтор {attempt}/3...")
                await asyncio.sleep(5)
        print(f"Устройств в аккаунте: {len(devices)}")
        for d in devices:
            print(f"  {d.id}  {(d.display_name or '?'):<30}  {d.device_type_name or '?'}")
    finally:
        await client.aclose()

    PENDING_FILE.unlink(missing_ok=True)
    return 0


async def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "sms" and len(args) > 1:
        await cmd_sms(args[1])
        return 0
    if args and args[0] == "verify" and len(args) > 1:
        return await cmd_verify(args[1])
    if args and args[0] == "gen":
        await cmd_gen()
        return 0
    if args and args[0] == "complete" and len(args) > 1:
        return await cmd_complete(args[1])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))