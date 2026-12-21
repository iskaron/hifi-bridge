/// Small form pieces shared by the pages that ask for input (security,
/// network, update, backup): a labelled text field in the web UI's look and
/// the yes/no question of a destructive action.
library;

import 'package:flutter/material.dart';

import 'controls.dart';
import 'live_strings.dart';
import 'look.dart';
import 'status_page.dart';

/// The classic page's `data-confirm`: a question with "Yes" / "Cancel".
Future<bool> askConfirm(BuildContext context, String text) async {
  // dialogs sit above the page's WebLookScope: take the look first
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

/// A label above a text field, named for screen readers; [secret] hides the
/// text and keeps it out of suggestions.
class WebField extends StatelessWidget {
  const WebField({
    super.key,
    required this.label,
    required this.controller,
    this.help,
    this.hint,
    this.secret = false,
    this.lines = 1,
    this.maxLength,
    this.number = false,
    this.onChanged,
  });
  final String label;
  final TextEditingController controller;
  final String? help, hint;
  final bool secret, number;
  final int lines;
  final int? maxLength;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: .9 * rem),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          CssText(label, style: look.body),
          const SizedBox(height: .3 * rem),
          Semantics(
            label: label,
            child: TextField(
              controller: controller,
              obscureText: secret,
              enableSuggestions: !secret,
              autocorrect: !secret,
              maxLength: maxLength,
              minLines: lines,
              maxLines: lines == 1 ? 1 : lines + 4,
              keyboardType: lines > 1
                  ? TextInputType.multiline
                  : number
                  ? TextInputType.number
                  : TextInputType.text,
              style: look.body,
              onChanged: onChanged,
              decoration: InputDecoration(
                isDense: true,
                counterText: '',
                helperText: hint,
                filled: true,
                fillColor: look.raised,
                enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: BorderSide(color: look.line),
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(8),
                  borderSide: BorderSide(color: look.accent, width: 2),
                ),
              ),
            ),
          ),
          if (help != null) WebHelp(help!),
        ],
      ),
    );
  }
}

/// The back link and the headline every settings sub-page starts with.
class PageHead extends StatelessWidget {
  const PageHead({super.key, required this.title, required this.onBack});
  final String title;
  final VoidCallback onBack;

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
              onTap: onBack,
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.only(bottom: rem),
          child: Semantics(
            header: true,
            child: CssText(
              title,
              style: look.body.copyWith(
                fontSize: 1.7 * rem,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// A line of a card: a name and its value.
class FactRow extends StatelessWidget {
  const FactRow(this.name, this.value, {super.key});
  final String name, value;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: .45 * rem),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.start,
        children: [
          ConstrainedBox(
            constraints: const BoxConstraints(minWidth: 150),
            child: CssText(
              '$name  ',
              style: look.help.copyWith(fontWeight: FontWeight.w700),
            ),
          ),
          CssText(value, style: look.body),
        ],
      ),
    );
  }
}

/// `m:ss` of the trial countdown.
String clock(int seconds) =>
    '${seconds ~/ 60}:${(seconds % 60).toString().padLeft(2, '0')}';
