#!/usr/bin/env python3
"""Reproducible Claude Code generation orchestrator. Python 3.10+, stdlib only.

Uses a fresh `claude -p` invocation for every planned run. No resume, no MCP
servers, no user customizations. C1 has no tools besides the structured-output
channel; C2 adds read-only tools (Read, Glob, Grep) confined to its frozen
codebase. A mock pilot validates instrumentation without invoking any model.
"""
import argparse
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / 'configs/experiment.json'
FIELDS = ['run_id','phase','scenario_id','treatment','codebase_condition','model_label','model_id','repetition','prompt_version','system_prompt_version','effort','cli_version','schedule_seed','git_commit','input_sha256','prompt_sha256','system_prompt_sha256','schema_sha256','started_at','finished_at','elapsed_seconds','exit_code','status','thread_id','resolved_model','num_turns','tool_calls','permission_denials','input_tokens','cached_input_tokens','cache_creation_input_tokens','output_tokens','reasoning_output_tokens','cost_usd','test_cases_count','files_count','output_valid','error','run_directory']


def load():
    return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def filehash(path):
    return sha(Path(path).read_bytes())


def plan(cfg, phase):
    rows=[]
    scenarios = cfg['scenarios']
    repetitions = range(1, cfg['repetitions'] + 1)
    if phase in ('pilot', 'mock'):
        scenario = cfg['pilot_scenario']
        if scenario not in scenarios:
            raise ValueError(f'Cenário de piloto inválido: {scenario}')
        scenarios = [scenario]
        repetitions = range(1, 2)
    for s,t,c,m,r in itertools.product(scenarios,cfg['treatments'],cfg['conditions'],cfg['models'],repetitions):
        rows.append({'run_id':f'{phase}_{s}_{t}_{c}_{m}_r{r:02d}', 'phase':phase,'scenario_id':s,'treatment':t,'codebase_condition':c,'model_label':m,'model_id':cfg['models'][m],'repetition':r})
    random.Random(cfg['schedule_seed']).shuffle(rows)
    return rows


def output_folder(cfg, phase):
    # C1 keeps its original folders; other conditions get their own suffix.
    suffix = '' if cfg['conditions'] == ['C1'] else '-' + '-'.join(cfg['conditions'])
    if phase in ('pilot', 'mock') and cfg['prompt_version'] != 'v1.1.0':
        return ROOT / 'outputs' / f"{phase}-{cfg['prompt_version']}{suffix}"
    return ROOT / 'outputs' / f"{phase}{suffix}"


def for_condition(cfg, condition):
    """Configuration for a single codebase condition, with its overrides."""
    if condition not in cfg['codebase_paths']:
        raise ValueError(f'Condição desconhecida: {condition}')
    return {**cfg, **cfg.get('condition_overrides', {}).get(condition, {}), 'conditions': [condition]}


def create_plan(cfg, phase):
    out=output_folder(cfg, phase)
    out.mkdir(parents=True,exist_ok=True)
    rows=plan(cfg,phase)
    with (out/'plan.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(f'Planejamento: {len(rows)} combinações -> {out/"plan.csv"}')
    return rows


def preflight(cfg, mock, phase):
    if mock:return
    if phase=='main' and not cfg['preflight_approved']:
        raise RuntimeError('preflight_approved=false. Rode e revise o piloto, depois aprove manualmente na configuração.')
    if not shutil.which('claude'):
        raise RuntimeError('Claude Code CLI (claude) não encontrado no PATH')
    for name in cfg['conditions']:
        path = ROOT / cfg['codebase_paths'][name]
        if not path.is_dir():
            raise RuntimeError(f'Codebase inválida: {name} -> {path}')
        if name == 'C1' and (not (path / '.git').is_dir() or any(
            entry.name != '.git' for entry in path.iterdir()
        )):
            raise RuntimeError(f'C1 deve ser um repositório Git vazio: {path}')
        expected = cfg.get('codebase_commits', {}).get(name)
        if expected:
            status = subprocess.run(['git', '-C', str(path), 'status', '--porcelain', '--ignored'],
                                    capture_output=True, text=True, timeout=30)
            if git_commit(path) != expected or status.returncode != 0 or status.stdout.strip():
                raise RuntimeError(f'{name} deve estar limpa e no commit congelado {expected}: {path}')
    for name,p in cfg['input_paths'].items():
        if not (ROOT/p).is_file():raise RuntimeError(f'Documento ausente: {name} -> {p}')
        if 'PLACEHOLDER' in (ROOT/p).read_text(encoding='utf-8')[:200]:raise RuntimeError(f'Documento de requisitos ainda é placeholder: {name}')
    for name,model in cfg['models'].items():
        if model.startswith('PREENCHER_'):raise RuntimeError(f'Model ID pendente: {name}')


def git_commit(path):
    try:
        x=subprocess.run(['git','-C',str(path),'rev-parse','HEAD'],capture_output=True,text=True,timeout=5)
        return x.stdout.strip() if x.returncode==0 else ''
    except (OSError,subprocess.TimeoutExpired):return ''


def make_prompt(cfg,row):
    template=(ROOT/'prompts'/f"base_{cfg['prompt_version']}.txt").read_text(encoding='utf-8')
    doc=(ROOT/cfg['input_paths'][row['treatment']]).read_text(encoding='utf-8')
    scenario_id = row['scenario_id']
    return template.format(
        scenario_id=scenario_id,
        scenario_title=cfg.get('scenario_titles', {}).get(scenario_id, ''),
        treatment=row['treatment'],
        requirements=doc,
    ), doc


def claude_executable():
    return str(Path(shutil.which('claude')).resolve())


def cli_version():
    try:
        x=subprocess.run([claude_executable(),'--version'],capture_output=True,text=True,timeout=30)
        return x.stdout.strip()
    except (OSError,TypeError,subprocess.TimeoutExpired):return ''


def system_prompt(cfg):
    return (ROOT/'prompts'/f"system_{cfg['system_prompt_version']}.txt").read_text(encoding='utf-8').strip()


def claude_command(cfg, model, schema_text):
    """Fresh, non-persistent headless session.

    --tools "" (C1) leaves only the internal StructuredOutput channel used by
    --json-schema; C2 adds read-only tools, which the CLI confines to the
    working directory (reads elsewhere are denied in -p mode); --safe-mode drops CLAUDE.md, skills, plugins, hooks, MCP and
    output styles; --system-prompt replaces the default coding-agent prompt so
    no working directory, git status or memory sections reach the model.
    """
    cmd = [
        claude_executable(), '-p',
        '--model', model,
        '--safe-mode',
        '--tools', cfg.get('tools', ''),
        '--strict-mcp-config',
        '--no-session-persistence',
        '--disable-slash-commands',
        '--system-prompt', system_prompt(cfg),
        '--output-format', 'stream-json', '--verbose',
        '--json-schema', schema_text,
    ]
    if cfg.get('effort'):
        cmd += ['--effort', cfg['effort']]
    return cmd


def parse_events(path):
    """Extract session data, usage and the structured output from stream-json."""
    out={'thread_id':'','resolved_model':'','num_turns':'','tool_calls':0,'permission_denials':'','input_tokens':'','cached_input_tokens':'','cache_creation_input_tokens':'','output_tokens':'','reasoning_output_tokens':'','cost_usd':''}
    result=None
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip():continue
            ev=json.loads(line)
            if ev.get('type')=='system' and ev.get('subtype')=='init':
                out['thread_id']=ev.get('session_id','');out['resolved_model']=ev.get('model','')
            if ev.get('type')=='assistant':
                out['tool_calls']+=sum(1 for c in ev.get('message',{}).get('content',[])
                                       if c.get('type')=='tool_use' and c.get('name')!='StructuredOutput')
            if ev.get('type')=='result':result=ev
    except (OSError,ValueError):pass
    if result:
        usage=result.get('usage') or {}
        out['num_turns']=result.get('num_turns','')
        out['permission_denials']=len(result.get('permission_denials') or [])
        out['input_tokens']=usage.get('input_tokens','')
        out['cached_input_tokens']=usage.get('cache_read_input_tokens','')
        out['cache_creation_input_tokens']=usage.get('cache_creation_input_tokens','')
        out['output_tokens']=usage.get('output_tokens','')
        out['cost_usd']=result.get('total_cost_usd','')
    return out,result


def validate_output(path,scenario):
    data=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or set(data)!= {'scenario_id','test_cases','automation_files','gaps'}:raise ValueError('Campos raiz inválidos')
    if data['scenario_id']!=scenario:raise ValueError('Cenário de saída diferente do solicitado')
    if not isinstance(data['test_cases'],list) or not isinstance(data['automation_files'],list) or not isinstance(data['gaps'],list):raise ValueError('Listas inválidas')
    fields={'test_id','objective','preconditions','inputs','steps','expected_result','requirement_reference','automation_file','automatable','automation_limitation'}
    for case in data['test_cases']:
        if set(case)!=fields or not isinstance(case['steps'],list) or not isinstance(case['automatable'],bool):raise ValueError('Caso inválido')
    for f in data['automation_files']:
        if set(f)!={'path','content'} or not all(isinstance(f[k],str) for k in f):raise ValueError('Arquivo inválido')
        p=Path(f['path'])
        if p.is_absolute() or '..' in p.parts:raise ValueError('Path inseguro na saída')
    return data


def mock_output(row):
    return {'scenario_id':row['scenario_id'],'test_cases':[], 'automation_files':[], 'gaps':['MOCK DE INSTRUMENTAÇÃO: não é geração de modelo e não pode entrar na análise.']}


RETRYABLE = {'CLI_FAILED', 'TIMEOUT'}


def archive_failed(cfg, row, d):
    """Move a failed attempt aside (never delete) so the run can be repeated."""
    meta=json.loads((d/'metadata.json').read_text(encoding='utf-8'))
    if meta.get('status') not in RETRYABLE:return False
    target=output_folder(cfg,row['phase'])/'failed_attempts'/f"{row['run_id']}__{meta.get('started_at','').replace(':','')}"
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.move(str(d),str(target))
    print('TENTATIVA FALHA ARQUIVADA:',row['run_id'],'->',target.relative_to(ROOT))
    return True


def run(cfg,row,mock,retry_failed=False):
    d = output_folder(cfg, row['phase']) / 'runs' / row['run_id']
    if retry_failed and (d/'metadata.json').exists():
        archive_failed(cfg,row,d)
    d.mkdir(parents=True, exist_ok=True)
    if (d/'metadata.json').exists():
        print('IGNORADO (já existe):',row['run_id']);return
    prompt,doc=make_prompt(cfg,row)
    (d/'prompt.txt').write_text(prompt,encoding='utf-8')
    (d/'input_requirements.txt').write_text(doc,encoding='utf-8')
    schema=ROOT/'schemas/output_schema.json'
    codebase = (ROOT / cfg['codebase_paths'][row['codebase_condition']]).resolve()
    sysprompt=system_prompt(cfg)
    meta={**row,'prompt_version':cfg['prompt_version'],'system_prompt_version':cfg['system_prompt_version'],'effort':cfg.get('effort') or '','cli_version':'MOCK' if mock else cli_version(),'schedule_seed':cfg['schedule_seed'],'git_commit':'MOCK' if mock else git_commit(codebase),'input_sha256':sha(doc.encode()),'prompt_sha256':sha(prompt.encode()),'system_prompt_sha256':sha(sysprompt.encode()),'schema_sha256':filehash(schema),'started_at':stamp(),'finished_at':'','elapsed_seconds':'','exit_code':'','status':'','thread_id':'','resolved_model':'','num_turns':'','tool_calls':'','permission_denials':'','input_tokens':'','cached_input_tokens':'','cache_creation_input_tokens':'','output_tokens':'','reasoning_output_tokens':'','cost_usd':'','test_cases_count':'','files_count':'','output_valid':False,'error':'','run_directory':str(d.relative_to(ROOT))}
    start=time.monotonic()
    try:
        if mock:
            (d/'final.json').write_text(json.dumps(mock_output(row),ensure_ascii=False,indent=2),encoding='utf-8')
            (d/'events.jsonl').write_text('',encoding='utf-8');(d/'stderr.txt').write_text('',encoding='utf-8')
            meta['exit_code']=0;meta['status']='MOCK_NOT_FOR_ANALYSIS'
        else:
            schema_text=json.dumps(json.loads(schema.read_text(encoding='utf-8')),ensure_ascii=False,separators=(',',':'))
            cmd = claude_command(cfg, row['model_id'], schema_text)
            (d/'command.json').write_text(json.dumps({'cwd':str(codebase),'argv':cmd},ensure_ascii=False,indent=2),encoding='utf-8')
            with (d/'events.jsonl').open('w',encoding='utf-8') as ev, (d/'stderr.txt').open('w',encoding='utf-8') as err:
                completed=subprocess.run(cmd,input=prompt,text=True,stdout=ev,stderr=err,cwd=codebase,timeout=cfg['timeout_seconds'],check=False)
            meta['exit_code']=completed.returncode
            usage,result=parse_events(d/'events.jsonl')
            meta.update(usage)
            if completed.returncode!=0 or not result or result.get('is_error') or result.get('subtype')!='success':
                meta['status']='CLI_FAILED'
                if result:meta['error']=f"subtype={result.get('subtype')} api_error_status={result.get('api_error_status')} result={str(result.get('result',''))[:500]}"
                raise RuntimeError(meta['error'] or f'CLI terminou com código {completed.returncode}')
            if meta['resolved_model'] and meta['resolved_model']!=row['model_id']:
                meta['status']='MODEL_MISMATCH'
                raise RuntimeError(f"Modelo efetivo {meta['resolved_model']} difere do planejado {row['model_id']}")
            final=result.get('structured_output')
            if final is None:
                final=json.loads(result.get('result') or '')
            (d/'final.json').write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding='utf-8')
            meta['status']='COMPLETE'
        data=validate_output(d/'final.json',row['scenario_id'])
        meta['test_cases_count']=len(data['test_cases']);meta['files_count']=len(data['automation_files']);meta['output_valid']=True
    except subprocess.TimeoutExpired as ex:
        meta['status']='TIMEOUT';meta['error']=str(ex)
    except Exception as ex:
        if not meta['status']:meta['status']='VALIDATION_FAILED'
        meta['error']=str(ex)
    finally:
        meta['finished_at']=stamp();meta['elapsed_seconds']=round(time.monotonic()-start,3)
        (d/'metadata.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        print(row['run_id'],meta['status'], 'valid:',meta['output_valid'],flush=True)
    return meta['status']


def export(cfg, phase):
    folder=output_folder(cfg, phase)
    folder.mkdir(parents=True,exist_ok=True)
    metas=sorted((folder/'runs').glob('*/metadata.json')) if (folder/'runs').exists() else []
    with (folder/'geracoes.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
        for p in metas:w.writerow({k:json.loads(p.read_text(encoding='utf-8')).get(k,'') for k in FIELDS})
    print(f'Exportado: {len(metas)} registros -> {folder/"geracoes.csv"}')


def main():
    ap=argparse.ArgumentParser(description='Planejamento e coleta para o estudo de requisitos')
    ap.add_argument('command',choices=['plan','run','export'])
    ap.add_argument('--phase',choices=['mock','pilot','main'],default='pilot')
    ap.add_argument('--mock',action='store_true',help='Apenas valida infraestrutura; nunca são resultados científicos')
    ap.add_argument('--condition',default='C1',help='Condição de codebase (C1 ou C2)')
    ap.add_argument('--limit',type=int,default=None)
    ap.add_argument('--retry-failed',action='store_true',help='Arquiva tentativas CLI_FAILED/TIMEOUT em failed_attempts/ e repete essas rodadas')
    a=ap.parse_args();cfg=for_condition(load(),a.condition)
    if a.command=='plan':create_plan(cfg,a.phase);return
    if a.command=='export':export(cfg,a.phase);return
    if a.phase=='mock':ap.error('Para executar o mock, use run --phase pilot --mock')
    if a.mock and a.phase!='pilot':ap.error('--mock é permitido apenas com --phase pilot')
    preflight(cfg,a.mock,a.phase)
    rows=create_plan(cfg,'mock' if a.mock else a.phase)
    if a.limit is not None:rows=rows[:a.limit]
    failures=0
    for row in rows:
        status=run(cfg,row,a.mock,a.retry_failed)
        failures=failures+1 if status in RETRYABLE else 0
        if failures>=3:
            print('INTERROMPIDO: 3 falhas seguidas do CLI (provável limite de uso). Repita depois com --retry-failed.',flush=True)
            break
    export(cfg,'mock' if a.mock else a.phase)

if __name__=='__main__':main()
