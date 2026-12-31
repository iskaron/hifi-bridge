"""Only Qt's repeating Wayland text-input focus warning is thinned out; everything else is written."""
import io
import types
import unittest.mock as mock

import pytest
from PySide6.QtCore import QLoggingCategory, QtMsgType, qCWarning, qInstallMessageHandler, qWarning

from hififlash.gui import qtlog

ENABLE = "virtual void QtWaylandClient::QWaylandTextInputv3::enableSurface(wl_surface*) Trying to enable surface 0x1 but focus is 0x2"
DISABLE = "virtual void QtWaylandClient::QWaylandTextInputv3::disableSurface(wl_surface*) Trying to disable surface 0x1 but focus is 0x0"


@pytest.fixture
def out():
    stream = io.StringIO()
    previous = qInstallMessageHandler(qtlog.Filter(stream))
    yield stream
    qInstallMessageHandler(previous)


def warn(category, text):
    # through Qt itself, so the category and the type are what the handler really receives
    cat = QLoggingCategory(category)
    qCWarning(cat, text)


def test_the_focus_warnings_appear_once_each(out):
    for _ in range(50):
        warn(qtlog.CATEGORY, ENABLE)
        warn(qtlog.CATEGORY, DISABLE)
    text = out.getvalue()
    assert text.count("Trying to enable") == 1 and text.count("Trying to disable") == 1
    assert "repetitions of this warning are not shown" in text


def test_other_messages_are_kept_every_time(out):
    for _ in range(3):
        warn(qtlog.CATEGORY, "text input protocol error")
        warn("qt.qpa.wayland", ENABLE)                   # same words, other category
        qWarning("something else went wrong")
    text = out.getvalue()
    assert text.count("protocol error") == 3 and text.count("Trying to enable") == 3 and text.count("something else") == 3


def test_debug_output_of_the_category_is_kept():
    # Qt only delivers debug messages that the logging rules enable; the handler itself must pass whatever arrives
    stream = io.StringIO()
    f = qtlog.Filter(stream)
    context = types.SimpleNamespace(category=qtlog.CATEGORY)
    with mock.patch.object(qtlog, "qFormatLogMessage", lambda kind, ctx, message: message):
        for _ in range(3):
            f(QtMsgType.QtDebugMsg, context, ENABLE)
    assert stream.getvalue().count("Trying to enable") == 3


def test_no_stderr_is_not_an_error(monkeypatch):
    monkeypatch.setattr(qtlog.sys, "stderr", None)
    previous = qInstallMessageHandler(qtlog.Filter())
    try:
        qWarning("nobody listens")
    finally:
        qInstallMessageHandler(previous)
