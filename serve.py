from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import webbrowser

address = ('127.0.0.1', 8765)
url = f'http://{address[0]}:{address[1]}/'
try:
    server = ThreadingHTTPServer(address, partial(SimpleHTTPRequestHandler, directory=str(Path(__file__).parent / 'app')))
except OSError:
    webbrowser.open(url)
else:
    with server:
        print(f'자격증 기출 CBT  {url}  (종료 Ctrl+C)')
        webbrowser.open(url)
        server.serve_forever()
