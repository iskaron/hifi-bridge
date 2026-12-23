/// The Settings tab: the management right of this phone, then every configuration section of the bridge. A section opens as a page of
/// its own (back returns here); the sections, their models and their validation are the shared ones.
library;

import 'package:flutter/material.dart';

import '../controller.dart';
import '../l10n.dart';
import '../status_page/bridge_pages.dart';
import '../status_page/manage_gate.dart';
import 'bridge_session.dart';
import 'common.dart';
import 'native_pages.dart';

class SettingsTab extends StatelessWidget {
  const SettingsTab({
    super.key,
    required this.controller,
    required this.session,
    required this.top,
    required this.open,
  });
  final BridgeController controller;
  final BridgeSession? session;
  final List<Widget> top;

  /// Pushes a page over the tabs.
  final Future<void> Function(Widget page) open;

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final session = this.session;
    if (session == null) {
      return CardColumns(
        top: top,
        onRefresh: controller.refresh,
        cards: [
          Section(
            title: s('nav.settings'),
            icon: Icons.tune,
            child: Text(s('settings.unavailable')),
          ),
        ],
      );
    }
    return ListenableBuilder(
      listenable: session.manage,
      builder: (context, _) {
        final manage = session.manage;
        void flash(f) => showFlash(context, f);
        return CardColumns(
          top: top,
          onRefresh: controller.refresh,
          cards: [
            NativeScope(
              child: manage.unlocked
                  ? ManageActiveCard(manage: manage, onFlash: flash)
                  : ManageGate(manage: manage, onFlash: flash),
            ),
            NativeScope(
              child: BridgeRoutePage(
                route: '/settings',
                port: session.port,
                channel: session.channel,
                manage: manage,
                onGo: (route) =>
                    open(NativeRoutePage(session: session, route: route)),
                onFlash: flash,
                onOpenClassic: (_) {},
                manageCard: false,
              ),
            ),
          ],
        );
      },
    );
  }
}
