/// The web build's start screen: mark and product name, centred. It is the
/// same picture as the static one in web/index.html (web/splash.css), which
/// covers the page until Flutter's first frame: keep the measures in step.
library;

import 'package:flutter/material.dart';

import 'brand.dart';

const splashMarkSize = 72.0;
const splashGap = 16.0;
const splashFontSize = 24.0;
const splashLineHeight = 1.25;

class BrandLockup extends StatelessWidget {
  const BrandLockup({super.key});

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    children: [
      const BrandMark(size: splashMarkSize),
      const SizedBox(height: splashGap),
      Text(
        'Hi-Fi Bridge',
        textAlign: TextAlign.center,
        textScaler: TextScaler.noScaling,
        textHeightBehavior: const TextHeightBehavior(
          leadingDistribution: TextLeadingDistribution.even,
        ),
        style: TextStyle(
          fontFamily: 'BridgeSans',
          fontSize: splashFontSize,
          height: splashLineHeight,
          fontWeight: FontWeight.w700,
          letterSpacing: 0,
          color: Theme.of(context).colorScheme.onSurface,
        ),
      ),
    ],
  );
}

class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) =>
      const Scaffold(body: Center(child: BrandLockup()));
}
