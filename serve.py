"""Serve the study PWA from a stable loopback origin, preserving its IndexedDB."""
from functools import partial
from http.client import HTTPConnection, HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import sys
import webbrowser

APP = Path(__file__).resolve().parent / 'app'
ADDRESS = ('127.0.0.1', 8765)


class StudyServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class StudyHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)
        return None


def same_application(address):
    conn = HTTPConnection(*address, timeout=2)
    try:
        # Direct loopback requests only. Never follow another server's redirect.
        for filename in ('index.html', 'sw.js'):
            local = (APP / filename).read_bytes()
            conn.request('GET', '/' + filename)
            response = conn.getresponse()
            if response.status != 200 or response.read(len(local)+1) != local:
                return False
        return True
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


def run(address=ADDRESS, opener=webbrowser.open):
    url = f'http://{address[0]}:{address[1]}/'
    try:
        server = StudyServer(address, partial(StudyHandler, directory=str(APP)))
    except OSError as exc:
        if not same_application(address):
            print(f'CBT를 시작할 수 없습니다. {address[1]} 포트를 사용하는 프로그램을 확인하세요.\n{exc}',
                  file=sys.stderr)
            return 1
        opener(url)
        return 0
    with server:
        print(f'자격증 기출 CBT  {url}  (종료 Ctrl+C)')
        opener(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
