# sber-lamp

Управление лампами «Салют Умный дом» (Sber) с компьютера: хоткеи, CLI, авторизация.

## Возможности

- **CLI**: включить/выключить/переключить лампу, показать состояние, изменить яркость
- **Горячие клавиши (AutoHotkey)**:
  - `F10` — переключение лампы (вкл/выкл)
  - `Alt+1`..`Alt+9` — яркость 10%..90%
  - `Alt+0` — яркость 100%
- **Авторизация** двумя путями:
  - SMS-код (CSAFront API) — `login.py sms` / `login.py verify`
  - Сбер ID в браузере (OAuth2 + PKCE) — `login.py gen` / `login.py complete`
- **Устойчивость к нестабильной сети**: кеш companion-токена, ретраи, жёсткий лимит времени на команду
- `aiosber/` — портированная на Python/asyncio библиотека для API умного дома Сбера (REST + WS)

## Установка

```bash
pip install httpx
```

## Авторизация

Путь 1 — SMS (без браузера):

```bash
python login.py sms 7XXXXXXXXXX   # отправить SMS на номер
python login.py verify 123456     # ввести код из SMS
```

Если Сбер запросит дополнительный фактор — придёт OTP на email, введите его той же командой.

Путь 2 — Сбер ID в браузере:

```bash
python login.py gen               # откроется ссылка
python login.py complete "companionapp://..."   # вставить redirect URL
```

Токены сохраняются в локальные файлы (`tokens.json`, `csafront_tokens.json`, `companion_tokens.json`) — они в `.gitignore`, не попадают в репозиторий.

## Использование CLI

```bash
python lamp.py list                          # список устройств
python lamp.py on [имя]                      # включить
python lamp.py off [имя]                     # выключить
python lamp.py toggle [имя]                  # переключить (по умолчанию)
python lamp.py state [имя]                   # состояние
python lamp.py brightness 40                 # яркость 40%
python lamp.py dim +100 / dim -100           # относительная яркость (0..1000)
```

Имя устройства по умолчанию берётся из `config.json` (`"device_name"`).

## Горячие клавиши

Запустить `lamp.ahk` (AutoHotkey v2), или добавить ярлык в автозагрузку:

```
shell:startup → ярлык на autohotkey.exe lamp.ahk
```

## Как это работает

1. `login.py` получает токены Сбера (Sber ID OAuth или CSAFront SMS-OTP)
2. `lamp.py` обменивает их на companion-токен (кешируется на диск) и шлёт команды в Gateway API Сбера (`gateway.iot.sberdevices.ru`)
3. `lamp.ahk` дёргает `lamp.py` по горячим клавишам

Механика CSAFront SMS-флоу основана на открытом проекте [shuryak/sberdevices](https://github.com/shuryak/sberdevices) (MIT).