/// "Security": change the owner password (the old one is asked again), renew
/// the stream address (asks first), and the companion apps' access (revoke one
/// or all, each asks first). Texts, order and rules are the classic page's; the
/// bridge does the checks (rate limit, password strength, ending sessions).
library;

import 'package:flutter/material.dart';

import '../target/target_api.dart';
import 'controls.dart';
import 'details_model.dart';
import 'form_widgets.dart';
import 'live_strings.dart';
import 'look.dart';
import 'shell.dart';
import 'status_page.dart';

class SecurityView extends StatefulWidget {
  const SecurityView({
    super.key,
    required this.channel,
    required this.onFlash,
    required this.onBack,
    required this.onOpenClassic,
    this.onSignIn,
  });
  final JsonChannel channel;
  final ValueChanged<Flash> onFlash;
  final VoidCallback onBack;
  final ValueChanged<String> onOpenClassic;
  final VoidCallback? onSignIn;

  @override
  State<SecurityView> createState() => _SecurityViewState();
}

class _SecurityViewState extends State<SecurityView> {
  late final _apps = DetailsModel(widget.channel, 'security/apps')..load();
  final _old = TextEditingController(),
      _new = TextEditingController(),
      _confirm = TextEditingController();
  bool _busy = false;

  @override
  void dispose() {
    _apps.dispose();
    _old.dispose();
    _new.dispose();
    _confirm.dispose();
    super.dispose();
  }

  String _passwordError(WebLook look, String code, Map<String, dynamic>? e) {
    switch (code) {
      case 'bad_password':
        return look.t('error.bad_password');
      case 'password_mismatch':
        return look.t('error.password_mismatch');
      case 'rate_limited':
        return look.t('error.rate_limited', {
          'seconds': '${e?['retry_after'] ?? '?'}',
        });
      case 'weak_password':
        final reasons =
            (e?['reasons'] as List?)
                ?.map((p) => look.t('error.pw.$p'))
                .join(', ') ??
            '';
        return look.t('error.weak_password', {'reasons': reasons});
    }
    return reasonText(look, code);
  }

  Future<void> _changePassword(WebLook look) async {
    setState(() => _busy = true);
    final r = await _apps.post('security/password', {
      'old': _old.text,
      'new': _new.text,
      'confirm': _confirm.text,
    });
    if (!mounted) return;
    setState(() => _busy = false);
    // like the classic form: the typed passwords are never kept, not even after a refusal
    _old.clear();
    _new.clear();
    _confirm.clear();
    if (r.body != null) {
      widget.onFlash(Flash(look.t('flash.password_changed')));
      await _apps.load(); // every app was ended by the change
    } else {
      final code = r.problem ?? 'bad_response';
      widget.onFlash(Flash(_passwordError(look, code, r.error), error: true));
    }
  }

  Future<void> _rotate(WebLook look) async {
    if (!await askConfirm(context, look.t('settings.token.confirm'))) return;
    final r = await _apps.post('security/token');
    if (!mounted) return;
    widget.onFlash(
      r.body != null
          ? Flash(look.t('flash.token_rotated'))
          : Flash(reasonText(look, r.problem ?? 'bad_response'), error: true),
    );
  }

  Future<void> _revoke(WebLook look, String id, String question) async {
    if (!await askConfirm(context, question)) return;
    final r = await _apps.post('security/apps/revoke', {'id': id});
    if (!mounted) return;
    if (r.body != null) {
      await _apps.load();
      widget.onFlash(Flash(look.t('flash.app_revoked')));
    } else if (r.problem == 'app_not_found') {
      await _apps.load();
      widget.onFlash(Flash(look.t('flash.app_not_found'), error: true));
    } else {
      widget.onFlash(
        Flash(reasonText(look, r.problem ?? 'bad_response'), error: true),
      );
    }
  }

  static String _time(Object? t) {
    if (t is! num) return '';
    final d = DateTime.fromMillisecondsSinceEpoch((t * 1000).round());
    String two(int n) => n.toString().padLeft(2, '0');
    return '${d.year}-${two(d.month)}-${two(d.day)} ${two(d.hour)}:${two(d.minute)}:${two(d.second)}';
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: rem),
          child: Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextLink(
              key: const ValueKey('settings-back'),
              label: '‹ ${look.t('nav.settings')}',
              onTap: widget.onBack,
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.only(bottom: rem),
          child: Semantics(
            header: true,
            child: CssText(
              look.t('settings.security'),
              style: look.body.copyWith(
                fontSize: 1.7 * rem,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ),
        WebCard(
          title: look.t('settings.change_password'),
          children: [
            WebField(
              key: const ValueKey('field-password-old'),
              label: look.t('field.password'),
              controller: _old,
              secret: true,
            ),
            WebField(
              key: const ValueKey('field-password-new'),
              label: look.t('field.new_password'),
              controller: _new,
              secret: true,
            ),
            WebField(
              key: const ValueKey('field-password-confirm'),
              label: look.t('field.confirm_password'),
              controller: _confirm,
              secret: true,
            ),
            const SizedBox(height: 1.1 * rem),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                key: const ValueKey('password-save'),
                kind: WebButtonKind.primary,
                label: look.t('settings.change_password'),
                onTap: _busy ? null : () => _changePassword(look),
              ),
            ),
          ],
        ),
        const SizedBox(height: rem),
        WebCard(
          title: look.t('settings.token.title'),
          children: [
            CssText(look.t('settings.token.help'), style: look.help),
            const SizedBox(height: .75 * rem),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                key: const ValueKey('token-rotate'),
                kind: WebButtonKind.danger,
                label: look.t('settings.token.rotate'),
                onTap: () => _rotate(look),
              ),
            ),
          ],
        ),
        const SizedBox(height: rem),
        ListenableBuilder(
          listenable: _apps,
          builder: (context, _) => _appsCard(look),
        ),
      ],
    );
  }

  Widget _appsCard(WebLook look) {
    final data = _apps.data;
    final list = data?['apps'] is List
        ? (data!['apps'] as List).whereType<Map>().toList()
        : const <Map>[];
    return WebCard(
      title: look.t('apps.title'),
      children: [
        CssText(look.t('apps.help'), style: look.help),
        const SizedBox(height: .75 * rem),
        if (data == null && _apps.problem != null)
          CssText(reasonText(look, _apps.problem!), style: look.help)
        else if (list.isEmpty)
          CssText(look.t('apps.none'), style: look.help)
        else ...[
          for (final a in list)
            Padding(
              padding: const EdgeInsets.only(bottom: .6 * rem),
              child: Container(
                key: ValueKey('app-${a['id']}'),
                padding: const EdgeInsets.all(.8 * rem),
                decoration: BoxDecoration(
                  color: look.raised,
                  border: Border.all(color: look.line),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  runSpacing: .5 * rem,
                  children: [
                    ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 520),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          CssText(
                            '${a['label']}',
                            style: look.body.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          CssText(
                            [
                              for (final s
                                  in (a['scopes'] as List? ?? const []))
                                look.t('apps.scope.$s'),
                            ].join(', '),
                            style: look.help,
                          ),
                          CssText(
                            look.t('apps.dates', {
                              'created': _time(a['created']),
                              'used': a['last_used'] == null
                                  ? look.t('apps.never')
                                  : _time(a['last_used']),
                            }),
                            style: look.help,
                          ),
                        ],
                      ),
                    ),
                    WebButton(
                      key: ValueKey('revoke-${a['id']}'),
                      small: true,
                      kind: WebButtonKind.danger,
                      label: look.t('apps.revoke'),
                      semanticsLabel: look.t('apps.revoke.name', {
                        'app': '${a['label']}',
                      }),
                      onTap: () => _revoke(
                        look,
                        '${a['id']}',
                        look.t('apps.revoke.confirm'),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          const SizedBox(height: .4 * rem),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: WebButton(
              key: const ValueKey('revoke-all'),
              kind: WebButtonKind.danger,
              label: look.t('apps.revoke_all'),
              onTap: () =>
                  _revoke(look, '*', look.t('apps.revoke_all.confirm')),
            ),
          ),
        ],
      ],
    );
  }
}
