import mimetypes
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / 'docs' / 'video'
ROOT = ROOT.resolve()
CHUNK = 256 * 1024

# Explicit allowlist: the review server is a temporary, unauthenticated demo
# helper and must never expose arbitrary files.  Map URL names to constant
# files; path traversal, symlinks and unlisted assets are rejected.
FILES = {
    'index.html': ROOT / 'index.html',
    'privatevault-cfo-60s.mp4': ROOT / 'privatevault-cfo-60s.mp4',
    'privatevault-cfo-60s-nosubs.mp4': ROOT / 'privatevault-cfo-60s-nosubs.mp4',
    'privatevault-cfo-60s-poster.png': ROOT / 'privatevault-cfo-60s-poster.png',
    'privatevault-cfo-60s.srt': ROOT / 'privatevault-cfo-60s.srt',
    'privatevault-cfo-60s.vtt': ROOT / 'privatevault-cfo-60s.vtt',
    'opener-1920x1080.png': ROOT / 'opener-1920x1080.png',
    'end-card-1920x1080.png': ROOT / 'end-card-1920x1080.png',
    'benchmark-report-1920x1080.png': ROOT / 'benchmark-report-1920x1080.png',
    'security-controls-1920x1080.png': ROOT / 'security-controls-1920x1080.png',
}


def resolve_request_path(raw_path: str) -> Path | None:
    """Return only an allowlisted public review file, never an arbitrary path."""
    parsed = urllib.parse.urlparse(raw_path).path
    if parsed in ('', '/'):
        parsed = '/index.html'
    name = parsed.lstrip('/')
    if not name or '/' in name or '\\' in name or name not in FILES:
        return None
    candidate = FILES[name]
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    if resolved.parent != ROOT or not resolved.is_file():
        return None
    return resolved

class Handler(BaseHTTPRequestHandler):
    server_version = 'PvcfoVideoReview/1.0'
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        print(fmt % args, flush=True)

    def _resolve(self):
        return resolve_request_path(self.path)

    def _send(self, head_only=False):
        file_path = self._resolve()
        if file_path is None or not file_path.is_file():
            body = b'Not found\n'
            self.send_response(404)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return
        size = file_path.stat().st_size
        content_type = mimetypes.guess_type(file_path.name)[0] or 'application/octet-stream'
        if file_path.suffix == '.vtt':
            content_type = 'text/vtt; charset=utf-8'
        if file_path.suffix == '.srt':
            content_type = 'application/x-subrip; charset=utf-8'
        if file_path.suffix == '.md':
            content_type = 'text/markdown; charset=utf-8'
        range_header = self.headers.get('Range')
        start, end = 0, size - 1
        partial = False
        if range_header and range_header.startswith('bytes='):
            spec = range_header[6:].split(',')[0].strip()
            if spec.startswith('-'):
                length = int(spec[1:] or '0')
                start = max(0, size - length)
            else:
                parts = spec.split('-')
                start = int(parts[0] or '0')
                if len(parts) > 1 and parts[1]:
                    end = min(int(parts[1]), size - 1)
            if start >= size or start < 0 or end < start:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            partial = True
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(length))
        self.send_header('Accept-Ranges', 'bytes')
        if partial:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Cache-Control', 'public, max-age=300')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if head_only:
            return
        try:
            with open(file_path, 'rb') as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self._send(False)

    def do_HEAD(self):
        self._send(True)

if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', 28100), Handler).serve_forever()
