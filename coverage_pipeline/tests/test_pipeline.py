import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from coverage_pipeline import load_catalog, validate_response, kappa, sha_obj, dump_json

class TestCoveragePipeline(unittest.TestCase):
    def setUp(self):
        self.catalog=load_catalog(Path(__file__).resolve().parents[1]/'catalog'/'catalogo_B01_B40_rubrica.csv')
        self.job={'catalog':self.catalog['C01'],'test_cases':[{'test_id':'C01-TC01'}]}
    def good(self):
        return {'evaluations':[{'behavior_id':b['behavior_id'],'classification':'PARCIAL',
          'evidence_test_ids':['C01-TC01'],'criteria':dict.fromkeys(('preconditions','inputs','actions','expected_results'),'INCOMPLETO'),
          'missing_requirements':['Detalhamento insuficiente'],'justification':'Verifica a operação, mas não todos os aspectos.'} for b in self.job['catalog']]}
    def test_catalog(self):self.assertEqual(sum(len(s) for s in self.catalog.values()),40)
    def test_valid(self):self.assertEqual(len(validate_response(self.good(),self.job)['evaluations']),8)
    def test_malformed(self):
        x=self.good();x['evaluations'][0]['evidence_test_ids']=['inventado']
        with self.assertRaises(ValueError):validate_response(x,self.job)
    def test_integral_requires_full_criteria(self):
        x=self.good();x['evaluations'][0]['classification']='INTEGRAL'
        with self.assertRaises(ValueError):validate_response(x,self.job)
    def test_duplicate(self):
        x=self.good();x['evaluations'][1]['behavior_id']=x['evaluations'][0]['behavior_id']
        with self.assertRaises(ValueError):validate_response(x,self.job)
    def test_kappa(self):
        self.assertEqual(kappa([('INTEGRAL','INTEGRAL'),('PARCIAL','PARCIAL')]),1)
    def test_atomic_write(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.json';dump_json(p,{'A':'á'});self.assertEqual(json.loads(p.read_text()),{'A':'á'})
if __name__=='__main__':unittest.main()
