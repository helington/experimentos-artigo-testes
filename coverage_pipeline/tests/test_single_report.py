import csv
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import coverage_pipeline as p
from single_report import report_single

class SingleReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.config={'model':'test','provider':'test','prompt_version':p.PROMPT_VERSION,'system_prompt_sha256':'prompt-hash'}
        self.jobs=[]
        for index in range(3):
            blind=f'id{index}'
            job={'catalog':[{'behavior_id':f'B{i:02}'} for i in range(1,9)],'test_cases':[{'test_id':'T01'}]}
            info={'blind_id':blind,'run_id':blind,'scenario_id':'C01','codebase_condition':'C1','model_label':'generator','treatment':'T1','repetition':index+1,'input_hash':p.sha_obj(job)}
            self.jobs.append(info);p.dump_json(self.root/'prepared'/f'{blind}.json',job)
        p.dump_json(self.root/'private_manifest.json',{'prompt_version':p.PROMPT_VERSION,'system_prompt_sha256':'prompt-hash','jobs':self.jobs})
        p.dump_json(self.root/'judges/gemini/config.json',self.config)
        self.args=SimpleNamespace(out=str(self.root),judge='gemini',judge_a=None,judge_b=None)

    def result(self,index,integral=2):
        evaluations=[]
        for i in range(8):
            full=i<integral
            evaluations.append({'behavior_id':f'B{i+1:02}','classification':'INTEGRAL' if full else 'NAO_COBERTO',
                'evidence_test_ids':['T01'] if full else [],'criteria':dict.fromkeys(p.CATEGORIES,'VERIFICADO' if full else 'NAO_VERIFICADO'),
                'missing_requirements':[] if full else ['Sem evidência'],'justification':'Verificação explícita presente.' if full else 'Ausência de comportamento relevante.'})
        info=self.jobs[index]
        p.dump_json(self.root/'judges/gemini'/f"{info['blind_id']}.json",{**info,'config_hash':p.sha_obj(self.config),'prompt_version':p.PROMPT_VERSION,'response':{'evaluations':evaluations}})

    def test_missing_invalid_and_groups(self):
        self.result(0)
        self.result(2)
        bad=self.root/'judges/gemini/id2.json';data=json.loads(bad.read_text());data['input_hash']='bad';p.dump_json(bad,data)
        marker=self.root/'reports/resumo.json';marker.parent.mkdir();marker.write_text('preserve paired')
        report_single(self.args)
        out=self.root/'reports/single/gemini'
        summary=json.loads((out/'resumo.json').read_text())
        self.assertEqual(summary['suites_evaluated'],1)
        self.assertEqual(summary['suites_missing'],1)
        self.assertEqual(summary['suites_invalid'],1)
        self.assertEqual(summary['mean_coverage_pct_evaluated_suites'],25)
        self.assertNotIn('kappa_cohen',summary)
        self.assertEqual(marker.read_text(),'preserve paired')
        rows=p.read_csv(out/'cobertura_suites.csv')
        self.assertEqual([r['coverage_pct'] for r in rows],['25.0','',''])
        group=p.read_csv(out/'cobertura_por_cenario.csv')[0]
        self.assertEqual(group['n_evaluated'],'1');self.assertEqual(group['n_planned'],'3')
        self.assertEqual(group['group_complete'],'False')

    def test_valid_zero_coverage_is_zero(self):
        for i in range(3):self.result(i,0)
        report_single(self.args)
        summary=json.loads((self.root/'reports/single/gemini/resumo.json').read_text())
        self.assertTrue(summary['report_complete'])
        self.assertEqual(summary['mean_coverage_pct_evaluated_suites'],0)
        self.assertEqual(summary['decisions_evaluated'],24)

    def test_rejects_mixed_modes_and_prompt(self):
        self.args.judge_a='another'
        with self.assertRaises(ValueError):report_single(self.args)
        self.args.judge_a=None
        self.config['prompt_version']='older';p.dump_json(self.root/'judges/gemini/config.json',self.config)
        with self.assertRaises(ValueError):report_single(self.args)

if __name__=='__main__':unittest.main()
