from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import webbrowser
address=('127.0.0.1',8765)
with ThreadingHTTPServer(address,partial(SimpleHTTPRequestHandler,directory=str(Path(__file__).parent/'app'))) as server:
    print('자격증 기출 CBT  http://127.0.0.1:8765/  (종료 Ctrl+C)')
    webbrowser.open('http://127.0.0.1:8765/')
    server.serve_forever()
