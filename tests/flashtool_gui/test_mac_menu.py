"""The macOS menu (About, Quit) and quitting while a card is written. The quit event is the one Cmd-Q and Dock > Quit produce in Qt;
the native menu bar itself is not testable off a Mac. SIMULATED cards only."""
import threading

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PySide6.QtGui import QAction, QKeySequence

from hififlash.gui import window as window_module
from hififlash.gui.i18n import I18n
from test_wizard import TIMEOUT, choose_card, confirm_and_write, pick_board, provision, verified_official


def quit_request(app):
    QCoreApplication.sendEvent(app, QEvent(QEvent.Type.Quit))


def application_still_runs() -> bool:
    """False once a quit got through: Qt then ends every event loop at once."""
    loop, ran = QEventLoop(), []
    QTimer.singleShot(20, lambda: (ran.append(1), loop.quit()))
    QTimer.singleShot(2000, loop.quit)
    loop.exec()
    return bool(ran)


def test_there_is_no_menu_elsewhere(win):
    assert win.quit_action is None and win.about_action is None and not win.menuBar().actions()


def test_mac_menu_has_one_about_and_one_quit_with_the_native_roles(qtbot, qapp, env, monkeypatch):
    monkeypatch.setattr(window_module, "MAC", True)
    w = window_module.MainWindow(env.services, I18n("en"))
    qtbot.addWidget(w)
    actions = [a for m in w.menuBar().actions() for a in m.menu().actions()]
    assert [a.menuRole() for a in actions] == [QAction.MenuRole.AboutRole, QAction.MenuRole.QuitRole]
    assert [a.text() for a in actions] == ["About Hi-Fi Bridge Flash", "Quit Hi-Fi Bridge Flash"]
    assert w.quit_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Quit)
    w.i18n.set_lang("de")
    assert [a.text() for a in actions] == ["Über Hi-Fi Bridge Flash", "Hi-Fi Bridge Flash beenden"]
    opened = []
    monkeypatch.setattr(w, "open_about", lambda: opened.append(1))
    w.about_action.trigger()
    assert opened == [1]
    # record instead of quitting: a real quit would stop the shared test application's later event loops
    quits = []
    monkeypatch.setattr(window_module.QApplication, "quit", lambda: quits.append(1))
    w.quit_action.trigger()
    assert quits == [1]


def start_gated_write(qtbot, win, env):
    gate = threading.Event()
    orig = env.adapter.prepare
    env.adapter.prepare = lambda disk: (gate.wait(10), orig(disk))[1]
    pick_board(qtbot, win)
    verified_official(qtbot, win)
    choose_card(qtbot, win)
    provision(qtbot, win)
    confirm_and_write(qtbot, win)
    return gate


def test_quit_while_writing_asks_once_and_cancels_before_closing(qtbot, qapp, win, env):
    gate = start_gated_write(qtbot, win, env)
    before = len(env.dialogs.asked)
    env.dialogs.confirms += [False, True]
    quit_request(qapp)
    assert application_still_runs() and win.isVisible() and not win.pages[5].task.cancel.is_set()   # declined: keeps writing
    quit_request(qapp)
    assert application_still_runs() and win.isVisible() and win.pages[5].task.cancel.is_set()
    quit_request(qapp)                                                                              # while cancelling
    assert application_still_runs() and win.isVisible() and len(env.dialogs.asked) == before + 2
    gate.set()
    qtbot.waitUntil(lambda: not win.isVisible(), timeout=TIMEOUT)


@pytest.mark.parametrize("first", ["quit", "close button"])
def test_a_quit_while_the_question_is_open_neither_asks_again_nor_quits(qtbot, qapp, win, env, first):
    gate = start_gated_write(qtbot, win, env)
    asked = []

    def confirm(title, text):
        asked.append(text)
        quit_request(qapp)
        return False

    env.dialogs.confirm = confirm
    win.close() if first == "close button" else quit_request(qapp)
    assert len(asked) == 1 and application_still_runs() and win.isVisible() and win.pages[5].busy()
    gate.set()
    qtbot.waitUntil(lambda: not win.pages[5].busy(), timeout=TIMEOUT)
