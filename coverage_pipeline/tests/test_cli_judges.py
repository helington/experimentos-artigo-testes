import json
import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cli_judges as cli

class CliJudgeTests(unittest.TestCase):
    def args(self):
        return SimpleNamespace(cli_metadata={'binary':'mock-cli'},cli_effort='medium',timeout=1)

    def test_removes_api_keys(self):
        with patch.dict(os.environ, {name:'secret' for name in cli.API_ENV}):
            env=cli.subscription_env()
        self.assertFalse(any(name in env for name in cli.API_ENV))

    def test_codex_extracts_answer(self):
        def run(command,cwd,env,timeout,prompt=None):
            Path(command[command.index('-o')+1]).write_text('{"evaluations":[]}')
            self.assertIn('--ephemeral',command)
            self.assertIn('--ignore-user-config',command)
            self.assertEqual(prompt,'blind-data')
            return json.dumps({'type':'item.completed','item':{'type':'agent_message'}})+'\n'+json.dumps({'type':'turn.completed','usage':{'input_tokens':10}}),''
        with patch.object(cli,'run',side_effect=run):
            raw,usage=cli.call('codex-cli','test-model','blind-data','rubric',self.args())
        self.assertEqual(json.loads(raw),{'evaluations':[]})
        self.assertEqual(usage['tokens']['input_tokens'],10)

    def test_codex_rejects_tools(self):
        with patch.object(cli,'run',return_value=(json.dumps({'type':'item.completed','item':{'type':'command_execution'}}),'')):
            with self.assertRaises(ValueError):cli.call('codex-cli','test','data','rubric',self.args())

    def test_gemini_oauth_and_no_tools(self):
        def run(command,cwd,env,timeout,prompt=None):
            settings=json.loads(Path(env['GEMINI_CLI_SYSTEM_SETTINGS_PATH']).read_text())
            self.assertEqual(settings['security']['auth']['enforcedType'],'oauth-personal')
            self.assertEqual(settings['tools']['core'],[])
            self.assertFalse(settings['hooksConfig']['enabled'])
            return '\n'.join(json.dumps(x) for x in [
                {'type':'init','model':'test'},
                {'type':'message','role':'assistant','content':'{"evaluations":[]}'},
                {'type':'result','status':'success','stats':{}}]),''
        with patch.object(cli,'run',side_effect=run):
            raw,usage=cli.call('gemini-cli','test','data','rubric',self.args())
        self.assertEqual(usage['effective_model'],'test')
        self.assertEqual(json.loads(raw),{'evaluations':[]})

    def test_gemini_rejects_fallback_model(self):
        with patch.object(cli,'run',return_value=(json.dumps({'type':'init','model':'other'}),'')):
            with self.assertRaises(ValueError):cli.call('gemini-cli','test','data','rubric',self.args())

    def test_antigravity_inline_prompt(self):
        def run(command,cwd,env,timeout,prompt=None):
            self.assertIsNone(prompt)
            self.assertIn('blind-suite',command[command.index('-p')+1])
            settings=json.loads(command[command.index('--settings')+1])
            self.assertEqual(settings['toolPermission'],'strict')
            self.assertFalse(settings['useG1Credits'])
            events=[{'event':'init','init':{'model':'test'}},
                    {'event':'result','result':{'status':'SUCCESS','structured_output':{'evaluations':[]},'usage':{}}}]
            return '\n'.join(map(json.dumps,events)),''
        with patch.object(cli,'run',side_effect=run):
            raw,usage=cli.call('antigravity-cli','test','blind-suite','rubric',self.args())
        self.assertEqual(json.loads(raw),{'evaluations':[]})
        self.assertEqual(usage['effective_model'],'test')

    def test_antigravity_rejects_tool(self):
        events=[{'event':'init','init':{'model':'test'}},
                {'event':'step_update','step_update':{'step_type':'tool','tool_name':'read_file'}}]
        with patch.object(cli,'run',return_value=('\n'.join(map(json.dumps,events)),'')):
            with self.assertRaises(ValueError):cli.call('antigravity-cli','test','data','rules',self.args())

if __name__=='__main__':unittest.main()
