# `input_tools.py`

*147 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
input_tools.py — real cursor + keyboard automation on Wayland, via ydotool.

Wayland blocks apps from sending input to OTHER apps, so xdotool/wtype can't
drive the desktop. ydotool injects at the kernel level through /dev/uinput, so
it works everywhere — but it needs:

    sudo apt install ydotool
    # let the daemon access uinput WITHOUT root each boot:
    sudo groupadd -f input && sudo usermod -aG input "$USER"
    echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' |         sudo tee /etc/udev/rules.d/99-uinput.rules
    sudo udevadm control --reload-rules && sudo modprobe uinput
    # then run the daemon (a user service is ideal):
    ydotoold &
    # (log out/in once so the 'input' group membership applies)

Until that's set up, every call returns a clear "ydotool not ready" message
(never a fake success). Coordinates are absolute screen pixels.

All ops go through security.broker.BROKER (classify_input).
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `os`, `security.broker`, `shutil`, `subprocess`

## Settings it defines

`_TIMEOUT`, `_KEYS`, `_BUTTONS`, `TOOLS`

## Jobs (functions) it defines

- `_denied(d)`
- `_env()` — ydotool talks to ydotoold over a socket;
- `_ready()`
- `_run(args: list[str])`
- `move_cursor(x: int, y: int)`
- `click(button: str='left', x: int=None, y: int=None)` — Click at the current position, or move to (x,y) first if given.
- `double_click(x: int=None, y: int=None)`
- `type_text(text: str)`
- `press_key(key: str)` — Press a named key (enter, tab, esc, up/down, f11, …) or a combo like 'super' to open Activities.
- `scroll(amount: int=-3)` — Scroll wheel: negative = down, positive = up (in notches).
