"""Synthetic counterexamples; real source checks are in warning_truth.json."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw
from v3.candidate_integrity import inspect_image
from v3.unmarked_explanation import propose


class SmallFragmentTests(unittest.TestCase):
    def setUp(self):
        self.image=Image.new('RGB',(200,30),'white');ImageDraw.Draw(self.image).polygon(
            [(45,2),(49,11),(60,11),(52,17),(55,28),(45,21),(35,28),(38,17),(30,11),(41,11)],fill='black')
        self.context=dict(evidence='top-band-left-of-previous-answer',box=[0,0,200,30],
            following=[0,30,300,350],number=[30,34,60,58])

    def test_complete_small_marker_with_contiguous_body_is_not_blank(self):
        self.assertTrue(inspect_image(self.image)['warnings'])
        self.assertEqual(inspect_image(self.image,self.context)['warnings'],[])

    def test_blank_cannot_be_exempted_by_role(self):
        self.assertEqual(inspect_image(Image.new('RGB',(200,30),'white'),self.context)['warnings'],['blank-image'])

    def test_missing_continuation_keeps_warning(self):
        self.context['following'][1]=40
        self.assertTrue(inspect_image(self.image,self.context)['warnings'])

    def test_top_clipped_marker_keeps_warning(self):
        clipped=self.image.crop((0,5,200,30))
        self.assertTrue(inspect_image(clipped,self.context)['warnings'])

    def test_edge_only_print_keeps_warning(self):
        im=Image.new('RGB',(200,30),'white');ImageDraw.Draw(im).rectangle((0,0,1,29),fill='black')
        self.assertTrue(inspect_image(im,self.context)['warnings'])

    def test_small_formula_without_role_is_not_silently_exempted(self):
        context=copy.deepcopy(self.context);context['evidence']='ordinary-solution'
        self.assertTrue(inspect_image(self.image,context)['warnings'])


class UnmarkedBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory());self.root=Path(self.tmp);self.markers=self.root/'markers';self.markers.mkdir()
        self.image=Image.new('RGB',(800,1000),'white');d=ImageDraw.Draw(self.image)
        for y in (250,310,370,430):d.rectangle((30,y,160,y+29),fill='black')
        d.rectangle((30,500,130,520),fill='black')
        for y in (550,650,750):d.line((30,y,395,y),fill='black',width=3)
        for x in (30,200,395):d.line((x,550,x,750),fill='black',width=3)
        entries=[]
        for i in range(1,5):
            Image.new('L',(30,30),i).save(self.root/f't{i}.png')
            entries.append(dict(file=f'choice-{i}.png',sourceFile=f't{i}.png',sourceBox=[0,0,30,30]))
        (self.markers/'manifest.json').write_text(json.dumps(dict(templates=entries)))
        self.q=dict(col=0,solution_regions=[],answer_region=[],validation_evidence=dict(numberBox=[.02,.1,.05,.12]))
        self.page=dict(index=1,file='source.png',numbers=[])
        self.answers=self.enterContext(patch('v3.unmarked_explanation.leading_answer_candidates',return_value=[dict(box=[.42,.85,.45,.87],value=3,score=.9)]))
        def hits(roi,template,*args,**kwargs):
            value=int(template[0,0]);y=250+(value-1)*60-100
            return [dict(box=[30,y,60,y+30],score=.95)]
        self.hits=self.enterContext(patch('v3.unmarked_explanation.template_hits',side_effect=hits))

    def execute(self):
        self.image.save(self.root/'source.png')
        return propose(self.root,self.markers,self.page,self.q,np.asarray(self.image),dict(columns=2,gutter=.5))

    def test_supported_narrow_layout_yields_review_candidate(self):
        result=self.execute();self.assertIsNotNone(result)
        self.assertEqual(result['evidence']['status'],'REVIEW')
        self.assertLess(result['question'][-1]['box'][3],.5)
        self.assertGreater(result['solution'][0]['box'][1],.459)

    def test_multiline_fourth_choice_is_not_split_at_first_whitespace(self):
        ImageDraw.Draw(self.image).rectangle((30,470,160,489),fill='black')
        self.assertIsNone(self.execute())

    def test_missing_choice_is_not_filled_from_expected_sequence(self):
        self.hits.side_effect=lambda roi,template,*a,**kw:[]
        self.assertIsNone(self.execute())

    def test_competing_terminal_answer_blocks(self):
        self.answers.return_value*=2
        self.assertIsNone(self.execute())

    def test_table_without_separate_heading_is_not_assumed_explanation(self):
        ImageDraw.Draw(self.image).rectangle((30,500,130,520),fill='white')
        self.assertIsNone(self.execute())

    def test_next_number_bounds_the_answer_search(self):
        self.page['numbers']=[dict(col=0,box=[.02,.8,.05,.82])]
        self.answers.return_value=[]
        self.assertIsNone(self.execute())
        self.assertEqual(self.answers.call_args.args[-1],.8)
