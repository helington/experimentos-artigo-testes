import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mutation

class MutationTests(unittest.TestCase):
    def test_reject_traversal(self):
        for s in ('../src/x.ts','/etc/passwd','x\\y.ts','./x.ts'):
            with self.subTest(s=s),self.assertRaises(ValueError):mutation.safe_rel(s)
    def test_manifest_validation(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);(base/'a.ts').write_text('const x = 7;')
            f=base/'mutants.json';f.write_text(json.dumps({'mutants':[{'id':'m1','scenario_id':'C01','file':'a.ts','old':'7','new':'8'}]}))
            ms=mutation.parse_mutants(f,'C01');mutation.check_mutants(base,ms)
            p,s=mutation.apply_mutant(base,ms[0]);self.assertIn('8',p.read_text());p.write_text(s)
            self.assertEqual(p.read_text(),'const x = 7;')
    def test_duplicate_old_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);(base/'a.ts').write_text('a + a')
            with self.assertRaises(ValueError):mutation.check_mutants(base,[{'id':'m','file':'a.ts','old':'a','new':'b'}])
    def test_report_baseline_failure_not_zero(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);mutation.save_json(base/'suites'/'x.json',{'run_id':'x','scenario_id':'C01','baseline':{'status':'FAIL'},'complete':True,'mutants':[]})
            class A:out=td
            mutation.report(A())
            with (base/'reports'/'mutation_suites.csv').open() as f:
                rows=list(__import__('csv').DictReader(f))
            self.assertEqual(rows[0]['score_status'],'NOT_ESTIMABLE')
            self.assertEqual(rows[0]['mutation_score_pct'],'')

if __name__=='__main__':unittest.main()
