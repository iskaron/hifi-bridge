The Flutter web engine (CanvasKit) loads a default font named "Roboto" from `fontFallbackBaseUrl` + `roboto/v32/KFOmCnqEu92Fr1Me4GZLCzYlKw.woff2`
unless the app bundles a family called Roboto (it does not: that would replace the system font of the Android app).
The bridge serves the web build without internet access, so `web/flutter_bootstrap.js` points `fontFallbackBaseUrl` at this
directory and the file at that path is Liberation Sans Regular (TrueType data; the engine reads the bytes, the name is the
engine's). License: SIL Open Font License 1.1, see LICENSE.txt. Glyphs Liberation Sans does not cover are not fetched from anywhere.
