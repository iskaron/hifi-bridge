/// The bridge's status page (classic web route `/`, views.dashboard) as native
/// Flutter widgets: status hero with the record and the facts, attention card,
/// three action cards (pairing, bridge playback, test sound) and the system
/// strip. Status and actions only through [StatusPort].
library;

import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../status.dart';
import 'controls.dart';
import 'live_strings.dart';
import 'look.dart';
import 'port.dart';
import 'shell.dart';

/// Header states whose record is drawn grey (app.css `.state-ready .ring`...).
const _greyStates = {
  'ready',
  'not_configured',
  'audio_disabled',
  'bluetooth_reset',
  'bluetooth_unavailable',
  'audio_unavailable',
  'stream_encoder_unavailable',
};

/// The complete status screen: frame plus page, with the flash message that
/// follows an action (the web page shows it after its redirect).
class StatusScreen extends StatefulWidget {
  const StatusScreen({
    super.key,
    required this.port,
    required this.onNavigate,
    this.onLogout,
    this.onSignIn,
    this.keys,
    this.managesLifecycle = true,
  });

  /// Polling follows this page's lifecycle; false when a parent
  /// ([BridgeApp]) does that across pages.
  final bool managesLifecycle;

  final StatusPort port;
  final VoidCallback? onSignIn;
  final ValueChanged<String> onNavigate;
  final VoidCallback? onLogout;
  final PartKeys? keys;

  @override
  State<StatusScreen> createState() => _StatusScreenState();
}

class _StatusScreenState extends State<StatusScreen>
    with WidgetsBindingObserver {
  Flash? _flash;
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    if (!widget.managesLifecycle) return;
    WidgetsBinding.instance.addObserver(this);
    widget.port.setActive(_foreground(WidgetsBinding.instance.lifecycleState));
  }

  /// Foreground: resumed, or no lifecycle information yet (tests, first frame).
  static bool _foreground(AppLifecycleState? s) =>
      s == null || s == AppLifecycleState.resumed;

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (widget.managesLifecycle) widget.port.setActive(_foreground(state));
  }

  @override
  void dispose() {
    if (widget.managesLifecycle) {
      WidgetsBinding.instance.removeObserver(this);
      widget.port.setActive(false);
    }
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _run(
    Future<ActionResult> Function() action,
    String okKey,
  ) async {
    final look = WebLook.of(context);
    final why = await action();
    if (!mounted) return;
    setState(
      () => _flash = why == null
          ? Flash(look.t(okKey))
          : Flash(reasonText(look, why), error: true),
    );
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.port,
    builder: (context, _) {
      final port = widget.port;
      final look = WebLook.of(context);
      final data = port.hasData ? port.data : null;
      return BridgeWebShell(
        active: '/',
        deviceName: data?.deviceName ?? productName,
        version: data?.status.version ?? '',
        onNavigate: widget.onNavigate,
        onLogout: widget.onLogout,
        flash: _flash,
        keys: widget.keys,
        scrollController: _scroll,
        child: data == null
            ? LiveProblem(port: port, onSignIn: widget.onSignIn)
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (port.load != StatusLoad.ready)
                    OfflineBanner(port: port, onSignIn: widget.onSignIn),
                  if (port.pairingRequest != null)
                    PairingConfirmCard(
                      request: port.pairingRequest!,
                      onAnswer: (allow) => _run(
                        () =>
                            port.decidePairing(port.pairingRequest!.id, allow),
                        allow
                            ? 'flash.pairing_confirmed'
                            : 'flash.pairing_denied',
                      ),
                    )
                  else if (data.status.pairing.open &&
                      data.status.pairing.refusal != null)
                    PairingRefusalCard(why: data.status.pairing.refusal!),
                  StatusPage(
                    data: data,
                    keys: widget.keys,
                    onNavigate: widget.onNavigate,
                    onAudio: (on) => _run(
                      () => port.setAudioAllowed(on),
                      on ? 'flash.audio_on' : 'flash.audio_off',
                    ),
                    onPairing: (open) => _run(
                      open ? port.openPairing : port.closePairing,
                      open ? 'flash.pairing_opened' : 'flash.pairing_closed',
                    ),
                    testSoundAvailable: port.testSoundAvailable,
                    onTestSound: () => _run(() async {
                      final why = await port.playTestSound();
                      return why == null
                          ? null
                          : look.t('diag.test.refused', {
                              'reason': refusalText(look, why),
                            });
                    }, 'diag.test.started'),
                  ),
                ],
              ),
      );
    },
  );
}

class StatusPage extends StatelessWidget {
  const StatusPage({
    super.key,
    required this.data,
    required this.onNavigate,
    required this.onAudio,
    required this.onPairing,
    required this.onTestSound,
    this.testSoundAvailable = true,
    this.keys,
  });

  final StatusPageData data;
  final ValueChanged<String> onNavigate;
  final ValueChanged<bool> onAudio;
  final ValueChanged<bool> onPairing;
  final VoidCallback onTestSound;

  /// False in the Android app (the test tone belongs to the web session only):
  /// the card then names the classic web interface instead of offering a button.
  final bool testSoundAvailable;
  final PartKeys? keys;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final st = data.status;
    final vw = MediaQuery.sizeOf(context).width;
    final allowed = st.audioAllowed ?? false;
    final p = st.pairing;
    final pairing = <Widget>[
      WebButton(
        label: p.open
            ? look.t('pairing.close')
            : look.t('pairing.open', {
                'duration': look.duration(data.pairingSeconds),
              }),
        pressed: p.open,
        fullWidth: true,
        onTap: () => onPairing(!p.open),
      ),
      if (p.open)
        Padding(
          padding: const EdgeInsets.only(top: .6 * rem),
          child: CssText(
            look.t('pairing.open_for', {
              'name': data.deviceName,
              'seconds': p.remainingS,
            }),
            style: look.body
                .copyWith(fontWeight: FontWeight.w700, color: look.accent)
                .merge(look.tabular),
          ),
        )
      else
        WebHelp(look.t('pairing.help', {'name': data.deviceName})),
    ];
    final cards = [
      WebCard(title: look.t('dash.pairing'), children: pairing),
      WebCard(
        title: look.t('dash.audio'),
        children: [
          WebButton(
            label: look.t(allowed ? 'audio.allowed' : 'audio.blocked'),
            pressed: allowed,
            fullWidth: true,
            onTap: () => onAudio(!allowed),
          ),
          WebHelp(look.t('audio.help')),
        ],
      ),
      WebCard(
        title: look.t('dash.test'),
        children: [
          if (testSoundAvailable) ...[
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                label: look.t('action.test_sound'),
                onTap: onTestSound,
              ),
            ),
            WebHelp(look.t('diag.test.help')),
          ] else
            WebHelp(look.t('diag.test.unavailable')),
        ],
      ),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        keyed(keys, 'hero', _Hero(data: data, vw: vw, keys: keys)),
        if (st.degraded.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: rem),
            child: WebCard(
              title: look.t('dash.attention'),
              border: look.warn,
              children: [
                for (final d in st.degraded)
                  Padding(
                    padding: const EdgeInsets.only(left: .4 * rem),
                    child: CssText('•  ${look.t('degraded.$d')}'),
                  ),
              ],
            ),
          ),
        _CardGrid(
          vw: vw,
          keys: keys,
          cards: cards,
          wide: _SystemStrip(
            system: data.system,
            onMore: () => onNavigate('/system'),
          ),
        ),
      ],
    );
  }
}

class WebHelp extends StatelessWidget {
  const WebHelp(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: .5 * rem),
    child: CssText(text, style: WebLook.of(context).help),
  );
}

/// `.card`: surface, 1 px line, radius 14, padding 1.25rem, shadow.
class WebCard extends StatelessWidget {
  const WebCard({super.key, this.title, required this.children, this.border});
  final String? title;
  final List<Widget> children;
  final Color? border;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    if (look.native) {
      // The app's cards: Material card, the theme's shape; the active one is outlined in the accent.
      return Card(
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: border == null
              ? BorderSide.none
              : BorderSide(color: border!, width: 2),
        ),
        child: Padding(
          padding: const EdgeInsets.all(rem),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (title != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: .6 * rem),
                  child: Semantics(
                    header: true,
                    child: Text(title!, style: look.h2),
                  ),
                ),
              ...children,
            ],
          ),
        ),
      );
    }
    final compact = MediaQuery.sizeOf(context).width <= 380;
    return Container(
      padding: EdgeInsets.all((compact ? .85 : 1.25) * rem),
      decoration: BoxDecoration(
        color: look.surface,
        border: Border.all(color: border ?? look.line),
        borderRadius: BorderRadius.circular(14),
        boxShadow: look.shadow,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (title != null)
            Padding(
              padding: const EdgeInsets.only(bottom: .75 * rem),
              child: Semantics(
                header: true,
                child: CssText(title!, style: look.h2),
              ),
            ),
          ...children,
        ],
      ),
    );
  }
}

/// `.grid.three`: three columns from 900 px, else auto-fit columns of at least
/// 300 px; gap 1rem; cards keep their own height (align-items: start); the
/// wide card spans the full row.
class _CardGrid extends StatelessWidget {
  const _CardGrid({
    required this.vw,
    required this.cards,
    required this.wide,
    this.keys,
  });
  final double vw;
  final List<Widget> cards;
  final Widget wide;
  final PartKeys? keys;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, c) {
      const gap = rem;
      final w = c.maxWidth;
      final cols = vw >= 900
          ? 3
          : math.max(
              1,
              math.min(
                cards.length,
                ((w + gap) / (math.min(w, 300) + gap)).floor(),
              ),
            );
      final rows = <Widget>[];
      for (var i = 0; i < cards.length; i += cols) {
        rows.add(
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (var j = 0; j < cols; j++) ...[
                if (j > 0) const SizedBox(width: gap),
                Expanded(
                  child: i + j < cards.length
                      ? keyed(keys, 'card${i + j}', cards[i + j])
                      : const SizedBox(),
                ),
              ],
            ],
          ),
        );
      }
      rows.add(keyed(keys, 'card${cards.length}', wide));
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final (i, r) in rows.indexed) ...[
            if (i > 0) const SizedBox(height: gap),
            r,
          ],
        ],
      );
    },
  );
}

// ------------------------------------------------------------------------------------------ hero
class _Hero extends StatelessWidget {
  const _Hero({required this.data, required this.vw, this.keys});
  final StatusPageData data;
  final double vw;
  final PartKeys? keys;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final st = data.status;
    final h = st.headline;
    final narrow = vw <= 520;
    final pad = clampVw(vw, 1.25 * rem, .04, 2.25 * rem);
    final gap = clampVw(vw, rem, .04, 2.5 * rem);
    final ring = keyed(
      keys,
      'ring',
      _Record(size: clampVw(vw, 84, .18, 132), state: h),
    );
    final center = narrow ? TextAlign.center : TextAlign.start;
    final h1 = look.body.copyWith(
      fontSize: clampVw(vw, 1.9 * rem, .06, 3 * rem),
      fontWeight: FontWeight.w700,
      letterSpacing: .005 * clampVw(vw, 1.9 * rem, .06, 3 * rem),
    );
    final detailWidth =
        46 * .556 * rem; // 46ch of Liberation Sans ("0" is 0.556 em wide)
    final now = look.t('dash.now');
    final text = Column(
      crossAxisAlignment: narrow
          ? CrossAxisAlignment.center
          : CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        CssText(
          now.toUpperCase(),
          semanticsLabel: now,
          textAlign: center,
          style: look.label(spacing: .14),
        ),
        Padding(
          padding: const EdgeInsets.only(top: .15 * rem, bottom: .3 * rem),
          child: keyed(
            keys,
            'h1',
            Semantics(
              header: true,
              child: CssText(
                look.t('headline.$h'),
                textAlign: center,
                style: h1,
              ),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.only(bottom: rem),
          child: ConstrainedBox(
            constraints: BoxConstraints(maxWidth: detailWidth),
            child: CssText(
              look.t('headline.$h.detail'),
              textAlign: center,
              style: look.body.copyWith(color: look.muted),
            ),
          ),
        ),
        keyed(keys, 'facts', _Facts(data: data, centred: narrow)),
      ],
    );
    return Semantics(
      liveRegion: true,
      container: true,
      child: Container(
        margin: const EdgeInsets.only(bottom: rem),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: look.line),
          boxShadow: look.shadow,
          color: look.surface,
        ),
        child: CustomPaint(
          painter: _HeroGlow(look.accentSoft),
          child: Padding(
            padding: EdgeInsets.all(pad),
            child: narrow
                ? Column(
                    children: [
                      ring,
                      SizedBox(height: gap),
                      SizedBox(width: double.infinity, child: text),
                    ],
                  )
                : Row(
                    children: [
                      ring,
                      SizedBox(width: gap),
                      Expanded(child: text),
                    ],
                  ),
          ),
        ),
      ),
    );
  }
}

/// `radial-gradient(120% 140% at 0% 0%, var(--accent-soft), transparent 55%)`
/// over the surface, inside the 1 px border and the 20 px corners.
class _HeroGlow extends CustomPainter {
  const _HeroGlow(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.clipRRect(
      RRect.fromRectAndRadius(Offset.zero & size, const Radius.circular(19)),
    );
    canvas.scale(size.width * 1.2, size.height * 1.4);
    final shader = RadialGradient(
      radius: .5,
      colors: [color, color.withAlpha(0)],
      stops: const [0, .55],
    ).createShader(const Rect.fromLTWH(-1, -1, 2, 2));
    canvas.drawRect(
      Rect.fromLTWH(0, 0, 1 / 1.2, 1 / 1.4),
      Paint()..shader = shader,
    );
    canvas.restore();
  }

  @override
  bool shouldRepaint(_HeroGlow old) => old.color != color;
}

/// `.ring`: the record - gradient disc, 6 px inner shade, a label of the
/// surface colour with a faint 10 px halo; grey while nothing plays.
class _Record extends StatelessWidget {
  const _Record({required this.size, required this.state});
  final double size;
  final String state;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    Widget disc = CustomPaint(
      size: Size.square(size),
      painter: _RecordPainter(look.gradient, look.surface),
    );
    if (_greyStates.contains(state)) {
      disc = ColorFiltered(
        colorFilter: ColorFilter.matrix(cssGrayscaleBrightness(.85, .95)),
        child: disc,
      );
    }
    return ExcludeSemantics(child: disc);
  }
}

class _RecordPainter extends CustomPainter {
  const _RecordPainter(this.gradient, this.surface);
  final List<Color> gradient;
  final Color surface;

  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero), r = size.width / 2;
    canvas.drawCircle(
      c,
      r,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: gradient,
        ).createShader(Offset.zero & size),
    );
    canvas.drawCircle(
      c,
      r - 3,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 6
        ..color = const Color(0x14000000),
    );
    final label = size.width * .38 / 2;
    canvas.drawCircle(
      c,
      label + 5,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 10
        ..color = const Color(0x14FFFFFF),
    );
    canvas.drawCircle(c, label, Paint()..color = surface);
  }

  @override
  bool shouldRepaint(_RecordPainter old) =>
      old.surface != surface || old.gradient != gradient;
}

/// `dl.facts`: phone, now playing, playback system, plays on.
class _Facts extends StatelessWidget {
  const _Facts({required this.data, required this.centred});
  final StatusPageData data;
  final bool centred;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final st = data.status;
    final dd = look.body.copyWith(fontWeight: FontWeight.w700);
    Widget fact(String key, InlineSpan value) {
      final label = look.t(key);
      return MergeSemantics(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: centred
              ? CrossAxisAlignment.center
              : CrossAxisAlignment.start,
          children: [
            CssText(
              label.toUpperCase(),
              semanticsLabel: label,
              style: look.label(),
            ),
            Padding(
              padding: const EdgeInsets.only(top: .1 * rem),
              child: CssText.rich(
                value,
                style: dd,
                textAlign: centred ? TextAlign.center : TextAlign.start,
              ),
            ),
          ],
        ),
      );
    }

    final target = st.target ?? look.t('state.not_configured');
    final backend = switch (st.backend) {
      Backend.lyrion => look.t('backend.lyrion'),
      Backend.dlna => look.t('backend.dlna'),
      Backend.unknown => '–',
    };
    return Wrap(
      spacing: 1.75 * rem,
      runSpacing: .75 * rem,
      alignment: centred ? WrapAlignment.center : WrapAlignment.start,
      children: [
        fact(
          'dash.device',
          TextSpan(text: st.connectedDevice ?? look.t('state.no_device')),
        ),
        fact('dash.playing', TextSpan(text: st.nowPlaying ?? '–')),
        fact('dash.backend', TextSpan(text: backend)),
        fact(
          'dash.plays_on',
          TextSpan(
            text: target,
            children: [
              if (st.backend == Backend.lyrion &&
                  st.target != null &&
                  data.savedNameUnconfirmed)
                TextSpan(
                  text: ' (${look.t('target.saved_name')})',
                  style: TextStyle(
                    color: look.muted,
                    fontWeight: FontWeight.w400,
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}

// ------------------------------------------------------------------------------------------ system strip
/// `.card.wide.system-strip`: heading, metrics and the details link in one
/// wrapping row (flex-wrap, gap 1rem 2rem, metrics flex: 1 1 320px).
class _SystemStrip extends StatelessWidget {
  const _SystemStrip({required this.system, required this.onMore});
  final SystemInfo system;
  final VoidCallback onMore;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final compact = MediaQuery.sizeOf(context).width <= 380;
    final metrics = [
      (look.t('sys.cpu'), WebLook.fmt(system.cpuPercent, '%')),
      (look.t('sys.temp'), WebLook.fmt(system.temperatureC, ' °C')),
      (look.t('sys.memory'), WebLook.fmt(system.memoryPercent, '%')),
    ];
    final title = look.t('dash.system'), more = look.t('dash.more');
    double width(String s, TextStyle style) => (TextPainter(
      text: TextSpan(text: s, style: style),
      textDirection: TextDirection.ltr,
      textScaler: MediaQuery.textScalerOf(context),
    )..layout()).width;
    return Container(
      padding: EdgeInsets.all((compact ? .85 : 1.25) * rem),
      decoration: BoxDecoration(
        color: look.surface,
        border: Border.all(color: look.line),
        borderRadius: BorderRadius.circular(14),
        boxShadow: look.shadow,
      ),
      child: LayoutBuilder(
        builder: (context, c) {
          const colGap = 2 * rem, rowGap = rem;
          final w = c.maxWidth;
          final titleW = width(title, look.h2), moreW = width(more, look.body);
          // greedy line breaking with the hypothetical sizes, then the metrics grow into the free space of their line
          final sizes = [titleW, math.min(320.0, w), moreW];
          final lines = <List<int>>[];
          var used = 0.0;
          for (var i = 0; i < 3; i++) {
            if (lines.isNotEmpty && used + colGap + sizes[i] <= w) {
              lines.last.add(i);
              used += colGap + sizes[i];
            } else {
              lines.add([i]);
              used = sizes[i];
            }
          }
          Widget item(int i, double metricsW) => switch (i) {
            0 => Semantics(header: true, child: CssText(title, style: look.h2)),
            1 => SizedBox(width: metricsW, child: _Metrics(metrics)),
            _ => TextLink(label: more, onTap: onMore),
          };
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final (n, line) in lines.indexed) ...[
                if (n > 0) const SizedBox(height: rowGap),
                Row(
                  children: [
                    for (final (k, i) in line.indexed) ...[
                      if (k > 0) const SizedBox(width: colGap),
                      item(
                        i,
                        i == 1
                            ? w -
                                  (line.length - 1) * colGap -
                                  line
                                      .where((x) => x != 1)
                                      .fold(0.0, (a, x) => a + sizes[x])
                            : 0,
                      ),
                    ],
                  ],
                ),
              ],
            ],
          );
        },
      ),
    );
  }
}

/// `.metrics.strip`: grid, auto-fit columns of at least 120 px, gap .75rem.
class _Metrics extends StatelessWidget {
  const _Metrics(this.items);
  final List<(String, String)> items;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return LayoutBuilder(
      builder: (context, c) {
        const gap = .75 * rem;
        final cols = math.max(
          1,
          math.min(items.length, ((c.maxWidth + gap) / (120 + gap)).floor()),
        );
        Widget cell((String, String) m) => MergeSemantics(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              CssText(
                m.$1.toUpperCase(),
                semanticsLabel: m.$1,
                style: look.label(),
              ),
              Padding(
                padding: const EdgeInsets.only(top: .15 * rem),
                child: CssText(
                  m.$2,
                  style: look.body
                      .copyWith(
                        fontSize: 1.25 * rem,
                        height: 1.2,
                        fontWeight: FontWeight.w700,
                      )
                      .merge(look.tabular),
                ),
              ),
            ],
          ),
        );
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (var i = 0; i < items.length; i += cols) ...[
              if (i > 0) const SizedBox(height: gap),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (var j = 0; j < cols; j++) ...[
                    if (j > 0) const SizedBox(width: gap),
                    Expanded(
                      child: i + j < items.length
                          ? cell(items[i + j])
                          : const SizedBox(),
                    ),
                  ],
                ],
              ),
            ],
          ],
        );
      },
    );
  }
}
