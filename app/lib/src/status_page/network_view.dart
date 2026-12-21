/// "Network": status, the trial that must be kept (or is undone by the bridge
/// after three minutes), Wi-Fi (search, join, forget), the addresses and the
/// setup hotspot. The bridge does every check and keeps the trial/undo logic
/// (`api_network.py` → `NetworkService`); this page only asks and shows. A
/// password goes to the bridge and never comes back: the page learns only that
/// one is stored.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../target/target_api.dart';
import 'controls.dart';
import 'details_model.dart';
import 'form_widgets.dart';
import 'live_strings.dart';
import 'look.dart';
import 'shell.dart';
import 'status_page.dart';

class NetworkView extends StatefulWidget {
  const NetworkView({
    super.key,
    required this.channel,
    required this.onFlash,
    required this.onBack,
    this.pollEvery = const Duration(seconds: 3),
  });
  final JsonChannel channel;
  final ValueChanged<Flash> onFlash;
  final VoidCallback onBack;
  final Duration pollEvery;

  @override
  State<NetworkView> createState() => _NetworkViewState();
}

class _NetworkViewState extends State<NetworkView> {
  late final _model = DetailsModel(widget.channel, 'network/status');
  final _ssid = TextEditingController(),
      _psk = TextEditingController(),
      _country = TextEditingController(),
      _hsSsid = TextEditingController(),
      _hsPsk = TextEditingController();
  bool _hidden = false, _busy = false, _seeded = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _model.addListener(_seed);
    _model.load();
    _timer = Timer.periodic(widget.pollEvery, (_) {
      if (!_busy) _model.load();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    _model.removeListener(_seed);
    _model.dispose();
    for (final c in [_ssid, _psk, _country, _hsSsid, _hsPsk]) {
      c.dispose();
    }
    super.dispose();
  }

  Map<String, dynamic> get _config =>
      (_model.data?['config'] as Map?)?.cast<String, dynamic>() ?? const {};

  /// Once: the stored country and hotspot name are the form's start values.
  void _seed() {
    if (_seeded || _model.data == null) return;
    _seeded = true;
    _country.text = '${_config['country'] ?? ''}';
    final hs = _config['hotspot'];
    if (hs is Map) _hsSsid.text = '${hs['ssid']}';
  }

  String _problems(WebLook look, List problems) {
    final out = <String>[];
    for (final p in problems.take(3)) {
      final s = '$p';
      final i = s.indexOf(':');
      final fld = i < 0 ? s : s.substring(0, i);
      final reason = i < 0 ? '' : s.substring(i + 1);
      final fk = 'net.field.$fld', rk = 'net.err.$reason';
      out.add(
        look.t('net.problem', {
          'field': look.t(fk) == fk ? fld : look.t(fk),
          'reason': look.t(rk) == rk ? reason : look.t(rk),
        }),
      );
    }
    return out.join('; ');
  }

  /// Sends one change; says what the bridge answered. Returns true if done.
  Future<bool> _run(
    String path, [
    Map<String, Object?> body = const {},
    String? done,
  ]) async {
    final look = WebLook.of(context);
    setState(() => _busy = true);
    final r = await _model.post(path, body);
    if (!mounted) return false;
    setState(() => _busy = false);
    if (r.body != null) {
      final res = r.body!['result'];
      widget.onFlash(
        Flash(
          look.t(switch (res) {
            'pending' => 'net.saved_pending',
            'confirmed' => 'net.saved',
            'unchanged' => 'net.unchanged',
            'kept' => 'net.trial.kept',
            'undone' => 'net.trial.undone',
            'too_late' => 'net.trial.too_late',
            'busy' => 'net.busy',
            _ => done ?? 'net.saved',
          }),
          error: res == 'too_late' || res == 'busy',
        ),
      );
      await _model.load();
      return res != 'too_late' && res != 'busy';
    }
    final code = r.problem ?? 'bad_response';
    final e = r.error;
    widget.onFlash(
      Flash(switch (code) {
        'invalid' => _problems(look, (e?['problems'] as List?) ?? const []),
        'busy' => look.t('net.busy'),
        'agent_unreachable' => look.t('net.agent_unreachable.help'),
        'unmanaged' => look.t('net.unmanaged.help'),
        'scan_failed' => look.t('net.scan.failed'),
        _ => reasonText(look, code),
      }, error: true),
    );
    await _model.load();
    return false;
  }

  Future<void> _ask(
    String confirmKey,
    String path, [
    Map<String, Object?> body = const {},
  ]) async {
    final look = WebLook.of(context);
    if (!await askConfirm(context, look.t(confirmKey))) return;
    await _run(path, body);
  }

  Future<void> _join(WebLook look) async {
    final body = {
      'ssid': _ssid.text,
      'password': _psk.text,
      'hidden': _hidden,
      if (_country.text.trim().isNotEmpty)
        'country': _country.text.trim().toUpperCase(),
    };
    if (!await askConfirm(context, look.t('net.wifi.join_confirm'))) return;
    if (await _run('network/wifi', body)) _psk.clear();
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHead(title: look.t('net.title'), onBack: widget.onBack),
        ListenableBuilder(
          listenable: _model,
          builder: (context, _) {
            final d = _model.data;
            if (d == null) {
              return CssText(
                _model.problem == null
                    ? look.l('loading')
                    : reasonText(look, _model.problem!),
                style: look.help,
              );
            }
            if (d['managed'] != true) {
              return WebCard(
                title: look.t('net.title'),
                children: [CssText(look.t('net.unmanaged.help'))],
              );
            }
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                ..._trial(look, d),
                _status(look, d),
                const SizedBox(height: rem),
                _wifi(look, d),
                const SizedBox(height: rem),
                _addresses(look),
                const SizedBox(height: rem),
                _hotspot(look),
              ],
            );
          },
        ),
      ],
    );
  }

  List<Widget> _trial(WebLook look, Map<String, dynamic> d) {
    final tr = d['trial'];
    if (tr is! Map) return const [];
    if (tr['state'] == 'pending') {
      final secs = (tr['confirm_in_s'] as num?)?.toInt() ?? 0;
      return [
        WebCard(
          title: look.t('net.trial.title'),
          children: [
            CssText(look.t('net.trial.text')),
            const SizedBox(height: .6 * rem),
            CssText(
              look.t('net.trial.remaining', {'time': clock(secs)}),
              style: look.body.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: .8 * rem),
            Wrap(
              spacing: .6 * rem,
              runSpacing: .5 * rem,
              children: [
                WebButton(
                  key: const ValueKey('net-keep'),
                  kind: WebButtonKind.primary,
                  label: look.t('net.trial.keep'),
                  onTap: _busy ? null : () => _run('network/confirm'),
                ),
                WebButton(
                  key: const ValueKey('net-undo'),
                  label: look.t('net.trial.undo'),
                  onTap: _busy ? null : () => _run('network/revert'),
                ),
              ],
            ),
          ],
        ),
        const SizedBox(height: rem),
      ];
    }
    if (tr['state'] == 'rolled_back') {
      final r = '${tr['reason'] ?? ''}';
      final addrs = (tr['addresses'] as List?)?.join(', ') ?? '';
      return [
        WebCard(
          title: look.t('net.trial.rolled_back'),
          children: [
            if (r.isNotEmpty) CssText(look.t('net.reason.$r')),
            if (addrs.isNotEmpty)
              CssText(look.t('net.trial.had_address', {'addresses': addrs})),
          ],
        ),
        const SizedBox(height: rem),
      ];
    }
    return const [];
  }

  Widget _status(WebLook look, Map<String, dynamic> d) {
    final wifi = d['wifi'] as Map?;
    final hs = d['hotspot'] as Map?;
    final synced = d['time_synchronized'];
    return WebCard(
      title: look.t('net.status'),
      children: [
        FactRow(look.t('net.mode'), look.t('net.state.${d['state']}')),
        if (wifi != null && wifi['ssid'] != null)
          FactRow(look.t('net.wifi'), '${wifi['ssid']}'),
        if (wifi != null && wifi['failure'] != null)
          FactRow(
            look.t('net.last_problem'),
            look.t('net.reason.${wifi['failure']}'),
          ),
        if (hs != null && hs['active'] == true)
          FactRow(
            look.t('net.hotspot'),
            look.t('net.hotspot.active', {
              'ssid': '${hs['ssid']}',
              'address': '${hs['address']}',
              'n': '${hs['stations'] ?? 0}',
            }),
          ),
        if (d['fallback_in_s'] is num)
          FactRow(
            look.t('net.fallback'),
            look.t('net.fallback_in', {'seconds': '${d['fallback_in_s']}'}),
          ),
        if (d['hostname'] != null)
          FactRow(look.t('net.hostname'), '${d['hostname']}'),
        for (final a in (d['addresses'] as List? ?? const []).whereType<Map>())
          FactRow(
            look.t('net.addresses_of', {'name': '${a['name']}'}),
            (a['addresses'] as List).join(', '),
          ),
        FactRow(
          look.t('net.time'),
          look
              .t(
                synced == true
                    ? 'net.time.synced'
                    : synced == false
                    ? 'net.time.not_synced'
                    : 'net.time.unknown',
                {'now': ''},
              )
              .replaceAll(' ()', ''),
        ),
        if (d['firewall'] != null)
          FactRow(
            look.t('net.firewall'),
            look.t(
              d['firewall'] == 'applied'
                  ? 'net.firewall.applied'
                  : 'net.firewall.failed',
            ),
          ),
        if (d['config_error'] == true)
          FactRow(look.t('net.config_error'), look.t('net.config_error.text')),
      ],
    );
  }

  Widget _wifi(WebLook look, Map<String, dynamic> d) {
    final scan = (d['scan'] as Map?) ?? const {};
    final results = (scan['results'] as List? ?? const []).whereType<Map>();
    final saved = _config['wifi'] as Map?;
    final pending = scan['pending'] == true;
    return WebCard(
      title: look.t('net.wifi.title'),
      children: [
        if (saved != null) ...[
          CssText(look.t('net.wifi.saved', {'ssid': '${saved['ssid']}'})),
          const SizedBox(height: .5 * rem),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: WebButton(
              key: const ValueKey('net-forget'),
              small: true,
              kind: WebButtonKind.danger,
              label: look.t('net.wifi.forget'),
              onTap: _busy
                  ? null
                  : () => _ask('net.wifi.forget_confirm', 'network/forget'),
            ),
          ),
          const SizedBox(height: rem),
        ],
        CssText(
          pending
              ? look.t('net.scan.running')
              : scan['supported'] == false
              ? look.t('net.scan.unsupported')
              : scan['age_s'] == null
              ? look.t('net.scan.none')
              : look.t('net.scan.age', {
                  'minutes': '${((scan['age_s'] as num) / 60).floor()}',
                }),
          style: look.help,
        ),
        const SizedBox(height: .5 * rem),
        for (final n in results)
          Padding(
            padding: const EdgeInsets.only(bottom: .4 * rem),
            child: Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: .6 * rem,
              children: [
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 420),
                  child: CssText(
                    '${n['ssid']} · ${look.t('net.security.${n['security']}')}',
                  ),
                ),
                WebButton(
                  key: ValueKey('net-pick-${n['ssid']}'),
                  small: true,
                  label: look.t('net.change'),
                  semanticsLabel: '${look.t('net.wifi.join')} ${n['ssid']}',
                  onTap: n['joinable'] == true
                      ? () => setState(() => _ssid.text = '${n['ssid']}')
                      : null,
                ),
              ],
            ),
          ),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('net-scan'),
            small: true,
            label: look.t('net.scan.again'),
            onTap: _busy || pending
                ? null
                : () async {
                    if (await _run(
                      'network/scan',
                      const {},
                      'net.scan.started',
                    )) {
                      widget.onFlash(Flash(look.t('net.scan.started')));
                    }
                  },
          ),
        ),
        WebField(
          key: const ValueKey('field-net-ssid'),
          label: look.t('net.wifi.ssid'),
          controller: _ssid,
          help: look.t('net.wifi.other_help'),
        ),
        WebField(
          key: const ValueKey('field-net-psk'),
          label: look.t('net.wifi.password'),
          controller: _psk,
          secret: true,
          help: look.t('net.wifi.password_help'),
          hint: saved != null ? look.t('net.wifi.password_keep') : null,
        ),
        if (_config['country'] == null)
          WebField(
            key: const ValueKey('field-net-country'),
            label: look.t('net.country'),
            controller: _country,
            help: look.t('net.country.help'),
            maxLength: 2,
          ),
        const SizedBox(height: .8 * rem),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('net-hidden'),
            small: true,
            label: look.t('net.wifi.hidden'),
            pressed: _hidden,
            onTap: () => setState(() => _hidden = !_hidden),
          ),
        ),
        WebHelp(look.t('net.wifi.hidden_help')),
        const SizedBox(height: .8 * rem),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('net-join'),
            kind: WebButtonKind.primary,
            label: look.t('net.wifi.join'),
            onTap: _busy ? null : () => _join(look),
          ),
        ),
      ],
    );
  }

  Widget _addresses(WebLook look) {
    final saved = _config['wifi'] as Map?;
    final eth = _config['ethernet'] as Map?;
    return WebCard(
      title: look.t('net.ip.title'),
      children: [
        CssText(look.t('net.ip.help'), style: look.help),
        if (eth != null)
          _IpForm(
            key: const ValueKey('ip-ethernet'),
            iface: 'ethernet',
            title: look.t('net.ip.ethernet'),
            initial: eth,
            busy: _busy,
            onSave: (b) => _ask('net.ip.confirm', 'network/ip', b),
          ),
        if (saved != null)
          _IpForm(
            key: const ValueKey('ip-wifi'),
            iface: 'wifi',
            title: look.t('net.ip.wifi', {'ssid': '${saved['ssid']}'}),
            initial: saved,
            busy: _busy,
            onSave: (b) => _ask('net.ip.confirm', 'network/ip', b),
          ),
      ],
    );
  }

  Widget _hotspot(WebLook look) {
    final hs = _config['hotspot'] as Map?;
    return WebCard(
      title: look.t('net.hotspot.title'),
      children: [
        CssText(
          hs == null ? look.t('net.hotspot.none') : look.t('net.hotspot.help'),
          style: look.help,
        ),
        WebField(
          key: const ValueKey('field-hs-country'),
          label: look.t('net.country'),
          controller: _country,
          help: look.t('net.country.help'),
          maxLength: 2,
        ),
        WebField(
          key: const ValueKey('field-hs-ssid'),
          label: look.t('net.hotspot.ssid'),
          controller: _hsSsid,
        ),
        WebField(
          key: const ValueKey('field-hs-psk'),
          label: look.t('net.hotspot.password'),
          controller: _hsPsk,
          secret: true,
          help: look.t('net.hotspot.password_help'),
          hint: hs?['psk_set'] == true
              ? look.t('net.hotspot.password_keep')
              : null,
        ),
        const SizedBox(height: 1.1 * rem),
        Wrap(
          spacing: .6 * rem,
          runSpacing: .5 * rem,
          children: [
            WebButton(
              key: const ValueKey('hotspot-save'),
              kind: WebButtonKind.primary,
              label: look.t('action.save'),
              onTap: _busy
                  ? null
                  : () async {
                      final ok = await _run('network/hotspot', {
                        'country': _country.text.trim().toUpperCase(),
                        'ssid': _hsSsid.text,
                        'password': _hsPsk.text,
                      });
                      if (ok) _hsPsk.clear();
                    },
            ),
            if (hs != null)
              WebButton(
                key: const ValueKey('hotspot-remove'),
                kind: WebButtonKind.danger,
                label: look.t('net.hotspot.remove'),
                onTap: _busy
                    ? null
                    : () => _ask(
                        'net.hotspot.remove_confirm',
                        'network/hotspot/remove',
                      ),
              ),
          ],
        ),
      ],
    );
  }
}

/// IPv4/IPv6 of one connection: automatic or a fixed address.
class _IpForm extends StatefulWidget {
  const _IpForm({
    super.key,
    required this.iface,
    required this.title,
    required this.initial,
    required this.busy,
    required this.onSave,
  });
  final String iface, title;
  final Map initial;
  final bool busy;
  final ValueChanged<Map<String, Object?>> onSave;

  @override
  State<_IpForm> createState() => _IpFormState();
}

class _IpFormState extends State<_IpForm> {
  late String _m4, _m6;
  final _c = <String, TextEditingController>{};

  TextEditingController _ctl(String k) =>
      _c.putIfAbsent(k, () => TextEditingController());

  @override
  void initState() {
    super.initState();
    for (final v in const ['ipv4', 'ipv6']) {
      final b = (widget.initial[v] as Map?) ?? const {};
      _ctl('$v.address').text = '${b['address'] ?? ''}';
      _ctl('$v.gateway').text = '${b['gateway'] ?? ''}';
      final dns = b['dns'];
      _ctl('$v.dns').text = dns is List ? dns.join(' ') : '${dns ?? ''}';
    }
    _m4 = '${(widget.initial['ipv4'] as Map?)?['method'] ?? 'dhcp'}';
    _m6 = '${(widget.initial['ipv6'] as Map?)?['method'] ?? 'auto'}';
  }

  @override
  void dispose() {
    for (final c in _c.values) {
      c.dispose();
    }
    super.dispose();
  }

  Map<String, Object?> _block(String v, String method) => {
    'method': method,
    if (method == 'static') ...{
      'address': _ctl('$v.address').text.trim(),
      'gateway': _ctl('$v.gateway').text.trim(),
      'dns': _ctl('$v.dns').text.trim(),
    },
  };

  Widget _methods(
    WebLook look,
    String v,
    List<String> options,
    String current,
    ValueChanged<String> pick,
  ) => Wrap(
    spacing: .5 * rem,
    runSpacing: .4 * rem,
    children: [
      for (final o in options)
        WebButton(
          key: ValueKey('ip-${widget.iface}-$v-$o'),
          small: true,
          label: look.t('net.ip.$o'),
          pressed: current == o,
          onTap: () => setState(() => pick(o)),
        ),
    ],
  );

  List<Widget> _static(WebLook look, String v) => [
    WebField(
      key: ValueKey('field-${widget.iface}-$v-address'),
      label: look.t('net.ip.address${v == 'ipv4' ? 4 : 6}'),
      controller: _ctl('$v.address'),
      help: look.t('net.ip.address${v == 'ipv4' ? 4 : 6}_help'),
    ),
    WebField(
      key: ValueKey('field-${widget.iface}-$v-gateway'),
      label: look.t('net.ip.gateway'),
      controller: _ctl('$v.gateway'),
    ),
    WebField(
      key: ValueKey('field-${widget.iface}-$v-dns'),
      label: look.t('net.ip.dns'),
      controller: _ctl('$v.dns'),
      help: look.t('net.ip.dns_help'),
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 1.2 * rem),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          CssText(
            widget.title,
            style: look.body.copyWith(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: .5 * rem),
          CssText(look.t('net.ip.v4_method'), style: look.help),
          _methods(look, 'ipv4', const ['dhcp', 'static'], _m4, (o) => _m4 = o),
          if (_m4 == 'static') ..._static(look, 'ipv4'),
          const SizedBox(height: .7 * rem),
          CssText(look.t('net.ip.v6_method'), style: look.help),
          _methods(
            look,
            'ipv6',
            const ['auto', 'static', 'off'],
            _m6,
            (o) => _m6 = o,
          ),
          if (_m6 == 'static') ..._static(look, 'ipv6'),
          const SizedBox(height: .9 * rem),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: WebButton(
              key: ValueKey('ip-${widget.iface}-save'),
              kind: WebButtonKind.primary,
              label: look.t('action.save'),
              onTap: widget.busy
                  ? null
                  : () => widget.onSave({
                      'iface': widget.iface,
                      'ipv4': _block('ipv4', _m4),
                      'ipv6': _block('ipv6', _m6),
                    }),
            ),
          ),
        ],
      ),
    );
  }
}
