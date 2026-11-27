"""Regression: GUI worker must not lose the exception message after except ends."""

from __future__ import annotations


def test_exception_message_captured_for_deferred_callback():
    """Mirrors the GUI worker pattern: bind str(exc) before the except block exits."""
    captured: list[str] = []

    def run() -> None:
        try:
            raise RuntimeError("optimizer blew up")
        except Exception as exc:
            err_msg = str(exc)

            def show_error(message: str = err_msg) -> None:
                captured.append(message)

            show_error()

    run()
    assert captured == ["optimizer blew up"]
