/// The owner app's management right, as the owner meets it: a card that asks for the owner password once to unlock management of
/// THIS bridge on THIS phone (the bridge grants a separate token; see webui/api_manage.py), and the card that gives it back.
/// The password is only typed here: it is sent once to the pinned bridge, never stored, never logged, and the field is cleared.
library;

import '../demo/demo_mode.dart';
import 'package:flutter/material.dart';

import '../target/manage_api.dart';
import 'controls.dart';
import 'form_widgets.dart';
import 'live_strings.dart';
import 'look.dart';
import 'shell.dart';
import 'status_page.dart';

/// The words for why unlocking failed: `manage.err.<code>`, else the generic one.
String manageError(WebLook look, String code) {
  final key = 'manage.err.$code';
  return look.l(key) == key
      ? look.l('manage.err.generic', {'code': code})
      : look.l(key);
}

class ManageGate extends StatefulWidget {
  const ManageGate({
    super.key,
    required this.manage,
    required this.onFlash,
    this.compact = false,
  });
  final ManageControl manage;
  final ValueChanged<Flash> onFlash;

  /// Above a page that shows what it can without the right (system, diagnostics): the explanation only as a hint.
  final bool compact;

  @override
  State<ManageGate> createState() => _ManageGateState();
}

class _ManageGateState extends State<ManageGate> {
  final _password = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _password.clear();
    _password.dispose();
    super.dispose();
  }

  Future<void> _unlock(WebLook look) async {
    // The demo asks for nothing: a fixed placeholder goes to the simulated gateway, which ignores it.
    final typed = DemoMode.active ? 'demo' : _password.text;
    if (typed.isEmpty || _busy) return;
    // The password only proves who asks; the owner decides separately that this phone may manage the bridge.
    if (!await askConfirm(context, look.l('manage.confirm'))) return;
    if (!mounted || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final flash =
        widget.onFlash; // the page below replaces this card once it is unlocked
    final why = await widget.manage.unlock(typed);
    _password.clear(); // gone as soon as it was used, whatever the answer
    if (why == null) flash(Flash(look.l('manage.done')));
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = why == null ? null : manageError(look, why);
    });
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return WebCard(
      title: look.l('manage.title'),
      children: [
        CssText(
          look.l(widget.compact ? 'manage.hint' : 'manage.text'),
          style: look.help,
        ),
        if (DemoMode.active)
          CssText(look.l('demo.manage'), style: look.help)
        else
          WebField(
            key: const ValueKey('manage-password'),
            label: look.l('manage.password'),
            controller: _password,
            secret: true,
            onChanged: (_) => setState(() {}),
          ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.only(top: .5 * rem),
            child: Semantics(
              liveRegion: true,
              child: CssText(
                _error!,
                key: const ValueKey('manage-error'),
                style: look.body.copyWith(color: look.danger),
              ),
            ),
          ),
        const SizedBox(height: .8 * rem),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('manage-unlock'),
            kind: WebButtonKind.primary,
            label: _busy ? look.l('manage.working') : look.l('manage.button'),
            onTap: _busy || (_password.text.isEmpty && !DemoMode.active)
                ? null
                : () => _unlock(look),
          ),
        ),
      ],
    );
  }
}

/// Shown on the security page while the right is held: what it is and how to give it back.
class ManageActiveCard extends StatefulWidget {
  const ManageActiveCard({
    super.key,
    required this.manage,
    required this.onFlash,
  });
  final ManageControl manage;
  final ValueChanged<Flash> onFlash;

  @override
  State<ManageActiveCard> createState() => _ManageActiveCardState();
}

class _ManageActiveCardState extends State<ManageActiveCard> {
  bool _busy = false;

  Future<void> _revoke(WebLook look) async {
    if (!await askConfirm(context, look.l('manage.revoke.confirm'))) return;
    setState(() => _busy = true);
    final flash =
        widget.onFlash; // this card goes away once the right is given back
    final confirmed = await widget.manage.lock();
    flash(
      confirmed
          ? Flash(look.l('manage.revoked'))
          : Flash(look.l('manage.revoke_unconfirmed'), error: true),
    );
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return WebCard(
      // the app marks the held right with the accent outline
      border: look.native ? look.accent : null,
      title: look.l('manage.active.title'),
      children: [
        CssText(look.l('manage.active.text'), style: look.help),
        const SizedBox(height: .8 * rem),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('manage-revoke'),
            kind: WebButtonKind.danger,
            label: look.l('manage.revoke'),
            onTap: _busy ? null : () => _revoke(look),
          ),
        ),
      ],
    );
  }
}
