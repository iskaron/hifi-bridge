"""One targeted reduction of Qt's log noise: on some Wayland compositors Qt 6.12 warns on every focus change that it was "Trying to
enable/disable surface ... but focus is ..." on another one. Input works; the warning repeats without end.

Only exactly these warnings are thinned out (the first of each kind is still printed). Every other message - other warnings, the same
category's debug output, errors - is written as Qt would write it. ``QT_LOGGING_RULES`` / ``QT_MESSAGE_PATTERN`` keep working."""
from __future__ import annotations

import re
import sys

from PySide6.QtCore import QtMsgType, qFormatLogMessage, qInstallMessageHandler

CATEGORY = "qt.qpa.wayland.textinput"
_NOISE = re.compile(r"(enableSurface|disableSurface)\b.*?Trying to (enable|disable)\b.*?\bfocus", re.DOTALL)


class Filter:
    def __init__(self, out=None):
        self.out, self.seen = out, set()

    def __call__(self, kind, context, message: str) -> None:
        if kind == QtMsgType.QtWarningMsg and context.category == CATEGORY and (m := _NOISE.search(message)):
            if m.group(1) in self.seen:
                return
            self.seen.add(m.group(1))
            message += " (repetitions of this warning are not shown)"
        out = self.out or sys.stderr          # None in a windowed build without a console
        if out is not None:
            print(qFormatLogMessage(kind, context, message), file=out, flush=True)


def install() -> None:
    qInstallMessageHandler(Filter())
