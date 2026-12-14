import contextlib
from functools import partial
import io
from pathlib import Path
import tempfile
import threading
import unittest

import serve


class LocalServer(unittest.TestCase):
    def existing(self, directory):
        server = serve.StudyServer(('127.0.0.1', 0), partial(serve.StudyHandler, directory=str(directory)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address

    def test_own_app_opens_unchanged_origin(self):
        address = self.existing(serve.APP)
        opened = []
        self.assertEqual(serve.run(address, opened.append), 0)
        self.assertEqual(opened, [f'http://127.0.0.1:{address[1]}/'])

    def test_occupied_port_does_not_open_unrelated_service(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (path/'index.html').write_text('another application')
        address = self.existing(path)
        opened = []
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(serve.run(address, opened.append), 1)
        self.assertEqual(opened, [])
