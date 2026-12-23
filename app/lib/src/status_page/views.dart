/// The other pages of the classic web UI as native Flutter widgets in the
/// same frame: pairing (window, confirmation, paired phones), system,
/// diagnostics and the settings overview. Data and actions only through the
/// [StatusPort] and the channel the app was given.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../status.dart';
import '../target/target_api.dart';
import 'controls.dart';
import 'details_model.dart';
import 'devices_model.dart';
import 'download.dart';
import 'files.dart';
import 'live_strings.dart';
import 'form_widgets.dart';
import 'look.dart';
import 'port.dart';
import 'shell.dart';
import 'sparkline.dart';
import 'status_page.dart';

typedef FlashSink = void Function(Flash flash);

Widget _h1(WebLook look, String text) => pageTitle(look, text);

/// `.grid.two`: two columns from 900 px, else one.
Widget _two(BuildContext context, List<Widget> cards) {
  final wide = MediaQuery.sizeOf(context).width >= 900 && cards.length > 1;
  if (!wide) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final c in cards)
          Padding(
            padding: const EdgeInsets.only(bottom: rem),
            child: c,
          ),
      ],
    );
  }
  return Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      for (final (i, c) in cards.indexed) ...[
        if (i > 0) const SizedBox(width: rem),
        Expanded(child: c),
      ],
    ],
  );
}

/// `thermal.<state>`; a state this page does not know reads as unknown, never as a key.
String _thermal(WebLook look, String state) {
  final text = look.t('thermal.$state');
  return text == 'thermal.$state' ? look.t('thermal.unknown') : text;
}

/// A page that needs data: shows the problem card until the port has some.
class _NeedsData extends StatelessWidget {
  const _NeedsData({required this.port, required this.child, this.onSignIn});
  final StatusPort port;
  final Widget Function(StatusPageData data) child;
  final VoidCallback? onSignIn;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: port,
    builder: (context, _) {
      if (!port.hasData) return LiveProblem(port: port, onSignIn: onSignIn);
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (port.load != StatusLoad.ready)
            OfflineBanner(port: port, onSignIn: onSignIn),
          child(port.data),
        ],
      );
    },
  );
}

// ------------------------------------------------------------------------------------------ pairing
class PairingView extends StatefulWidget {
  const PairingView({
    super.key,
    required this.port,
    required this.channel,
    required this.onFlash,
    this.onSignIn,
  });
  final StatusPort port;
  final JsonChannel channel;
  final FlashSink onFlash;
  final VoidCallback? onSignIn;

  @override
  State<PairingView> createState() => _PairingViewState();
}

class _PairingViewState extends State<PairingView> with WidgetsBindingObserver {
  late final DevicesModel _devices = DevicesModel(widget.channel);
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(_devices.refresh());
    _timer = Timer.periodic(const Duration(seconds: 4), (_) {
      unawaited(_devices.refresh());
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final on = state == AppLifecycleState.resumed;
    _timer?.cancel();
    if (on) {
      unawaited(_devices.refresh());
      _timer = Timer.periodic(const Duration(seconds: 4), (_) {
        unawaited(_devices.refresh());
      });
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    _devices.dispose();
    super.dispose();
  }

  Future<void> _tell(
    Future<String?> action,
    String okKey, {
    String? okText,
  }) async {
    final look = WebLook.of(context);
    final why = await action;
    if (!mounted) return;
    widget.onFlash(
      why == null
          ? Flash(okText ?? look.t(okKey))
          : Flash(reasonText(look, why), error: true),
    );
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final port = widget.port;
    return _NeedsData(
      port: port,
      onSignIn: widget.onSignIn,
      child: (data) {
        final p = data.status.pairing;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _h1(look, look.t('nav.pairing')),
            if (port.pairingRequest case final r?)
              PairingConfirmCard(
                request: r,
                onAnswer: (allow) => _tell(
                  port.decidePairing(r.id, allow),
                  allow ? 'flash.pairing_confirmed' : 'flash.pairing_denied',
                ),
              )
            else if (p.open && p.refusal != null)
              PairingRefusalCard(why: p.refusal!),
            _two(context, [
              WebCard(
                title: look.t('pairing.window'),
                children: [
                  WebButton(
                    label: p.open
                        ? look.t('pairing.close')
                        : look.t('pairing.open', {
                            'duration': look.duration(data.pairingSeconds),
                          }),
                    pressed: p.open,
                    fullWidth: true,
                    onTap: () => _tell(
                      p.open ? port.closePairing() : port.openPairing(),
                      p.open ? 'flash.pairing_closed' : 'flash.pairing_opened',
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.only(top: .6 * rem),
                    child: p.open
                        ? CssText(
                            look.t('pairing.open_for', {
                              'name': data.deviceName,
                              'seconds': p.remainingS,
                            }),
                            style: look.body
                                .copyWith(
                                  fontWeight: FontWeight.w700,
                                  color: look.accent,
                                )
                                .merge(look.tabular),
                          )
                        : WebHelp(
                            look.t('pairing.help', {'name': data.deviceName}),
                          ),
                  ),
                  WebHelp(
                    look.t('pairing.guest_hint', {'name': data.deviceName}),
                  ),
                ],
              ),
              ListenableBuilder(
                listenable: _devices,
                builder: (context, _) => _DevicesCard(
                  model: _devices,
                  onSignIn: widget.onSignIn,
                  onChange: (action, okKey) => _tell(action, okKey),
                ),
              ),
            ]),
          ],
        );
      },
    );
  }
}

class _DevicesCard extends StatelessWidget {
  const _DevicesCard({
    required this.model,
    required this.onChange,
    this.onSignIn,
  });
  final DevicesModel model;
  final void Function(Future<String?> action, String okKey) onChange;
  final VoidCallback? onSignIn;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final list = model.list;
    final Widget body;
    if (list == null) {
      body = CssText(
        model.problem == null
            ? look.l('devices.loading')
            : reasonText(look, model.problem!),
        key: const ValueKey('devices-problem'),
      );
    } else if (!list.available) {
      body = CssText(
        look.l('pairing.available'),
        style: look.body.copyWith(color: look.muted),
      );
    } else if (list.devices.isEmpty) {
      body = CssText(
        look.t('pairing.no_devices'),
        style: look.body.copyWith(color: look.muted),
      );
    } else {
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final d in list.devices)
            Padding(
              padding: const EdgeInsets.only(bottom: .4 * rem),
              child: DeviceRow(device: d, model: model, onChange: onChange),
            ),
        ],
      );
    }
    return WebCard(
      title: look.t('pairing.devices'),
      children: [
        if (model.problem != null && list != null)
          Padding(
            padding: const EdgeInsets.only(bottom: .5 * rem),
            child: CssText(
              reasonText(look, model.problem!),
              style: look.body.copyWith(color: look.warn),
            ),
          ),
        body,
        WebHelp(look.t('pairing.one_source')),
      ],
    );
  }
}

class DeviceRow extends StatelessWidget {
  const DeviceRow({
    super.key,
    required this.device,
    required this.model,
    required this.onChange,
  });
  final PhoneDevice device;
  final DevicesModel model;
  final void Function(Future<String?> action, String okKey) onChange;

  Future<void> _rename(BuildContext context) async {
    // dialogs live above the page's WebLookScope: hand the look in
    final look = WebLook.of(context);
    final text = await showDialog<String>(
      context: context,
      builder: (ctx) => _RenameDialog(device: device, look: look),
    );
    if (text != null) {
      onChange(model.setLabel(device.address, text), 'flash.saved');
    }
  }

  Future<bool> _ask(BuildContext context, String text) async {
    final look = WebLook.of(context);
    return await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            content: Text(text),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(ctx, false),
                child: Text(look.l('cancel')),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(ctx, true),
                child: Text(look.l('yes')),
              ),
            ],
          ),
        ) ??
        false;
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final d = device;
    final shown = d.shownName;
    var status = d.connected
        ? look.t('state.connected')
        : look.t('state.not_connected');
    var color = d.connected ? look.ok : look.muted;
    var dot = d.connected ? look.ok : look.line;
    if (d.switchable) {
      if (!d.enabled) {
        status = look.t(
          d.pending ? 'pairing.disabled.pending' : 'pairing.disabled',
        );
        color = look.warn;
        dot = look.warn;
      } else if (d.pending) {
        status = look.t('pairing.enabled.pending');
        color = look.warn;
        dot = look.warn;
      }
    }
    return Container(
      decoration: BoxDecoration(
        color: look.raised,
        border: Border.all(color: look.line),
        borderRadius: BorderRadius.circular(10),
      ),
      clipBehavior: Clip.antiAlias,
      child: DecoratedBox(
        decoration: BoxDecoration(
          border: Border(left: BorderSide(color: dot, width: 3)),
        ),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(
            .75 * rem - 3,
            .3 * rem,
            .4 * rem,
            .3 * rem,
          ),
          child: Row(
            children: [
              Expanded(
                child: MergeSemantics(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        shown,
                        style: look.body.copyWith(fontWeight: FontWeight.w600),
                      ),
                      Text(
                        status,
                        style: look.body.copyWith(
                          fontSize: .85 * rem,
                          color: color,
                          fontWeight: d.connected || color == look.warn
                              ? FontWeight.w600
                              : FontWeight.w400,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              if (d.switchable)
                _Switch(
                  on: d.enabled,
                  label: look.t('pairing.allow.name', {'device': shown}),
                  onTap: () async {
                    if (d.enabled &&
                        !await _ask(
                          context,
                          look.t('pairing.disable.confirm'),
                        )) {
                      return;
                    }
                    onChange(
                      model.setEnabled(d.address, !d.enabled),
                      d.enabled
                          ? 'flash.device_disabled'
                          : 'flash.device_enabled',
                    );
                  },
                ),
              IconButton(
                tooltip: look.t('pairing.rename'),
                icon: const Icon(Icons.edit_outlined, size: 18),
                color: look.muted,
                onPressed: () => _rename(context),
              ),
              IconButton(
                tooltip: look.t('pairing.forget.name', {'device': shown}),
                icon: const Icon(Icons.delete_outline, size: 18),
                color: look.muted,
                onPressed: () async {
                  if (await _ask(context, look.t('pairing.remove.confirm'))) {
                    onChange(model.remove(d.address), 'flash.device_removed');
                  }
                },
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// `button.sw`: the permission switch of a phone (role switch, 44 x 40).
class _Switch extends StatelessWidget {
  const _Switch({required this.on, required this.label, required this.onTap});
  final bool on;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Pressable(
      onTap: onTap,
      toggled: on,
      builder: (context, hover, focus) => FocusOutline(
        show: focus,
        child: Semantics(
          label: label,
          child: SizedBox(
            width: 44,
            height: 40,
            child: CustomPaint(painter: _SwitchPainter(on, look)),
          ),
        ),
      ),
    );
  }
}

class _SwitchPainter extends CustomPainter {
  const _SwitchPainter(this.on, this.look);
  final bool on;
  final WebLook look;

  @override
  void paint(Canvas canvas, Size size) {
    final track = RRect.fromRectAndRadius(
      Rect.fromLTWH(0, 9, size.width, size.height - 18),
      const Radius.circular(999),
    );
    canvas.drawRRect(track, Paint()..color = on ? look.accent : look.line);
    canvas.drawRRect(
      track.deflate(.5),
      Paint()
        ..style = PaintingStyle.stroke
        ..color = on ? look.accent : look.muted,
    );
    canvas.drawCircle(
      Offset(on ? 32 : 12, size.height / 2),
      8,
      Paint()..color = on ? look.accentInk : look.muted,
    );
  }

  @override
  bool shouldRepaint(_SwitchPainter old) => old.on != on || old.look != look;
}

// ------------------------------------------------------------------------------------------ system
class SystemView extends StatefulWidget {
  const SystemView({
    super.key,
    required this.port,
    this.onSignIn,
    this.channel,
  });
  final StatusPort port;
  final VoidCallback? onSignIn;

  /// Non-null (web session): trends, network and MQTT detail of `system/details`.
  final JsonChannel? channel;

  static String uptime(WebLook look, num? s) => _SystemBody.uptime(look, s);

  @override
  State<SystemView> createState() => _SystemViewState();
}

class _SystemViewState extends State<SystemView> {
  DetailsModel? _details;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    final c = widget.channel;
    if (c != null) {
      _details = DetailsModel(c, 'system/details')..load();
      // the bridge samples every 30 s
      _timer = Timer.periodic(
        const Duration(seconds: 30),
        (_) => _details?.load(),
      );
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _details?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _SystemBody(
    port: widget.port,
    onSignIn: widget.onSignIn,
    details: _details,
  );
}

class _SystemBody extends StatelessWidget {
  const _SystemBody({required this.port, this.onSignIn, this.details});
  final StatusPort port;
  final VoidCallback? onSignIn;
  final DetailsModel? details;

  /// views.mqtt_text: with the details the broker / the last error, else the short state.
  String _mqttText(WebLook look, bool enabled, bool connected) {
    final m = details?.data?['mqtt'];
    if (m is Map) {
      if (m['enabled'] != true) return look.t('mqtt.disabled');
      return m['connected'] == true
          ? look.t('mqtt.connected', {'broker': '${m['broker'] ?? ''}'})
          : look.t('mqtt.disconnected', {'error': '${m['last_error'] ?? '–'}'});
    }
    return !enabled
        ? look.t('mqtt.disabled')
        : connected
        ? look.l('sys.mqtt_connected')
        : look.l('sys.mqtt_disconnected');
  }

  Widget _trendCard(WebLook look, Map<String, dynamic>? d) {
    final t = d?['trend'];
    List<num?> series(String k) => t is Map && t[k] is List
        ? [for (final v in t[k] as List) v is num ? v : null]
        : const [];
    return Padding(
      padding: const EdgeInsets.only(bottom: rem),
      child: WebCard(
        title: look.t('sys.trend'),
        children: [
          Sparkline(
            key: const ValueKey('trend-cpu'),
            values: series('cpu'),
            label: look.t('sys.cpu'),
            unit: ' %',
          ),
          Sparkline(
            key: const ValueKey('trend-temperature'),
            values: series('temperature'),
            label: look.t('sys.temp'),
            unit: ' °C',
          ),
          Sparkline(
            key: const ValueKey('trend-memory'),
            values: series('memory'),
            label: look.t('sys.memory'),
            unit: ' %',
          ),
        ],
      ),
    );
  }

  Widget _networkCard(WebLook look, Map<String, dynamic>? d) {
    final n = d?['network'];
    final rows = n is List ? n.whereType<Map>().toList() : const <Map>[];
    return WebCard(
      title: look.t('sys.network'),
      children: [
        if (rows.isEmpty) CssText('–', style: look.help),
        for (final r in rows)
          Padding(
            padding: const EdgeInsets.only(bottom: .4 * rem),
            child: MergeSemantics(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  CssText('${r['name']}'.toUpperCase(), style: look.label()),
                  CssText(
                    look.t('sys.net_value', {
                          'rx': '${r['rx_mb']}',
                          'tx': '${r['tx_mb']}',
                        }) +
                        (r['wifi_signal_dbm'] != null
                            ? ' · ${look.t('sys.wifi', {'dbm': '${r['wifi_signal_dbm']}'})}'
                            : ''),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }

  static String uptime(WebLook look, num? s) {
    if (s == null) return '–';
    final v = s.toInt();
    final d = v ~/ 86400, h = v % 86400 ~/ 3600, m = v % 3600 ~/ 60;
    return d > 0 ? '${d}d ${h}h ${m}m' : '${h}h ${m}m';
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return _NeedsData(
      port: port,
      onSignIn: onSignIn,
      child: (data) {
        final s = data.system;
        final thermal = s.thermalState;
        final d = details;
        Widget metric(String key, String value, [String? small]) =>
            MergeSemantics(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  CssText(
                    look.t(key).toUpperCase(),
                    semanticsLabel: look.t(key),
                    style: look.label(),
                  ),
                  Padding(
                    padding: const EdgeInsets.only(top: .15 * rem),
                    child: CssText(
                      value,
                      style: look.body
                          .copyWith(
                            fontSize: 1.6 * rem,
                            fontWeight: FontWeight.w600,
                          )
                          .merge(look.tabular),
                    ),
                  ),
                  if (small != null)
                    CssText(
                      small,
                      style: look.body.copyWith(
                        fontSize: .78 * rem,
                        color: look.muted,
                      ),
                    ),
                ],
              ),
            );
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _h1(look, look.t('nav.system')),
            WebCard(
              title: look.t('sys.health'),
              children: [
                Wrap(
                  spacing: 2 * rem,
                  runSpacing: rem,
                  children: [
                    metric('sys.cpu', WebLook.fmt(s.cpuPercent, '%')),
                    metric(
                      'sys.temp',
                      WebLook.fmt(s.temperatureC, ' °C'),
                      thermal == null ? null : _thermal(look, thermal),
                    ),
                    metric(
                      'sys.load',
                      s.load == null || s.load!.isEmpty
                          ? '–'
                          : s.load!.join(' / '),
                    ),
                    metric(
                      'sys.memory',
                      WebLook.fmt(s.memoryPercent, '%'),
                      '${WebLook.fmt(s.memoryFreeMb, ' MB')} ${look.t('sys.free')}',
                    ),
                    metric(
                      'sys.storage',
                      WebLook.fmt(s.storagePercent, '%'),
                      '${WebLook.fmt(s.storageFreeMb, ' MB')} ${look.t('sys.free')}',
                    ),
                    metric('sys.uptime', uptime(look, s.uptimeS)),
                  ],
                ),
              ],
            ),
            const SizedBox(height: rem),
            if (d != null)
              ListenableBuilder(
                listenable: d,
                builder: (context, _) => _trendCard(look, d.data),
              ),
            _two(context, [
              WebCard(
                title: look.t('sys.mqtt'),
                children: [
                  ListenableBuilder(
                    listenable: details ?? port,
                    builder: (context, _) => CssText(
                      _mqttText(look, s.mqttEnabled, s.mqttConnected),
                      key: const ValueKey('mqtt-text'),
                    ),
                  ),
                ],
              ),
              if (d != null)
                ListenableBuilder(
                  listenable: d,
                  builder: (context, _) => _networkCard(look, d.data),
                ),
              WebCard(
                title: look.l('sys.details'),
                children: [
                  CssText(
                    '${look.l('sys.audio_stack')}: ${s.audioStack ?? '–'}',
                  ),
                  CssText('$productName ${data.status.version}'),
                ],
              ),
            ]),
          ],
        );
      },
    );
  }
}

// ------------------------------------------------------------------------------------------ diagnostics
class DiagnosticsView extends StatefulWidget {
  const DiagnosticsView({
    super.key,
    required this.port,
    required this.onFlash,
    required this.onOpenClassic,
    this.onSignIn,
    this.channel,
  });
  final StatusPort port;
  final FlashSink onFlash;
  final ValueChanged<String> onOpenClassic;
  final VoidCallback? onSignIn;

  /// Non-null (web session): log lines, faults, Lyrion check, diagnostics file.
  final JsonChannel? channel;

  @override
  State<DiagnosticsView> createState() => _DiagnosticsViewState();
}

class _DiagnosticsViewState extends State<DiagnosticsView> {
  DetailsModel? _details;

  @override
  void initState() {
    super.initState();
    final c = widget.channel;
    if (c != null) _details = DetailsModel(c, 'diagnostics/details')..load();
  }

  @override
  void dispose() {
    _details?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _DiagnosticsBody(
    port: widget.port,
    onFlash: widget.onFlash,
    onOpenClassic: widget.onOpenClassic,
    onSignIn: widget.onSignIn,
    details: _details,
  );
}

class _DiagnosticsBody extends StatelessWidget {
  const _DiagnosticsBody({
    required this.port,
    required this.onFlash,
    required this.onOpenClassic,
    this.onSignIn,
    this.details,
  });
  final StatusPort port;
  final FlashSink onFlash;
  final ValueChanged<String> onOpenClassic;
  final VoidCallback? onSignIn;
  final DetailsModel? details;

  static String _time(Object? t) {
    if (t is! num) return '';
    final d = DateTime.fromMillisecondsSinceEpoch((t * 1000).round());
    String two(int n) => n.toString().padLeft(2, '0');
    return '${d.year}-${two(d.month)}-${two(d.day)} '
        '${two(d.hour)}:${two(d.minute)}:${two(d.second)}';
  }

  Future<void> _check(WebLook look) async {
    final r = await details!.post('diagnostics/check');
    final b = r.body;
    if (b == null) {
      onFlash(
        Flash(
          r.problem == 'not_configured'
              ? look.t('state.not_configured')
              : reasonText(look, r.problem ?? 'bad_response'),
          error: r.problem != 'not_configured',
        ),
      );
    } else if (b['reachable'] == true) {
      onFlash(Flash(look.t('diag.check.ok', {'version': '${b['version']}'})));
    } else {
      onFlash(
        Flash(
          look.t('diag.check.fail', {'server': '${b['server']}'}),
          error: true,
        ),
      );
    }
  }

  Future<void> _download(WebLook look) async {
    final r = await details!.readText('diagnostics/bundle');
    if (r.text == null) {
      onFlash(
        Flash(reasonText(look, r.problem ?? 'bad_response'), error: true),
      );
    } else {
      switch (await saveFile(
        'bridge-diagnostics.json',
        'application/json',
        r.text!,
      )) {
        case SaveResult.saved:
          if (filePlatform != null) {
            onFlash(Flash(look.l('diag.download.saved')));
          }
        case SaveResult.cancelled:
          onFlash(Flash(look.l('file.cancelled')));
        case SaveResult.failed:
          onFlash(Flash(look.l('download_failed'), error: true));
      }
    }
  }

  List<Widget> _detailCards(WebLook look, DetailsModel d) {
    final data = d.data;
    final faults = data?['faults'] is List
        ? (data!['faults'] as List).whereType<Map>().toList()
        : const <Map>[];
    final logs = data?['logs'] is List
        ? (data!['logs'] as List).whereType<Map>().toList()
        : const <Map>[];
    return [
      WebCard(
        title: look.t('diag.lyrion'),
        children: [
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: WebButton(
              key: const ValueKey('diag-check'),
              label: look.t('diag.check'),
              onTap: () => _check(look),
            ),
          ),
          WebHelp(look.t('diag.lyrion.help')),
        ],
      ),
      WebCard(
        title: look.t('diag.bundle'),
        children: [
          CssText(look.t('diag.bundle.help'), style: look.help),
          const SizedBox(height: .6 * rem),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: WebButton(
              key: const ValueKey('diag-download'),
              label: look.t('diag.download'),
              onTap: () => _download(look),
            ),
          ),
        ],
      ),
      WebCard(
        title: look.t('diag.faults'),
        children: [
          if (d.problem != null && data == null)
            CssText(reasonText(look, d.problem!), style: look.help)
          else if (faults.isEmpty)
            CssText(look.t('diag.no_faults'), style: look.help)
          else
            for (final f in faults)
              CssText(
                '${_time(f['t'])} · ${f['kind']}: ${f['detail']}',
                style: look.body.copyWith(fontSize: .9 * rem),
              ),
        ],
      ),
      WebCard(
        title: look.t('diag.logs'),
        children: [
          _LogBox(
            label: look.t('diag.logs'),
            text: logs.map((l) => '${_time(l['t'])}  ${l['text']}').join('\n'),
          ),
          const SizedBox(height: .6 * rem),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: WebButton(
              key: const ValueKey('diag-reload'),
              small: true,
              label: look.l('reload'),
              onTap: d.load,
            ),
          ),
        ],
      ),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return _NeedsData(
      port: port,
      onSignIn: onSignIn,
      child: (data) {
        final states = data.status.states;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _h1(look, look.t('nav.diagnostics')),
            _two(context, [
              WebCard(
                title: look.t('diag.test'),
                children: [
                  if (port.testSoundAvailable) ...[
                    Align(
                      alignment: AlignmentDirectional.centerStart,
                      child: WebButton(
                        label: look.t('action.test_sound'),
                        kind: WebButtonKind.primary,
                        onTap: () async {
                          final why = await port.playTestSound();
                          onFlash(
                            why == null
                                ? Flash(look.t('diag.test.started'))
                                : Flash(
                                    look.t('diag.test.refused', {
                                      'reason': refusalText(look, why),
                                    }),
                                    error: true,
                                  ),
                          );
                        },
                      ),
                    ),
                    WebHelp(look.t('diag.test.help')),
                  ] else
                    WebHelp(
                      look.native
                          ? look.l('diag.test.needs_manage')
                          : look.t('diag.test.unavailable'),
                    ),
                ],
              ),
              WebCard(
                title: look.t('diag.states'),
                children: [
                  Wrap(
                    spacing: 1.75 * rem,
                    runSpacing: .75 * rem,
                    children: [
                      for (final e in states.entries)
                        MergeSemantics(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              CssText(
                                look.t('dim.${e.key}').toUpperCase(),
                                semanticsLabel: look.t('dim.${e.key}'),
                                style: look.label(),
                              ),
                              CssText(
                                e.value.isEmpty
                                    ? '–'
                                    : look.t('state.${e.value}'),
                                style: look.body.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ],
                          ),
                        ),
                    ],
                  ),
                ],
              ),
            ]),
            if (details != null)
              ListenableBuilder(
                listenable: details!,
                builder: (context, _) => Padding(
                  padding: const EdgeInsets.only(top: rem),
                  child: Builder(
                    builder: (context) {
                      final cards = _detailCards(look, details!);
                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          _two(context, cards.sublist(0, 2)),
                          for (final c in cards.sublist(2))
                            Padding(
                              padding: const EdgeInsets.only(bottom: rem),
                              child: c,
                            ),
                        ],
                      );
                    },
                  ),
                ),
              ),
            // With the management right the log, the diagnostic file and the Lyrion check work here; the classic page is the way out
            // only where they cannot (no right, the web build without it, or a bridge whose details do not load).
            ListenableBuilder(
              listenable: details ?? port,
              builder: (context, _) {
                if (look.native ||
                    (details != null && details!.problem == null)) {
                  return const SizedBox.shrink();
                }
                return Padding(
                  padding: const EdgeInsets.only(top: rem),
                  child: WebCard(
                    children: [
                      CssText(look.l('diag.classic')),
                      const SizedBox(height: .5 * rem),
                      Align(
                        alignment: AlignmentDirectional.centerStart,
                        child: TextLink(
                          label: look.l('classic'),
                          onTap: () => onOpenClassic('/diagnostics'),
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
          ],
        );
      },
    );
  }
}

// ------------------------------------------------------------------------------------------ settings
/// views.SECTIONS; those with a Flutter page open it, the others the classic page.
const settingsSections = [
  'target',
  'playback',
  'bluetooth',
  'access',
  'mqtt',
  'logging',
  'appearance',
  'security',
  'network',
  'update',
  'backup',
];

/// Sections that exist in this interface (the rest opens the classic page).
const flutterSections = {'target'};

/// Sections with a form page of their own: only with the WebUI session (the
/// app's token has no settings function, see api_settings.py).
const sessionSections = {
  'playback',
  'bluetooth',
  'mqtt',
  'access',
  'security',
  'network',
  'update',
  'backup',
  'logging',
  'appearance',
};

class SettingsView extends StatelessWidget {
  const SettingsView({
    super.key,
    required this.onOpenSection,
    required this.onOpenClassic,
    this.sections = flutterSections,
  });

  /// The sections this interface has pages for.
  final Set<String> sections;

  /// Section name of [flutterSections].
  final ValueChanged<String> onOpenSection;
  final ValueChanged<String> onOpenClassic;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _h1(look, look.t('nav.settings')),
        for (final n in settingsSections)
          Padding(
            padding: const EdgeInsets.only(bottom: .5 * rem),
            child: _SectionLink(
              key: ValueKey('section-$n'),
              title: look.t('settings.$n'),
              classic: !sections.contains(n),
              onTap: () => sections.contains(n)
                  ? onOpenSection(n)
                  : onOpenClassic('/settings/$n'),
            ),
          ),
        if (!look.native) WebHelp(look.l('settings.classic_hint')),
      ],
    );
  }
}

class _SectionLink extends StatelessWidget {
  const _SectionLink({
    super.key,
    required this.title,
    required this.classic,
    required this.onTap,
  });
  final String title;
  final bool classic;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    if (look.native) {
      return Card(
        margin: EdgeInsets.zero,
        child: ListTile(
          title: Text(title),
          subtitle: classic ? Text(look.l('settings.classic')) : null,
          trailing: Icon(
            classic ? Icons.open_in_new : Icons.chevron_right,
            color: look.muted,
          ),
          onTap: onTap,
        ),
      );
    }
    return Pressable(
      link: true,
      onTap: onTap,
      builder: (context, hover, focus) => FocusOutline(
        show: focus,
        child: Container(
          constraints: const BoxConstraints(minHeight: 56),
          padding: const EdgeInsets.symmetric(
            horizontal: rem,
            vertical: .6 * rem,
          ),
          decoration: BoxDecoration(
            color: look.surface,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: hover ? look.accent : look.line),
          ),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: look.body.copyWith(fontWeight: FontWeight.w700),
                    ),
                    if (classic)
                      Text(
                        WebLook.of(context).l('settings.classic'),
                        style: look.help,
                      ),
                  ],
                ),
              ),
              Icon(
                classic ? Icons.open_in_new : Icons.chevron_right,
                size: 20,
                color: look.muted,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Owns its text controller, so it outlives the dialog's closing animation.
class _RenameDialog extends StatefulWidget {
  const _RenameDialog({required this.device, required this.look});
  final PhoneDevice device;
  final WebLook look;

  @override
  State<_RenameDialog> createState() => _RenameDialogState();
}

class _RenameDialogState extends State<_RenameDialog> {
  late final _controller = TextEditingController(text: widget.device.label);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final look = widget.look;
    return AlertDialog(
      title: Text(look.l('pairing.rename_title')),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          TextField(
            controller: _controller,
            autofocus: true,
            maxLength: 40,
            decoration: InputDecoration(labelText: look.t('pairing.label')),
          ),
          Text(
            '${look.t('pairing.address')}: ${widget.device.address}',
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(look.l('cancel')),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(context, _controller.text.trim()),
          child: Text(look.t('action.save')),
        ),
      ],
    );
  }
}

/// The log lines, newest at the bottom: the box scrolls to them whenever the
/// text changes (the classic page shows the same lines in a `pre`).
class _LogBox extends StatefulWidget {
  const _LogBox({required this.label, required this.text});
  final String label, text;

  @override
  State<_LogBox> createState() => _LogBoxState();
}

class _LogBoxState extends State<_LogBox> {
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    _toEnd();
  }

  @override
  void didUpdateWidget(_LogBox old) {
    super.didUpdateWidget(old);
    if (old.text != widget.text) _toEnd();
  }

  void _toEnd() => WidgetsBinding.instance.addPostFrameCallback((_) {
    if (mounted && _scroll.hasClients) {
      _scroll.jumpTo(_scroll.position.maxScrollExtent);
    }
  });

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Semantics(
      label: widget.label,
      container: true,
      child: Container(
        key: const ValueKey('diag-log'),
        constraints: const BoxConstraints(maxHeight: 360),
        padding: const EdgeInsets.all(.75 * rem),
        decoration: BoxDecoration(
          color: look.raised,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: look.line),
        ),
        child: SingleChildScrollView(
          controller: _scroll,
          // Text inside a SelectionArea: selectable like the classic `pre`, and
          // its lines are in the semantics tree (SelectableText's are not).
          child: SelectionArea(
            child: Text(
              widget.text,
              style: look.body.copyWith(
                fontFamily: 'monospace',
                fontSize: .8 * rem,
                height: 1.4,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
