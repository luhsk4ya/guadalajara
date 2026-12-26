import threading

from pynput import keyboard, mouse

_MOUSE = {
    mouse.Button.left: "left",
    mouse.Button.right: "right",
    mouse.Button.middle: "middle",
}
for _n in ("x1", "x2"):
    if hasattr(mouse.Button, _n):
        _MOUSE[getattr(mouse.Button, _n)] = _n


def key_specs(key):
    if key is None:
        return []
    if isinstance(key, keyboard.Key):
        name = key.name.lower()
        specs = [f"key:{name}"]
        base = name.split("_")[0]
        if base != name:
            specs.append(f"key:{base}")
        return specs
    specs = []
    ch = getattr(key, "char", None)
    vk = getattr(key, "vk", None)
    if ch and ch.isprintable():
        specs.append(f"key:{ch.lower()}")
    if vk is not None:
        if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
            specs.append(f"key:{chr(vk).lower()}")
        specs.append(f"key:vk{vk}")
    return list(dict.fromkeys(specs))


def display(spec):
    if not spec:
        return "—"
    kind, _, name = spec.partition(":")
    name = name.lower()
    if kind == "mouse":
        return {"x1": "mouse x1 (back)", "x2": "mouse x2 (forward)", "right": "right click",
                "middle": "middle click", "left": "left click"}.get(name, name)
    return name


class HotkeyHub:
    def __init__(self):
        self._binds = {}
        self._down = set()
        self._recorder = None
        self._lock = threading.Lock()
        self._kb = self._ms = None

    def start(self):
        self._kb = keyboard.Listener(on_press=lambda k: self._dispatch(key_specs(k), True),
                                     on_release=lambda k: self._dispatch(key_specs(k), False))
        self._ms = mouse.Listener(on_click=self._on_click)
        self._kb.daemon = self._ms.daemon = True
        self._kb.start()
        self._ms.start()

    def stop(self):
        for listener in (self._kb, self._ms):
            if listener:
                try:
                    listener.stop()
                except Exception:
                    pass
        self._kb = self._ms = None

    def bind(self, name, spec, on_press=None, on_release=None):
        with self._lock:
            self._binds[name] = [spec, on_press, on_release]

    def set_spec(self, name, spec):
        with self._lock:
            if name in self._binds:
                self._binds[name][0] = spec
                self._down.clear()

    def record(self, callback):
        with self._lock:
            self._recorder = callback

    def _on_click(self, x, y, button, pressed):
        name = _MOUSE.get(button)
        if name:
            self._dispatch([f"mouse:{name}"], pressed)

    def _dispatch(self, specs, pressed):
        if not specs:
            return
        actions = []
        with self._lock:
            rec = self._recorder
            if rec and pressed and specs[0] != "mouse:left":
                self._recorder = None
            else:
                rec = None
            if not rec:
                for spec, on_press, on_release in self._binds.values():
                    if not spec or spec not in specs:
                        continue
                    if pressed:
                        if spec in self._down:
                            continue
                        self._down.add(spec)
                        if on_press:
                            actions.append(on_press)
                    else:
                        self._down.discard(spec)
                        if on_release:
                            actions.append(on_release)
        if rec:
            try:
                rec(None if specs[0] == "key:esc" else specs[0])
            except Exception:
                pass
            return
        for fn in actions:
            try:
                fn()
            except Exception:
                pass
