/// Buttons and links of the classic web UI (app.css `button`, `.toggle`,
/// `.nav a`, `button.link`, `a`), with hover, keyboard focus and semantics.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'look.dart';

/// Hover/focus/activate handling shared by every control. [builder] gets
/// whether the pointer is over it and whether it has keyboard focus.
class Pressable extends StatefulWidget {
  const Pressable({
    super.key,
    required this.onTap,
    required this.builder,
    this.link = false,
    this.toggled,
    this.selected,
  });

  final VoidCallback? onTap;
  final Widget Function(BuildContext context, bool hover, bool focus) builder;

  /// A link (navigates) rather than a button (acts).
  final bool link;

  /// `aria-pressed` of a toggle button.
  final bool? toggled;

  /// `aria-current=page` of a navigation link.
  final bool? selected;

  @override
  State<Pressable> createState() => _PressableState();
}

class _PressableState extends State<Pressable> {
  bool _hover = false, _focus = false;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Semantics(
      button: !widget.link,
      link: widget.link,
      toggled: widget.toggled,
      selected: widget.selected,
      enabled: widget.onTap != null,
      child: FocusableActionDetector(
        enabled: widget.onTap != null,
        mouseCursor: widget.onTap == null
            ? MouseCursor.defer
            : SystemMouseCursors.click,
        shortcuts: const {
          SingleActivator(LogicalKeyboardKey.enter): ActivateIntent(),
          SingleActivator(LogicalKeyboardKey.space): ActivateIntent(),
        },
        actions: {
          ActivateIntent: CallbackAction<ActivateIntent>(
            onInvoke: (_) {
              widget.onTap?.call();
              return null;
            },
          ),
        },
        onShowHoverHighlight: (v) => setState(() => _hover = v),
        onShowFocusHighlight: (v) => setState(() => _focus = v),
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: widget.onTap,
          child: widget.builder(context, _hover, _focus),
        ),
      ),
    ),
  );
}

/// `:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px;
/// border-radius: 6px }` - drawn outside the control, never moving it.
class FocusOutline extends StatelessWidget {
  const FocusOutline({super.key, required this.show, required this.child});
  final bool show;
  final Widget child;

  @override
  Widget build(BuildContext context) => show
      ? CustomPaint(
          foregroundPainter: _OutlinePainter(WebLook.of(context).focus),
          child: child,
        )
      : child;
}

class _OutlinePainter extends CustomPainter {
  const _OutlinePainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) => canvas.drawRRect(
    RRect.fromRectAndRadius(
      (Offset.zero & size).inflate(3.5),
      const Radius.circular(9.5),
    ),
    Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3
      ..color = color,
  );

  @override
  bool shouldRepaint(_OutlinePainter old) => old.color != color;
}

/// `button` (and `button.toggle` with its switch-like `::before`).
enum WebButtonKind { normal, primary, danger }

class WebButton extends StatelessWidget {
  const WebButton({
    super.key,
    required this.label,
    required this.onTap,
    this.pressed,
    this.fullWidth = false,
    this.kind = WebButtonKind.normal,
    this.small = false,
    this.semanticsLabel,
  });
  final WebButtonKind kind;

  /// `button.small`: 36 px high, smaller type.
  final bool small;
  final String? semanticsLabel;
  final String label;
  final VoidCallback? onTap;

  /// Non-null: a toggle (`.toggle[aria-pressed]`), drawn with its switch.
  final bool? pressed;
  final bool fullWidth;

  /// The app's design: Material buttons (filled = primary, outlined = the rest, an icon switch for a toggle).
  Widget _native(WebLook look) {
    final density = small ? VisualDensity.compact : null;
    final text = Text(
      label,
      semanticsLabel: semanticsLabel,
      textAlign: TextAlign.center,
    );
    Widget button;
    final on = pressed;
    if (on != null) {
      button = OutlinedButton.icon(
        onPressed: onTap,
        style: OutlinedButton.styleFrom(visualDensity: density),
        icon: Icon(
          on ? Icons.toggle_on : Icons.toggle_off,
          size: 30,
          color: onTap == null ? null : (on ? look.accent : look.muted),
        ),
        label: text,
      );
    } else {
      button = switch (kind) {
        WebButtonKind.primary => FilledButton(
          onPressed: onTap,
          style: FilledButton.styleFrom(visualDensity: density),
          child: text,
        ),
        WebButtonKind.danger => OutlinedButton(
          onPressed: onTap,
          style: OutlinedButton.styleFrom(
            visualDensity: density,
            foregroundColor: look.danger,
          ),
          child: text,
        ),
        WebButtonKind.normal => OutlinedButton(
          onPressed: onTap,
          style: OutlinedButton.styleFrom(visualDensity: density),
          child: text,
        ),
      };
    }
    button = Semantics(toggled: on, child: button);
    return fullWidth ? SizedBox(width: double.infinity, child: button) : button;
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    if (look.native) return _native(look);
    return Pressable(
      onTap: onTap,
      toggled: pressed,
      builder: (context, hover, focus) {
        final text = Text(
          label,
          semanticsLabel: semanticsLabel,
          style: look.button.copyWith(
            fontSize: small ? .9 * rem : null,
            color: switch (kind) {
              WebButtonKind.primary => look.accentInk,
              WebButtonKind.danger => look.danger,
              _ => null,
            },
          ),
          textAlign: TextAlign.center,
        );
        return FocusOutline(
          show: focus,
          child: Container(
            constraints: BoxConstraints(minHeight: small ? 36 : 44),
            padding: EdgeInsets.symmetric(
              vertical: (small ? .5 : .8) * rem,
              horizontal: (small ? .8 : 1.15) * rem,
            ),
            decoration: BoxDecoration(
              color: kind == WebButtonKind.primary ? look.accent : look.raised,
              border: Border.all(
                color: switch (kind) {
                  WebButtonKind.primary => look.accent,
                  _ when hover => look.accent,
                  WebButtonKind.danger => Color.lerp(
                    look.danger,
                    look.line,
                    .55,
                  )!,
                  _ => look.line,
                },
              ),
              borderRadius: BorderRadius.circular(focus ? 6 : 999),
            ),
            child: pressed == null
                ? text
                : Row(
                    mainAxisSize: fullWidth
                        ? MainAxisSize.max
                        : MainAxisSize.min,
                    children: [
                      CustomPaint(
                        size: const Size(2.6 * rem, 1.5 * rem),
                        painter: _KnobPainter(pressed!, look),
                      ),
                      const SizedBox(width: .7 * rem),
                      Flexible(child: text),
                    ],
                  ),
          ),
        );
      },
    );
  }
}

/// `.toggle::before`: a 2.6 x 1.5 rem pill, white knob (r .5rem) at 75 % (on)
/// or 25 % (off) over the accent / line colour.
class _KnobPainter extends CustomPainter {
  const _KnobPainter(this.on, this.look);
  final bool on;
  final WebLook look;

  @override
  void paint(Canvas canvas, Size size) {
    final r = RRect.fromRectAndRadius(
      Offset.zero & size,
      Radius.circular(size.height / 2),
    );
    canvas.drawRRect(r, Paint()..color = on ? look.accent : look.line);
    canvas.drawCircle(
      Offset(size.width * (on ? .75 : .25), size.height / 2),
      .525 * rem,
      Paint()..color = Colors.white,
    );
  }

  @override
  bool shouldRepaint(_KnobPainter old) => old.on != on || old.look != look;
}

/// `.nav a`: a pill link, highlighted when current or hovered.
class NavLink extends StatelessWidget {
  const NavLink({
    super.key,
    required this.label,
    required this.current,
    required this.onTap,
    this.compact = false,
  });
  final String label;
  final bool current;
  final VoidCallback onTap;

  /// `@media (max-width: 380px)`.
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Pressable(
      link: true,
      selected: current,
      onTap: onTap,
      builder: (context, hover, focus) => FocusOutline(
        show: focus,
        child: Container(
          constraints: const BoxConstraints(minHeight: 36),
          alignment: Alignment.center,
          padding: EdgeInsets.symmetric(
            vertical: .4 * rem,
            horizontal: (compact ? .35 : .6) * rem,
          ),
          decoration: BoxDecoration(
            color: current || hover ? look.accentSoft : null,
            borderRadius: BorderRadius.circular(focus ? 6 : 999),
          ),
          child: Text(
            label,
            softWrap: false,
            style: look.body.copyWith(
              fontSize: (compact ? .84 : .92) * rem,
              color: current || hover ? look.ink : look.muted,
            ),
          ),
        ),
      ),
    );
  }
}

/// `button.link` (log out): text only, muted.
class QuietButton extends StatelessWidget {
  const QuietButton({
    super.key,
    required this.label,
    required this.onTap,
    this.minHeight = 0,
  });
  final String label;
  final VoidCallback onTap;
  final double minHeight;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Pressable(
      onTap: onTap,
      builder: (context, hover, focus) => FocusOutline(
        show: focus,
        child: Container(
          constraints: BoxConstraints(minHeight: minHeight),
          alignment: Alignment.center,
          padding: const EdgeInsets.all(.4 * rem),
          child: Text(
            label,
            softWrap: false,
            style: look.body.copyWith(height: 1, color: look.muted),
          ),
        ),
      ),
    );
  }
}

/// `a`: accent coloured, underlined.
class TextLink extends StatelessWidget {
  const TextLink({
    super.key,
    required this.label,
    required this.onTap,
    this.style,
  });
  final String label;
  final VoidCallback onTap;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final base = style ?? look.body;
    return Pressable(
      link: true,
      onTap: onTap,
      builder: (context, hover, focus) => FocusOutline(
        show: focus,
        child: CssText(
          label,
          style: base.copyWith(
            color: look.accent,
            decoration: TextDecoration.underline,
            decorationColor: look.accent,
          ),
        ),
      ),
    );
  }
}
