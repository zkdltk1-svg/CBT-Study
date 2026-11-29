import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw
from v3.survey import layout, run
from v3.profile import build


class SurveyTest(unittest.TestCase):
    def test_folder_and_zip_are_read_only_and_duplicates_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); folder=root/'input'; folder.mkdir()
            im=Image.new('RGB',(400,600),'white'); draw=ImageDraw.Draw(im)
            for y in range(80,520,30):
                draw.rectangle((30,y,150,y+5),fill='black')
                draw.rectangle((250,y,370,y+5),fill='black')
            im.save(folder/'2.png'); im.save(folder/'10.png'); im.close()
            before=(folder/'2.png').read_bytes()
            result=run(folder,root/'out',1,2,False)
            self.assertEqual([p['name'] for p in result['pages']],['2.png','10.png'])
            self.assertEqual(result['pages'][1]['duplicateOf'],1)
            self.assertEqual(result['validation']['approved'],0)
            profile=build(root/'out'/'survey.json',root/'profile')
            self.assertEqual(profile['status'],'draft-inactive')
            self.assertFalse(profile['validation']['active'])
            with self.assertRaises(ValueError): build(root/'out'/'survey.json',root/'profile')
            self.assertEqual((folder/'2.png').read_bytes(),before)
            with zipfile.ZipFile(root/'pages.zip','w') as z:
                z.write(folder/'2.png','2.png')
            self.assertEqual(len(run(root/'pages.zip',root/'zip-out',1,1,False)['pages']),1)
            with self.assertRaises(ValueError): run(folder,folder/'output',1,1,False)
            with self.assertRaises(ValueError): run(folder,root/'out',1,1,False)

    def test_single_blank_page_not_forced_into_columns(self):
        im=Image.new('RGB',(400,600),'white')
        self.assertEqual(layout(im)['columns'],1)

    def test_full_width_exam_header_does_not_hide_body_columns(self):
        im=Image.new('RGB',(400,600),'white'); d=ImageDraw.Draw(im)
        d.rectangle((10,55,390,145),fill='black')
        for y in range(190,540,25):
            d.rectangle((25,y,165,y+6),fill='black')
            d.rectangle((235,y,375,y+6),fill='black')
        self.assertEqual(layout(im)['columns'],2)

    def test_single_column_explanation_is_not_split(self):
        im=Image.new('RGB',(400,600),'white'); d=ImageDraw.Draw(im)
        d.rectangle((10,55,390,145),fill='black')
        for y in range(190,540,25):
            d.rectangle((40,y,360,y+6),fill='black')
        self.assertEqual(layout(im)['columns'],1)

    def test_actual_exam_opening_page(self):
        pages=list(Path('private/input').rglob('210336.jpg'))
        if not pages:
            self.skipTest('private source image unavailable')
        with Image.open(pages[0]) as im:
            self.assertEqual(layout(im)['columns'],2)

    def test_actual_explanation_page_not_forced_into_two_columns(self):
        pages=list(Path('private/input').rglob('210294.jpg'))
        if not pages:
            self.skipTest('private source image unavailable')
        with Image.open(pages[0]) as im:
            self.assertEqual(layout(im)['columns'],1)


if __name__=='__main__': unittest.main()
