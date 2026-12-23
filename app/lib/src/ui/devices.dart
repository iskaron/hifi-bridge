import 'package:flutter/material.dart';

import '../controller.dart';
import '../l10n.dart';
import '../status.dart';
import 'common.dart';
import 'pairing_card.dart';

class Devices extends StatelessWidget {
  const Devices({super.key, required this.controller, required this.top});
  final BridgeController controller;
  final List<Widget> top;

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final request = controller.request;
    final list = controller.devices;
    final enabled = controller.controlsEnabled;
    return CardColumns(
      top: [
        ...top,
        if (request != null)
          PairingRequestCard(controller: controller, request: request),
      ],
      onRefresh: controller.refresh,
      cards: [
        PairingCard(controller: controller),
        Section(
          title: s('devices.title'),
          icon: Icons.smartphone,
          child: list == null
              ? const Center(child: CircularProgressIndicator())
              : !list.available
              ? Text(s('devices.unavailable'))
              : list.devices.isEmpty
              ? Text(s('devices.none'))
              : Column(
                  children: [
                    for (final d in list.devices) _device(context, d, enabled),
                  ],
                ),
        ),
      ],
    );
  }

  Widget _device(BuildContext context, PhoneDevice d, bool enabled) {
    final s = S.of(context);
    final can = enabled && !controller.busy.contains('device:${d.address}');
    final state = d.pending
        ? 'device.pending'
        : !d.enabled
        ? 'device.off'
        : d.connected
        ? 'device.connected'
        : 'device.idle';
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(
        d.connected
            ? Icons.bluetooth_connected
            : d.enabled
            ? Icons.smartphone
            : Icons.phonelink_off,
      ),
      title: Text(d.shownName),
      subtitle: Text(s(state)),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (d.switchable)
            Semantics(
              label: s('device.allow', {'name': d.shownName}),
              child: Switch(
                value: d.enabled,
                onChanged: can
                    ? (on) async {
                        if (!on &&
                            !await confirm(
                              context,
                              s('device.offAsk', {'name': d.shownName}),
                              s('device.switchOff'),
                            )) {
                          return;
                        }
                        await controller.setDeviceEnabled(d.address, on);
                      }
                    : null,
              ),
            ),
          PopupMenuButton<String>(
            enabled: can,
            tooltip: s('device.options', {'name': d.shownName}),
            onSelected: (v) =>
                v == 'rename' ? _rename(context, d) : _forget(context, d),
            itemBuilder: (_) => [
              PopupMenuItem(value: 'rename', child: Text(s('device.rename'))),
              PopupMenuItem(value: 'forget', child: Text(s('device.forget'))),
            ],
          ),
        ],
      ),
    );
  }

  Future<void> _rename(BuildContext context, PhoneDevice d) async {
    final s = S.of(context);
    var text = d.label;
    final entered = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(s('device.rename')),
        content: TextFormField(
          initialValue: text,
          maxLength: 40,
          autofocus: true,
          decoration: InputDecoration(labelText: s('device.label')),
          onChanged: (v) => text = v,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: Text(s('cancel')),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, text),
            child: Text(s('save')),
          ),
        ],
      ),
    );
    if (entered != null) {
      await controller.setDeviceLabel(d.address, entered.trim());
    }
  }

  Future<void> _forget(BuildContext context, PhoneDevice d) async {
    final s = S.of(context);
    if (await confirm(
      context,
      s('device.forgetAsk', {'name': d.shownName}),
      s('device.forget'),
    )) {
      await controller.removeDevice(d.address);
    }
  }
}
