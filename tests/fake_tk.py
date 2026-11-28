"""Minimal headless stand-in for tkinter, enough to build and drive ``TempoOptimizerApp``.

Widgets accept any layout/bind call, remember their options (``text``, ``state`` …), and
the text widget keeps real content. ``after`` callbacks are queued, not run; tests pump
them explicitly. This lets CI (and environments without Tk) execute every GUI code path.
"""

from __future__ import annotations

import types
from typing import Any


class TclError(Exception):
    pass


class StringVar:
    def __init__(self, master: Any = None, value: str = "") -> None:
        self._value = value

    def get(self) -> str:
        return self._value

    def set(self, value: Any) -> None:
        self._value = str(value)


class _Widget:
    def __init__(self, master: Any = None, *args: Any, **options: Any) -> None:
        self.master = master
        self.options: dict[str, Any] = dict(options)
        self.bindings: dict[str, Any] = {}
        self.vbar = self if isinstance(self, Text) else None

    # options
    def configure(self, cnf: Any = None, **options: Any) -> None:
        self.options.update(options)

    config = configure

    def cget(self, key: str) -> Any:
        return self.options.get(key)

    def __getitem__(self, key: str) -> Any:
        return self.options.get(key)

    def __setitem__(self, key: str, value: Any) -> None:
        self.options[key] = value

    # events
    def bind(self, sequence: str, func: Any = None, add: Any = None) -> None:
        self.bindings[sequence] = func

    def bind_all(self, sequence: str, func: Any = None, add: Any = None) -> None:
        self.bindings[sequence] = func

    def unbind_all(self, sequence: str) -> None:
        self.bindings.pop(sequence, None)

    # geometry managers and misc no-ops
    def __getattr__(self, name: str) -> Any:
        if name.startswith(("pack", "grid", "place", "tkraise", "lift", "focus", "start", "stop", "yview", "xview")):
            return lambda *a, **k: None
        if name in ("itemconfigure", "update_idletasks", "update", "wait_window", "grab_set", "transient", "option_add"):
            return lambda *a, **k: None
        if name == "bbox":
            return lambda *a, **k: (0, 0, 100, 100)
        if name == "create_window":
            return lambda *a, **k: 1
        if name == "set":
            return lambda *a, **k: None
        raise AttributeError(name)


class Frame(_Widget):
    pass


class Label(_Widget):
    pass


class Entry(_Widget):
    pass


class Button(_Widget):
    def invoke(self) -> Any:
        return self.options["command"]()


class Canvas(_Widget):
    pass


class Toplevel(_Widget):
    pass


class Text(_Widget):
    def __init__(self, master: Any = None, *args: Any, **options: Any) -> None:
        super().__init__(master, *args, **options)
        self.content = ""

    def insert(self, _index: Any, text: str) -> None:
        self.content += text

    def delete(self, *_args: Any) -> None:
        self.content = ""

    def get(self, *_args: Any) -> str:
        return self.content + "\n"


class Tk(_Widget):
    def __init__(self) -> None:
        super().__init__(None)
        self.after_queue: list[Any] = []
        self.protocols: dict[str, Any] = {}
        self.clipboard = ""
        self.destroyed = False
        self._geometry = "1080x840"

    def title(self, *_a: Any) -> None: ...
    def minsize(self, *_a: Any) -> None: ...
    def iconphoto(self, *_a: Any) -> None: ...
    def mainloop(self) -> None: ...

    def geometry(self, value: str | None = None) -> str:
        if value is not None:
            self._geometry = value
        return self._geometry

    def after(self, _ms: int, func: Any) -> None:
        self.after_queue.append(func)

    def protocol(self, name: str, func: Any) -> None:
        self.protocols[name] = func

    def clipboard_clear(self) -> None:
        self.clipboard = ""

    def clipboard_append(self, text: str) -> None:
        self.clipboard += text

    def destroy(self) -> None:
        self.destroyed = True


class PhotoImage:
    def __init__(self, *a: Any, **k: Any) -> None: ...


class _Style:
    def __init__(self, *a: Any, **k: Any) -> None: ...

    def __getattr__(self, _name: str) -> Any:
        return lambda *a, **k: None


def build_fake_modules() -> dict[str, types.SimpleNamespace]:
    tk = types.SimpleNamespace(
        Tk=Tk, Frame=Frame, Label=Label, Entry=Entry, Button=Button, Canvas=Canvas, Toplevel=Toplevel,
        StringVar=StringVar, PhotoImage=PhotoImage, TclError=TclError, Widget=_Widget, Misc=_Widget, Event=object,
        X="x", Y="y", BOTH="both", LEFT="left", RIGHT="right", TOP="top", BOTTOM="bottom",
        END="end", WORD="word", FLAT="flat", DISABLED="disabled", NORMAL="normal", W="w", E="e",
    )
    ttk = types.SimpleNamespace(Combobox=_Widget, Progressbar=_Widget, Scrollbar=_Widget, Style=_Style)
    calls: list[tuple[str, tuple]] = []

    def _recorder(name: str, result: Any = None) -> Any:
        def _call(*args: Any, **_kwargs: Any) -> Any:
            calls.append((name, args))
            return result

        return _call

    messagebox = types.SimpleNamespace(
        showinfo=_recorder("showinfo"),
        showerror=_recorder("showerror"),
        showwarning=_recorder("showwarning"),
        askokcancel=_recorder("askokcancel", True),
        calls=calls,
    )
    return {
        "tk": tk,
        "ttk": ttk,
        "scrolledtext": types.SimpleNamespace(ScrolledText=Text),
        "messagebox": messagebox,
        "filedialog": types.SimpleNamespace(asksaveasfilename=_recorder("asksaveasfilename", "")),
        "simpledialog": types.SimpleNamespace(askstring=_recorder("askstring", None)),
    }
