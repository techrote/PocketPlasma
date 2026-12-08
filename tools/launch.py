"""Serve only the staged site over loopback; optionally launch ASCIIomium."""
import argparse
import functools
import http.server
import io
import json
import subprocess
import threading
import webbrowser
from pathlib import Path
from urllib.parse import unquote, urlsplit


class SiteHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        '.mjs': 'text/javascript',
        '.js': 'text/javascript',
        '.wasm': 'application/wasm',
    }

    def parse_request(self):
        if not super().parse_request():
            return False
        port = self.server.server_port
        if self.headers.get('Host', '').lower() not in {
            f'127.0.0.1:{port}', f'localhost:{port}',
            *({'127.0.0.1', 'localhost'} if port == 80 else set()),
        }:
            self.send_error(403, 'Use the loopback address printed by the launcher')
            return False
        return True

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()

    def list_directory(self, path):
        self.send_error(403, 'Directory listing disabled')
        return None

    def send_head(self):
        if urlsplit(self.path).path == '/__pocketplasma__/health':
            content = json.dumps(self.server.pocket_health).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            return io.BytesIO(content)
        # SimpleHTTPRequestHandler follows symlinks. A staged-site symlink must
        # not turn this limited web server into a server for unrelated files.
        candidate = Path(self.translate_path(self.path)).resolve()
        site = Path(self.directory).resolve()
        parts = Path(unquote(urlsplit(self.path).path)).parts
        if not candidate.is_relative_to(site) or any(p.startswith('.') for p in parts):
            self.send_error(403, 'Outside the staged site')
            return None
        return super().send_head()


def create_server(site, port=8000):
    site = Path(site).resolve()
    if not (site / 'web' / 'index.html').is_file():
        raise ValueError('site is not staged; run tools/prepare.py first')
    health = {'application': 'PocketPlasma', 'source': None, 'local_assets': False}
    try:
        metadata = json.loads((site / 'POCKETPLASMA_PROVENANCE.json').read_text(encoding='utf-8'))
        health.update(source=metadata.get('integration_sha'), local_assets=metadata.get('local_assets') is True)
    except (OSError, ValueError, AttributeError):
        pass
    handler = functools.partial(SiteHandler, directory=str(site))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.pocket_health = health
    return server


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--site', type=Path, default=Path(__file__).resolve().parents[1] / 'build' / 'site')
    cli.add_argument('--port', type=int, default=8000, help='Loopback HTTP port (default: 8000)')
    cli.add_argument('--asciiomium', type=Path)
    cli.add_argument('--no-open', action='store_true')
    args = cli.parse_args()
    if not 1 <= args.port <= 65535:
        cli.error('--port must be between 1 and 65535')
    exe = args.asciiomium.resolve() if args.asciiomium else None
    if exe and not exe.is_file():
        cli.error('ASCIIomium executable not found')
    try:
        server = create_server(args.site, args.port)
    except ValueError as exc:
        cli.error(str(exc))
    except OSError as exc:
        cli.exit(1, f'Cannot serve on 127.0.0.1:{args.port}: {exc}. Close the other server or select --port.\n')
    with server:
        url = f'http://127.0.0.1:{server.server_port}/web/'
        print('PocketPlasma:', url, flush=True)
        print('Keep this window open. Press Ctrl+C to stop.', flush=True)
        child = None
        if exe:
            try:
                child = subprocess.Popen([
                    str(exe), '--url', url, '--width', '1280', '--height', '800',
                    '--fps', '15', '--cef-fps', '30', '--colors', '1024',
                ])
            except OSError as exc:
                cli.exit(1, f'Could not launch ASCIIomium: {exc}\n')
        elif not args.no_open:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if child and child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == '__main__':
    main()
