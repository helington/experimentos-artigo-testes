#!/usr/bin/env python3
"""Reproducible Codex generation orchestrator. Python 3.10+, stdlib only.

Uses a fresh Codex exec invocation for every planned run. No resume.
A mock pilot validates instrumentation without invoking any model.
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
FIELDS = ['run_id','phase','scenario_id','treatment','codebase_condition','model_label','model_id','repetition','prompt_version','schedule_seed','git_commit','input_sha256','prompt_sha256','schema_sha256','started_at','finished_at','elapsed_seconds','exit_code','status','thread_id','input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','test_cases_count','files_count','output_valid','error','run_directory']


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
    if phase in ('pilot', 'mock') and cfg['prompt_version'] != 'v1.1.0':
        return ROOT / 'outputs' / f"{phase}-{cfg['prompt_version']}"
    return ROOT / 'outputs' / phase


def create_plan(cfg, phase):
    out=output_folder(cfg, phase)
    out.mkdir(parents=True,exist_ok=True)
    rows=plan(cfg,phase)
    with (out/'plan.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(f'Planejamento: {len(rows)} combinações -> {out/"plan.csv"}')
    return rows


def preflight(cfg, mock):
    if mock:return
    if not cfg['preflight_approved']:
        raise RuntimeError('preflight_approved=false. Verifique o checklist e aprove manualmente.')
    if not shutil.which('codex'):
        raise RuntimeError('Codex CLI não encontrado no PATH')
    for name in cfg['conditions']:
        path = ROOT / cfg['codebase_paths'][name]
        if not path.is_dir():
            raise RuntimeError(f'Codebase inválida: {name} -> {path}')
        if name == 'C1' and (not (path / '.git').is_dir() or any(
            entry.name != '.git' for entry in path.iterdir()
        )):
            raise RuntimeError(f'C1 deve ser um repositório Git vazio: {path}')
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


def isolation_args(codebase):
    executable = Path(shutil.which('codex')).resolve()
    readable_paths = ', '.join(
        f'{json.dumps(str(path), ensure_ascii=False)}="read"'
        for path in (codebase, executable)
    )
    return [
        '-c', f'permissions.experiment.filesystem={{":minimal"="read", {readable_paths}}}',
        '-c', 'permissions.experiment.network.enabled=false',
    ]


def codex_command(codebase, model):
    return [
        str(Path(shutil.which('codex')).resolve()),
        'exec', '--json', '--ephemeral', '--ignore-user-config',
        '-c', 'default_permissions="experiment"',
        '-c', 'approval_policy="never"',
        '-c', 'web_search="disabled"',
        *isolation_args(codebase), '-m', model, '-C', str(codebase),
    ]


def parse_events(path):
    out={'thread_id':'','input_tokens':'','cached_input_tokens':'','output_tokens':'','reasoning_output_tokens':''}
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            ev=json.loads(line)
            if ev.get('type')=='thread.started':out['thread_id']=ev.get('thread_id','')
            if ev.get('type')=='turn.completed':
                for k in ['input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens']:
                    out[k]=ev.get('usage',{}).get(k,'')
    except (OSError,ValueError):pass
    return out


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


def run(cfg,row,mock):
    d = output_folder(cfg, row['phase']) / 'runs' / row['run_id']
    d.mkdir(parents=True, exist_ok=True)
    if (d/'metadata.json').exists():
        print('IGNORADO (já existe):',row['run_id']);return
    prompt,doc=make_prompt(cfg,row)
    (d/'prompt.txt').write_text(prompt,encoding='utf-8')
    (d/'input_requirements.txt').write_text(doc,encoding='utf-8')
    schema=ROOT/'schemas/output_schema.json'
    codebase = (ROOT / cfg['codebase_paths'][row['codebase_condition']]).resolve()
    meta={**row,'prompt_version':cfg['prompt_version'],'schedule_seed':cfg['schedule_seed'],'git_commit':'MOCK' if mock else git_commit(codebase),'input_sha256':sha(doc.encode()),'prompt_sha256':sha(prompt.encode()),'schema_sha256':filehash(schema),'started_at':stamp(),'finished_at':'','elapsed_seconds':'','exit_code':'','status':'','thread_id':'','input_tokens':'','cached_input_tokens':'','output_tokens':'','reasoning_output_tokens':'','test_cases_count':'','files_count':'','output_valid':False,'error':'','run_directory':str(d.relative_to(ROOT))}
    start=time.monotonic()
    try:
        if mock:
            (d/'final.json').write_text(json.dumps(mock_output(row),ensure_ascii=False,indent=2),encoding='utf-8')
            (d/'events.jsonl').write_text('',encoding='utf-8');(d/'stderr.txt').write_text('',encoding='utf-8')
            meta['exit_code']=0;meta['status']='MOCK_NOT_FOR_ANALYSIS'
        else:
            cmd = [
                *codex_command(codebase, row['model_id']),
                '--output-schema', str(schema.resolve()),
                '-o', str((d / 'final.json').resolve()), '-',
            ]
            (d/'command.json').write_text(json.dumps(cmd,ensure_ascii=False,indent=2),encoding='utf-8')
            with (d/'events.jsonl').open('w',encoding='utf-8') as ev, (d/'stderr.txt').open('w',encoding='utf-8') as err:
                completed=subprocess.run(cmd,input=prompt,text=True,stdout=ev,stderr=err,timeout=cfg['timeout_seconds'],check=False)
            meta['exit_code']=completed.returncode
            meta['status']='COMPLETE' if completed.returncode==0 else 'CLI_FAILED'
            meta.update(parse_events(d/'events.jsonl'))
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
        print(row['run_id'],meta['status'], 'valid:',meta['output_valid'])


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
    ap.add_argument('--limit',type=int,default=None)
    a=ap.parse_args();cfg=load()
    if a.command=='plan':create_plan(cfg,a.phase);return
    if a.command=='export':export(cfg,a.phase);return
    if a.phase=='mock':ap.error('Para executar o mock, use run --phase pilot --mock')
    if a.mock and a.phase!='pilot':ap.error('--mock é permitido apenas com --phase pilot')
    preflight(cfg,a.mock)
    rows=create_plan(cfg,'mock' if a.mock else a.phase)
    if a.limit is not None:rows=rows[:a.limit]
    for row in rows:run(cfg,row,a.mock)
    export(cfg,'mock' if a.mock else a.phase)

if __name__=='__main__':main()
