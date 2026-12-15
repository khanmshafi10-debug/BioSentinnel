// Local dev server for build/web; console output is intended.
// ignore_for_file: avoid_print

import 'dart:io';

void main() async {
  final buildDir = Directory('build/web');
  if (!await buildDir.exists()) {
    print('build/web directory does not exist');
    return;
  }

  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 8080);
  print('==================================================');
  print('Flutter Web app running at http://localhost:8080');
  print('==================================================');

  await for (HttpRequest request in server) {
    try {
      var path = request.uri.path;
      if (path == '/' || path.isEmpty) {
        path = '/index.html';
      }
      final file = File('build/web$path');
      if (await file.exists()) {
        final mimeType = getMimeType(file.path);
        request.response.headers.set('Content-Type', mimeType);
        await request.response.addStream(file.openRead());
      } else {
        // Fallback to index.html for SPA routing
        final indexFile = File('build/web/index.html');
        if (await indexFile.exists()) {
          request.response.headers.set('Content-Type', 'text/html; charset=utf-8');
          await request.response.addStream(indexFile.openRead());
        } else {
          request.response.statusCode = HttpStatus.notFound;
        }
      }
    } catch (e) {
      print('Error serving request: $e');
      request.response.statusCode = HttpStatus.internalServerError;
    } finally {
      await request.response.close();
    }
  }
}

String getMimeType(String filePath) {
  if (filePath.endsWith('.html')) return 'text/html; charset=utf-8';
  if (filePath.endsWith('.js')) return 'application/javascript';
  if (filePath.endsWith('.css')) return 'text/css';
  if (filePath.endsWith('.json')) return 'application/json';
  if (filePath.endsWith('.png')) return 'image/png';
  if (filePath.endsWith('.jpg') || filePath.endsWith('.jpeg')) return 'image/jpeg';
  if (filePath.endsWith('.svg')) return 'image/svg+xml';
  if (filePath.endsWith('.wasm')) return 'application/wasm';
  if (filePath.endsWith('.otf')) return 'font/otf';
  if (filePath.endsWith('.ttf')) return 'font/ttf';
  if (filePath.endsWith('.woff')) return 'font/woff';
  return 'application/octet-stream';
}
