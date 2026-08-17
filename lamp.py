#!/usr/bin/env python3
"""Управление лампами Салют с компьютера.

Использование:
    python lamp.py list                     — список всех устройств
    python lamp.py on [имя]                 — включить лампу
    python lamp.py off [имя]                — выключить лампу
    python lamp.py toggle [имя]             — переключить (вкл/выкл)
    python lamp.py state [имя]              — показать состояние

Имя берётся из config.json (поле "device_name"), если не передано аргументом.
"""

import asyncio
import json
import sys
from pathlib import Path

import httpx

from aiosber import AttrKey, AttributeValueDto, SberClient
from aiosber.auth import CsafrontAuthManager, InMemoryTokenStore
from aiosber.auth.tokens import CompanionTokens, CsafrontTokens, SberIdTokens
from aiosber.exceptions import NetworkError
from aiosber.transport import HttpTransport
from aiosber.transport.ssl import SslContextProvider

BASE = Path(__file__).parent
TOKENS_FILE = BASE / "tokens.json"
CSAFRONT_FILE = BASE / "csafront_tokens.json"
CONFIG_FILE = BASE / "config.json"
BRIGHTNESS_CACHE = BASE / "brightness_cache.txt"
COMPANION_FILE = BASE / "companion_tokens.json"

# Сеть к Салюту нестабильна (периодические ConnectTimeout к Sber-хостам) —
# пережидаем краткие сбои повторами.
MAX_CMD_ATTEMPTS = 2
RETRY_DELAY_S = 1.0
# Жёсткий лимит на одну попытку команды. httpx-таймауты на Windows
# периодически не срабатывают (TLS-коннект висит минутами) — режем сверху.
CMD_TIMEOUT_S = 12.0


class FileCompanionStore:
    """Хранилище companion-токенов с persist'ом на диск.

    Спасает от повторного обмена companion-токеном на КАЖДЫЙ запуск:
    лампа-скрипт стартует заново на каждое нажатие F10, а обмен — самый
    медленный и нестабильный сетевой шаг (companion.devices.sberbank.ru).
    """

    def __init__(self) -> None:
        self._file = COMPANION_FILE

    async def load(self) -> CompanionTokens | None:
        if not self._file.exists():
            return None
        try:
            return CompanionTokens.from_dict(
                json.loads(self._file.read_text(encoding="utf-8"))
            )
        except (ValueError, KeyError, TypeError):
            return None

    async def save(self, tokens: CompanionTokens) -> None:
        self._file.write_text(
            json.dumps(tokens.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    async def clear(self) -> None:
        if self._file.exists():
            self._file.unlink()


def load_config() -> dict:
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    return {}


class FileCsafrontStore:
    """Хранилище CSAFront-токенов с автообновлением."""

    def __init__(self) -> None:
        self._file = CSAFRONT_FILE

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


def find_device(devices, name: str):
    name_l = name.strip().lower()
    for d in devices:
        if d.display_name and d.display_name.strip().lower() == name_l:
            return d
    for d in devices:
        if d.display_name and name_l in d.display_name.strip().lower():
            return d
    return None


async def make_client() -> SberClient:
    """Создать клиент: CSAFront-токены (SMS) или SberID (браузер)."""
    ssl_ctx = await SslContextProvider().get()
    # Короткий connect-timeout: TLS к Sber-хостам периодически зависает,
    # лучше быстро отсечь и повторить, чем молча ждать дефолтные 5с.
    timeout = httpx.Timeout(10.0, connect=2.0)
    http = httpx.AsyncClient(verify=ssl_ctx, timeout=timeout)

    if CSAFRONT_FILE.exists():
        auth = CsafrontAuthManager(http=http, store=FileCsafrontStore())
        transport = HttpTransport(http=http, auth=auth)
        return SberClient(transport=transport)

    if TOKENS_FILE.exists():
        sberid = SberIdTokens.from_dict(json.loads(TOKENS_FILE.read_text(encoding="utf-8")))
        client = await SberClient.from_oauth_setup(
            sberid_tokens=sberid, token_store=FileCompanionStore()
        )
        return client

    print("Нет токенов. Сначала авторизуйтесь: python login.py sms НОМЕР", file=sys.stderr)
    sys.exit(1)


async def cmd_list(client: SberClient) -> None:
    devices = await client.devices.list()
    print(f"Устройств: {len(devices)}")
    for d in devices:
        on_off = d.reported_value(AttrKey.ON_OFF)
        print(f"  {d.id}  {(d.display_name or '?'):<30}  "
              f"{d.device_type_name or '?':<20}  on_off={on_off}")


async def cmd_set(client: SberClient, name: str, value: bool) -> None:
    devices = await client.devices.list()
    d = find_device(devices, name)
    if d is None:
        print(f"Устройство '{name}' не найдено. Список:", file=sys.stderr)
        await cmd_list(client)
        sys.exit(1)
    await client.devices.set_state(d.id, [AttributeValueDto.of_bool(AttrKey.ON_OFF, value)])
    print(f"{'ВКЛЮЧЕНА' if value else 'ВЫКЛЮЧЕНА'}: {d.display_name}")


async def cmd_toggle(client: SberClient, name: str) -> None:
    devices = await client.devices.list()
    d = find_device(devices, name)
    if d is None:
        print(f"Устройство '{name}' не найдено. Список:", file=sys.stderr)
        await cmd_list(client)
        sys.exit(1)
    current = d.reported_value(AttrKey.ON_OFF)
    new_value = not bool(current)
    await client.devices.set_state(d.id, [AttributeValueDto.of_bool(AttrKey.ON_OFF, new_value)])
    print(f"{'ВКЛЮЧЕНА' if new_value else 'ВЫКЛЮЧЕНА'}: {d.display_name}")


async def cmd_state(client: SberClient, name: str) -> None:
    devices = await client.devices.list()
    d = find_device(devices, name)
    if d is None:
        print(f"Устройство '{name}' не найдено. Список:", file=sys.stderr)
        await cmd_list(client)
        sys.exit(1)
    print(f"{d.display_name}: on_off={d.reported_value(AttrKey.ON_OFF)}")


async def cmd_dim(client: SberClient, name: str, delta: int) -> None:
    """Изменить яркость на delta (может быть отрицательным). Шкала 0..1000.

    Использует локальный кэш последней яркости, потому что reported_state
    в облаке может отставать при быстрых сериях команд.
    """
    devices = await client.devices.list()
    d = find_device(devices, name)
    if d is None:
        print(f"Устройство '{name}' не найдено. Список:", file=sys.stderr)
        await cmd_list(client)
        sys.exit(1)
    cached = None
    if BRIGHTNESS_CACHE.exists():
        try:
            cached = int(BRIGHTNESS_CACHE.read_text(encoding="utf-8").strip())
        except ValueError:
            cached = None
    current = cached
    if current is None:
        try:
            current = int(d.reported_value(AttrKey.LIGHT_BRIGHTNESS))
        except (TypeError, ValueError):
            current = 1000
    new_value = max(0, min(1000, current + delta))
    await client.devices.set_state(
        d.id, [AttributeValueDto.of_int(AttrKey.LIGHT_BRIGHTNESS, new_value)]
    )
    BRIGHTNESS_CACHE.write_text(str(new_value), encoding="utf-8")
    print(f"Яркость {d.display_name}: {current} -> {new_value}")


async def run_cmd(client: SberClient, cmd: str, name: str, args: list[str]) -> int:
    """Выполнить одну команду (без сетевых повторов)."""
    if cmd == "list":
        await cmd_list(client)
    elif cmd == "on":
        await cmd_set(client, name, True)
    elif cmd == "off":
        await cmd_set(client, name, False)
    elif cmd == "toggle":
        await cmd_toggle(client, name)
    elif cmd == "state":
        await cmd_state(client, name)
    elif cmd == "dim":
        try:
            delta = int(args[1] if len(args) > 1 else 100)
        except ValueError:
            print("Яркость: укажите число (например dim -100 или dim +100)", file=sys.stderr)
            return 2
        await cmd_dim(client, name, delta)
    elif cmd == "brightness":
        try:
            percent = int(args[1])
        except (ValueError, IndexError):
            print("Яркость: укажите проценты (например brightness 40)", file=sys.stderr)
            return 2
        await cmd_brightness(client, name, percent)
    else:
        print(f"Неизвестная команда: {cmd}", file=sys.stderr)
        return 2
    return 0


async def cmd_brightness(client: SberClient, name: str, percent: int) -> None:
    """Установить яркость в процентах (0..100). Шкала API — 0..1000."""
    if not 0 <= percent <= 100:
        print(f"Яркость: 0..100, получено {percent}", file=sys.stderr)
        sys.exit(2)
    devices = await client.devices.list()
    d = find_device(devices, name)
    if d is None:
        print(f"Устройство '{name}' не найдено. Список:", file=sys.stderr)
        await cmd_list(client)
        sys.exit(1)
    value = percent * 10
    await client.devices.set_state(
        d.id, [AttributeValueDto.of_int(AttrKey.LIGHT_BRIGHTNESS, value)]
    )
    BRIGHTNESS_CACHE.write_text(str(value), encoding="utf-8")
    print(f"Яркость {d.display_name}: {percent}% ({value}/1000)")


async def main() -> int:
    args = sys.argv[1:]
    cmd = args[0] if args else "toggle"
    cfg = load_config()
    if cmd in ("dim", "brightness"):
        name = cfg.get("device_name", "")
    else:
        name = args[1] if len(args) > 1 else cfg.get("device_name", "")

    client = await make_client()
    try:
        for attempt in range(1, MAX_CMD_ATTEMPTS + 1):
            try:
                code = await asyncio.wait_for(
                    run_cmd(client, cmd, name, args), timeout=CMD_TIMEOUT_S
                )
                return code
            except asyncio.TimeoutError:
                exc = NetworkError(f"Команда не выполнилась за {CMD_TIMEOUT_S}с")
            except NetworkError as err:
                exc = err
            if attempt == MAX_CMD_ATTEMPTS:
                raise exc
            print(
                f"Сеть нестабильна ({exc}), повтор {attempt}/{MAX_CMD_ATTEMPTS - 1}...",
                file=sys.stderr,
            )
            await asyncio.sleep(RETRY_DELAY_S)
    finally:
        await client.aclose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))