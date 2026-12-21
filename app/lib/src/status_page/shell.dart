/// The page frame of the classic web UI (views.page): header with the mark,
/// product and device name, main navigation and log out over the gradient
/// rule; an optional flash message; centred main column; footer. Reusable for
/// every page; responsive at the web UI's breakpoints (900 px, 380 px).
library;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../ui/brand.dart';
import 'controls.dart';
import 'look.dart';

const productName = 'Hi-Fi Bridge';
const sourceUrl = 'https://github.com/iskaron/hifi-bridge';

/// views.NAV: (route, label key).
const webNav = [
  ('/', 'nav.status'),
  ('/pairing', 'nav.pairing'),
  ('/settings', 'nav.settings'),
  ('/diagnostics', 'nav.diagnostics'),
  ('/system', 'nav.system'),
];

/// Named parts of the frame and page for layout checks (preview and tests).
typedef PartKeys = Map<String, GlobalKey>;

Widget keyed(PartKeys? keys, String name, Widget child) {
  final key = keys?[name];
  return key == null ? child : KeyedSubtree(key: key, child: child);
}

@immutable
class Flash {
  const Flash(this.text, {this.error = false});
  final String text;
  final bool error;
}

class BridgeWebShell extends StatelessWidget {
  const BridgeWebShell({
    super.key,
    required this.active,
    required this.deviceName,
    required this.version,
    required this.onNavigate,
    required this.onLogout,
    required this.child,
    this.flash,
    this.keys,
    this.scrollController,
  });

  /// Route of the current page (highlighted in the navigation).
  final String active;
  final String deviceName;
  final String version;
  final ValueChanged<String> onNavigate;

  /// Null: no log out (the app has no web session to end).
  final VoidCallback? onLogout;
  final Widget child;
  final Flash? flash;
  final PartKeys? keys;
  final ScrollController? scrollController;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return ColoredBox(
      color: look.bg,
      child: DefaultTextStyle(
        style: look.body,
        child: LayoutBuilder(
          builder: (context, viewport) {
            final vw = viewport.maxWidth;
            final wide = vw >= 900;
            final header = keyed(keys, 'header', _Header(this, vw));
            Widget page(double minHeight, {Widget? top}) =>
                SingleChildScrollView(
                  controller: scrollController,
                  child: ConstrainedBox(
                    constraints: BoxConstraints(minHeight: minHeight),
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Column(
                          children: [
                            ?top,
                            if (flash != null) _FlashBox(flash!),
                            keyed(keys, 'main', _Main(vw: vw, child: child)),
                          ],
                        ),
                        keyed(keys, 'footer', _Footer(this)),
                      ],
                    ),
                  ),
                );
            // >= 900 px the header stays on top (position: sticky); below it scrolls away with the page
            return wide
                ? Column(
                    children: [
                      header,
                      Expanded(
                        child: LayoutBuilder(
                          builder: (context, rest) => page(rest.maxHeight),
                        ),
                      ),
                    ],
                  )
                : page(viewport.maxHeight, top: header);
          },
        ),
      ),
    );
  }
}

class _Header extends StatelessWidget {
  const _Header(this.shell, this.vw);
  final BridgeWebShell shell;
  final double vw;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final wide = vw >= 900, compact = vw <= 380;
    final brand = keyed(shell.keys, 'brand', _Brand(shell, wide));
    final logoutTap = shell.onLogout;
    final Widget logout = logoutTap == null
        ? const SizedBox.shrink()
        : keyed(
            shell.keys,
            'logout',
            QuietButton(
              label: look.t('nav.logout'),
              onTap: logoutTap,
              minHeight: wide ? 0 : 36,
            ),
          );
    final links = [
      for (final (i, (route, key)) in webNav.indexed) ...[
        if (i > 0 && !compact) const SizedBox(width: .1 * rem),
        NavLink(
          label: look.t(key),
          current: route == shell.active,
          compact: compact,
          onTap: () => shell.onNavigate(route),
        ),
      ],
    ];
    final nav = Semantics(
      container: true,
      explicitChildNodes: true,
      label: look.t('nav.label'),
      child: wide
          ? Row(mainAxisSize: MainAxisSize.min, children: links)
          // one row on a phone, scrolled sideways; .nav { margin: 0 -.4rem }
          : Transform.translate(
              offset: const Offset(-.4 * rem, 0),
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(children: links),
              ),
            ),
    );
    final hPad = wide ? clampVw(vw, rem, .04, 2.5 * rem) : rem;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: look.surface,
        border: Border(bottom: BorderSide(color: look.line)),
      ),
      child: Stack(
        children: [
          Padding(
            padding: wide
                // + 1 px: the bottom border (CSS borders take space, BoxDecoration borders do not)
                ? EdgeInsets.fromLTRB(hPad, .9 * rem, hPad, .9 * rem + 1)
                : EdgeInsets.fromLTRB(hPad, .5 * rem, hPad, .25 * rem + 1),
            child: wide
                ? Row(
                    children: [
                      brand,
                      const Spacer(),
                      keyed(shell.keys, 'nav', nav),
                      if (logoutTap != null) const SizedBox(width: 1.25 * rem),
                      logout,
                    ],
                  )
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Align(
                              alignment: Alignment.centerLeft,
                              child: brand,
                            ),
                          ),
                          if (logoutTap != null)
                            const SizedBox(width: .75 * rem),
                          logout,
                        ],
                      ),
                      const SizedBox(height: .25 * rem),
                      keyed(shell.keys, 'nav', nav),
                    ],
                  ),
          ),
          // the gradient rule: background "left bottom / 100% 2px" above the bottom border
          Positioned(
            left: 0,
            right: 0,
            bottom: 1,
            height: 2,
            child: DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(colors: look.gradient),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Brand extends StatelessWidget {
  const _Brand(this.shell, this.wide);
  final BridgeWebShell shell;
  final bool wide;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final strong = look.body.copyWith(
      fontSize: (wide ? 1.15 : 1) * rem,
      height: 1.15,
      fontWeight: FontWeight.w700,
      letterSpacing: .01 * (wide ? 1.15 : 1) * rem,
    );
    final smallSize = (wide ? .78 : .7) * rem;
    final small = look.body.copyWith(
      fontSize: smallSize,
      color: look.muted,
      letterSpacing: .08 * smallSize,
    );
    return Pressable(
      link: true,
      onTap: () => shell.onNavigate('/'),
      builder: (context, hover, focus) => FocusOutline(
        show: focus,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            BrandMark(size: wide ? 34 : 28),
            const SizedBox(width: .65 * rem),
            Flexible(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  CssText(productName, style: strong),
                  CssText(
                    shell.deviceName.toUpperCase(),
                    semanticsLabel:
                        '${look.t('brand.device')}: ${shell.deviceName}',
                    style: small,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// `main`: at most 1100 px wide, centred, padding clamp(1rem, 3.5vw, 2.5rem).
class _Main extends StatelessWidget {
  const _Main({required this.vw, required this.child});
  final double vw;
  final Widget child;

  @override
  Widget build(BuildContext context) => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 1100),
      child: Padding(
        padding: EdgeInsets.all(
          vw <= 380 ? .75 * rem : clampVw(vw, rem, .035, 2.5 * rem),
        ),
        child: child,
      ),
    ),
  );
}

class _FlashBox extends StatelessWidget {
  const _FlashBox(this.flash);
  final Flash flash;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Semantics(
      liveRegion: true,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(rem, rem, rem, 0),
        child: Center(
          child: Container(
            constraints: const BoxConstraints(maxWidth: 1100),
            width: double.infinity,
            padding: const EdgeInsets.symmetric(
              vertical: .8 * rem,
              horizontal: rem,
            ),
            decoration: BoxDecoration(
              color: flash.error
                  ? Color.lerp(look.surface, look.danger, .14)
                  : look.accentSoft,
              border: Border.all(color: flash.error ? look.danger : look.line),
              borderRadius: BorderRadius.circular(12),
            ),
            child: CssText(flash.text),
          ),
        ),
      ),
    );
  }
}

class _Footer extends StatefulWidget {
  const _Footer(this.shell);
  final BridgeWebShell shell;

  @override
  State<_Footer> createState() => _FooterState();
}

class _FooterState extends State<_Footer> {
  late final _tap = TapGestureRecognizer()
    ..onTap = () => widget.shell.onNavigate(sourceUrl);

  @override
  void dispose() {
    _tap.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final style = look.body.copyWith(fontSize: .8 * rem, color: look.muted);
    return Padding(
      padding: const EdgeInsets.all(1.5 * rem),
      child: SizedBox(
        width: double.infinity,
        child: CssText.rich(
          TextSpan(
            style: style,
            children: [
              TextSpan(
                text:
                    '$productName ${widget.shell.version} · ${look.t('brand.tagline')} · ',
              ),
              TextSpan(
                text: look.t('foot.source'),
                recognizer: _tap,
                mouseCursor: SystemMouseCursors.click,
                style: TextStyle(
                  color: look.accent,
                  decoration: TextDecoration.underline,
                  decorationColor: look.accent,
                ),
              ),
            ],
          ),
          textAlign: TextAlign.center,
        ),
      ),
    );
  }
}
