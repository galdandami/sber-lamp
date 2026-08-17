# sber-lamp

Control your Sber Salyut smart-home lamps from a PC: CLI, hotkeys, authorization.

## Features

- **CLI**: turn the lamp on/off/toggle, show state, set brightness
- **Hotkeys (AutoHotkey)**:
  - `F10` — toggle lamp (on/off)
  - `Alt+1`..`Alt+9` — brightness 10%..90%
  - `Alt+0` — brightness 100%
- **Two authorization paths**:
  - SMS code (CSAFront API) — `login.py sms` / `login.py verify`
  - Sber ID in browser (OAuth2 + PKCE) — `login.py gen` / `login.py complete`
- **Resilient to flaky networks**: companion token cache, retries, hard per-command timeout
- `aiosber/` — Python/asyncio library for the Sber smart home API (REST + WS), ported from open-source work

## Install

```bash
pip install httpx
```

## Authorization

Path 1 — SMS (no browser):

```bash
python login.py sms 7XXXXXXXXXX   # send SMS to phone
python login.py verify 123456     # enter the code from SMS
```

If Sber asks for an extra factor, an OTP will be sent to your email — enter it with the same command.

Path 2 — Sber ID in browser:

```bash
python login.py gen               # opens the link
python login.py complete "companionapp://..."   # paste the redirect URL
```

Tokens are stored in local files (`tokens.json`, `csafront_tokens.json`, `companion_tokens.json`) — they are in `.gitignore` and never committed.

## CLI usage

```bash
python lamp.py list                          # list devices
python lamp.py on [name]                     # turn on
python lamp.py off [name]                    # turn off
python lamp.py toggle [name]                 # toggle (default)
python lamp.py state [name]                  # show state
python lamp.py brightness 40                 # set brightness 40%
python lamp.py dim +100 / dim -100           # relative brightness (0..1000)
```

The default device name is taken from `config.json` (`"device_name"`).

## Hotkeys

Run `lamp.ahk` (AutoHotkey v2), or add a shortcut to autostart:

```
shell:startup → shortcut to autohotkey.exe lamp.ahk
```

## How it works

1. `login.py` obtains Sber tokens (Sber ID OAuth or CSAFront SMS-OTP)
2. `lamp.py` exchanges them for a companion token (cached to disk) and sends commands to Sber's Gateway API (`gateway.iot.sberdevices.ru`)
3. `lamp.ahk` invokes `lamp.py` via hotkeys

The CSAFront SMS flow mechanics are based on the open-source project [shuryak/sberdevices](https://github.com/shuryak/sberdevices) (MIT).
