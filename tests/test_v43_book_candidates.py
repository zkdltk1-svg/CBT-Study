import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from v3.book_candidates import run


class ResumableBookCandidatesTest(unittest.TestCase):
    def test_resume_and_reject_changed_source(self):
        templates = Path('private/v3/verified-digit-training')
        markers = Path('private/v3/marker-training-v3')
        if not templates.exists() or not markers.exists():
            self.skipTest('private template data unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/'source'
            source.mkdir()
            image = source/'1.jpg'
            Image.new('RGB', (400, 600), 'white').save(image)
            first = run(source, templates, markers, root/'out')
            self.assertEqual(first['created'], 1)
            record = json.loads((root/'out/pages/00001.json').read_text(encoding='utf8'))
            self.assertEqual(record['status'], 'REVIEW')
            self.assertIsNone(record['exam'])
            second = run(source, templates, markers, root/'out')
            self.assertEqual(second['reused'], 1)
            Image.new('RGB', (400, 600), 'black').save(image)
            with self.assertRaises(ValueError):
                run(source, templates, markers, root/'out')


if __name__ == '__main__':
    unittest.main()
