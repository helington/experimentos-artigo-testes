"""Mutation testing of generated HTTP/Vitest suites against a frozen reference implementation.

Standard library only. Runs locally, executes user-specified shell commands. Never run
untrusted generated tests on a host with sensitive access; use a disposable sandbox.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from collections import Counter, defaultdict

EXPECTED_COMMIT = 'aa7753da406eae12b125fa10e807b615d89e19cf'
VALID_STATES = {'KILLED','SURVIVED','INCONCLUSIVE','NOT_RUN'}

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def save_json(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.tmp')
    tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(p)
def safe_rel(s):
    if not isinstance(s,str) or not s or '\\' in s or '\x00' in s:raise ValueError('Caminho inseguro: '+repr(s))
    p=PurePosixPath(s)
    if p.is_absolute() or s.startswith('./') or '/./' in s or any(x in ('..','.') for x in p.parts):raise ValueError('Caminho inseguro: '+repr(s))
    if not re.fullmatch(r'[A-Za-z0-9_./@+\-]+',s):raise ValueError('Caminho proibido: '+repr(s))
    return Path(*p.parts)
def checked_dest(root,rel):
    p=(root/safe_rel(rel)).resolve(); base=root.resolve()
    if not p.is_relative_to(base):raise ValueError('Caminho fora do workspace: '+str(rel))
    return p

def load_rows(source,phase):
    loc=f'outputs/{phase}/geracoes.csv'
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as z: return list(csv.DictReader(io.StringIO(z.read(loc).decode('utf-8-sig'))))
    p=Path(source)/loc
    if not p.exists():p=Path(source)/phase/'geracoes.csv'
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def load_final(source,phase,run):
    loc=f'outputs/{phase}/runs/{run}/final.json'
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as z:return json.loads(z.read(loc))
    p=Path(source)/loc
    if not p.exists():p=Path(source)/phase/'runs'/run/'final.json'
    return json.loads(p.read_text(encoding='utf-8'))

def parse_mutants(path,scenario=None):
    raw=json.loads(Path(path).read_text(encoding='utf-8'))
    mutants=raw.get('mutants') if isinstance(raw,dict) else raw
    if not isinstance(mutants,list):raise ValueError('manifest precisa incluir lista mutants')
    seen=set(); selected=[]
    for x in mutants:
        for k in ('id','scenario_id','file','old','new'):
            if k not in x:raise ValueError(f'mutante sem {k}: {x}')
        if x['id'] in seen:raise ValueError('mutante duplicado '+x['id'])
        seen.add(x['id'])
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',x['id']):raise ValueError('id inseguro')
        if not re.fullmatch(r'C0[1-5]',x['scenario_id']):raise ValueError('scenario_id inválido')
        relative=safe_rel(x['file'])
        if any(part in ('.git','node_modules','tests','test','__tests__') for part in relative.parts):
            raise ValueError('Mutantes devem alterar a implementação, não testes/dependências: '+x['file'])
        if not isinstance(x['old'],str) or not x['old'] or not isinstance(x['new'],str) or x['old']==x['new']:
            raise ValueError('old/new inválidos: '+x['id'])
        if scenario is None or scenario==x['scenario_id']:selected.append(x)
    return selected

def check_mutants(repo,mutants):
    errors=[]
    for m in mutants:
        try:
            p=checked_dest(repo,m['file']);s=p.read_text(encoding='utf-8')
            count=s.count(m['old'])
            if count!=1:raise ValueError(f'old aparece {count} vezes (precisa 1)')
            if p.suffix not in ('.ts','.tsx','.js','.mjs','.cjs','.json'):
                raise ValueError('extensão não permitida')
        except (OSError,ValueError) as e:errors.append(f"{m['id']}: {e}")
    if errors:raise ValueError('Mutantes inválidos:\n'+'\n'.join(errors))

def git_commit(repo):
    r=subprocess.run(['git','-C',str(repo),'rev-parse','HEAD'],capture_output=True,text=True)
    if r.returncode:raise ValueError('A implementação precisa ser um checkout Git')
    return r.stdout.strip()

def command(args,work,env,timeout,logfile):
    start=time.monotonic()
    p=subprocess.Popen(args,shell=True,cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       text=True,errors='replace',start_new_session=True)
    try:
        out,_=p.communicate(timeout=timeout)
        status='PASS' if p.returncode==0 else 'FAIL';code=p.returncode
    except subprocess.TimeoutExpired:
        stop_server(p)
        status='TIMEOUT';code=None;out='Processo excedeu tempo limite; grupo de processos encerrado.'
    Path(logfile).parent.mkdir(parents=True,exist_ok=True)
    Path(logfile).write_text(out[-80000:],encoding='utf-8')
    return {'status':status,'returncode':code,'seconds':round(time.monotonic()-start,2),'log':str(logfile)}

def stop_server(proc):
    if proc is None:return
    if proc.poll() is None:
        try:os.killpg(proc.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            proc.wait()

def wait_ready(proc,url,timeout):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        if proc.poll() is not None:return False
        try:
            with urllib.request.urlopen(url,timeout=1) as r:return True
        except urllib.error.HTTPError:return True
        except Exception:time.sleep(.35)
    return False

def run_variant(work,server_cmd,test_cmd,env,server_timeout,test_timeout,logdir):
    logdir.mkdir(parents=True,exist_ok=True)
    serverlog=logdir/'server.log'
    proc=None
    with serverlog.open('w',encoding='utf-8') as log:
        try:
            proc=subprocess.Popen(server_cmd,shell=True,cwd=work,env=env,stdout=log,stderr=subprocess.STDOUT,
                                  start_new_session=True)
            if not wait_ready(proc,env['MUTATION_HEALTH_URL'],server_timeout):
                return {'status':'SERVER_FAILED','seconds':None,'log':str(serverlog)}
            result=command(test_cmd,work,env,test_timeout,logdir/'tests.log')
            return result
        finally:stop_server(proc)

def copy_workspace(repo,work):
    excludes={'.git','node_modules','outputs','coverage_results','.next','dist','build','.venv','__pycache__'}
    shutil.copytree(repo,work,ignore=lambda path,names:[n for n in names if n in excludes],symlinks=False)

def install_tests(work,final):
    files=final.get('automation_files') or []
    if not isinstance(files,list):raise ValueError('automation_files deve ser lista')
    targets=[]
    for a in files:
        if not isinstance(a,dict) or not isinstance(a.get('content'),str):raise ValueError('arquivo de automação inválido')
        rel=a['path'];p=checked_dest(work,rel)
        if p.exists():raise ValueError('arquivo de automação colide com código existente: '+rel)
        if p.suffix not in ('.ts','.tsx','.js','.mjs','.cjs'):raise ValueError('extensão de teste não permitida')
        targets.append((p,a['content']))
    for p,content in targets:p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content,encoding='utf-8')
    return [p for p,_ in targets]

def apply_mutant(work,m):
    p=checked_dest(work,m['file']);original=p.read_text(encoding='utf-8')
    if original.count(m['old'])!=1:raise ValueError('Mutação não unívoca '+m['id'])
    p.write_text(original.replace(m['old'],m['new'],1),encoding='utf-8')
    return p,original

def export_csv(path,rows,keys):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with open(path,'w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore');w.writeheader();w.writerows(rows)

def execute(args):
    repo=Path(args.repo).resolve();source=Path(args.source).resolve();out=Path(args.out).resolve()
    if not repo.is_dir():raise ValueError('Checkout de C2 não encontrado: '+str(repo))
    commit=git_commit(repo)
    if not args.allow_other_commit and commit!=args.expected_commit:
        raise ValueError(f'Commit divergente! atual={commit}, esperado={args.expected_commit}. Confira referência congelada.')
    mutants=parse_mutants(args.manifest,args.scenario)
    if not mutants:raise ValueError('Nenhum mutante para os cenários selecionados')
    check_mutants(repo,mutants)
    rows=load_rows(source,'main-C2')
    valid=[r for r in rows if r.get('status')=='COMPLETE' and r.get('output_valid','').lower()=='true'
           and (args.scenario is None or r['scenario_id']==args.scenario)]
    valid.sort(key=lambda x:x['run_id'])
    if args.limit is not None:valid=valid[:args.limit]
    print(f'Commit {commit}; {len(valid)} suítes; {len(mutants)} mutantes validados; dry-run={args.dry_run}',flush=True)
    config={'commit':commit,'mutants':mutants,'server_cmd':args.server_cmd,'test_cmd':args.test_cmd,
            'setup_cmd':args.setup_cmd,'port':args.port,'health_path':args.health_path,
            'server_timeout':args.server_timeout,'test_timeout':args.test_timeout}
    fingerprint=digest(config)
    if args.dry_run:return
    if not args.allow_execution:raise ValueError('Execução de código gerado requer --allow-execution (usar ambiente descartável)')
    out.mkdir(parents=True,exist_ok=True)
    meta=out/'mutation_config.json'
    if meta.exists() and json.loads(meta.read_text())['fingerprint']!=fingerprint:
        raise ValueError('Configuração de mutation alterada. Use outro --out para manter reprodutibilidade')
    save_json(meta,{'fingerprint':fingerprint,'config':config})
    # A workspace is created once, but remains isolated from the reference checkout.
    with tempfile.TemporaryDirectory(prefix='mutation_work_') as temp:
        work=Path(temp)/'app';copy_workspace(repo,work)
        env=os.environ.copy();env['PORT']=str(args.port);env['API_BASE_URL']=f'http://127.0.0.1:{args.port}'
        env['MUTATION_HEALTH_URL']=env['API_BASE_URL']+args.health_path
        if args.setup_cmd:
            setup=command(args.setup_cmd,work,env,args.setup_timeout,out/'logs'/'setup.log')
            if setup['status']!='PASS':raise ValueError('Setup falhou; verificar '+setup['log'])
        for i,r in enumerate(valid,1):
            run=r['run_id'];suite_mutants=[m for m in mutants if m['scenario_id']==r['scenario_id']]
            if not suite_mutants:continue
            f=out/'suites'/f'{run}.json'
            final=load_final(source,'main-C2',run)
            signature=digest({'final':final,'mutants':suite_mutants,'config':fingerprint})
            if f.exists():
                saved=json.loads(f.read_text())
                if saved.get('signature')!=signature:raise ValueError('Dados mudaram para '+run+'; use outro --out')
                if saved.get('complete'):print(f'[{i}/{len(valid)}] {run}: já concluída');continue
            files=[]
            try:
                files=install_tests(work,final)
                result={'run_id':run,'scenario_id':r['scenario_id'],'treatment':r['treatment'],
                        'model_label':r['model_label'],'repetition':r['repetition'],
                        'codebase_condition':'C2','signature':signature,'commit':commit,'baseline':None,'mutants':[],'complete':False}
                if not files:
                    result['baseline']={'status':'NO_AUTOMATION'};result['complete']=True;save_json(f,result);continue
                logdir=out/'logs'/run
                print(f'[{i}/{len(valid)}] {run}: baseline',flush=True)
                safe_files=' '.join(shlex.quote(str(p.relative_to(work))) for p in files)
                test_cmd=args.test_cmd.replace('{test_files}',safe_files)
                if '{test_files}' not in args.test_cmd:
                    print('  AVISO: comando de testes não usa {test_files}; pode executar testes de outras suítes.',flush=True)
                baseline=run_variant(work,args.server_cmd,test_cmd,env,args.server_timeout,args.test_timeout,logdir/'baseline')
                result['baseline']=baseline
                if baseline['status']!='PASS':
                    result['complete']=True;save_json(f,result);continue
                for m in suite_mutants:
                    print('  mutant',m['id'],flush=True)
                    path,original=apply_mutant(work,m)
                    try:
                        x=run_variant(work,args.server_cmd,test_cmd,env,args.server_timeout,args.test_timeout,logdir/m['id'])
                    finally:path.write_text(original,encoding='utf-8')
                    state={'PASS':'SURVIVED','FAIL':'KILLED','TIMEOUT':'INCONCLUSIVE',
                           'SERVER_FAILED':'INCONCLUSIVE'}.get(x['status'],'INCONCLUSIVE')
                    result['mutants'].append({'mutant_id':m['id'],'state':state,**x})
                    save_json(f,result)
                result['complete']=True;save_json(f,result)
            except Exception as e:
                save_json(out/'errors'/f'{run}.json',{'run_id':run,'error':str(e),'signature':signature})
                print('  ERRO:',e,flush=True)
                if args.fail_fast:raise
            finally:
                for p in files:
                    try:p.unlink(missing_ok=True)
                    except OSError:pass
    print('Concluído. Gere relatórios com mutation-report.',flush=True)

def report(args):
    out=Path(args.out);rows=[];details=[]
    for p in sorted((out/'suites').glob('*.json')):
        d=json.loads(p.read_text());ms=d.get('mutants',[]);counts=Counter(x['state'] for x in ms)
        eligible=counts['KILLED']+counts['SURVIVED']
        complete=d.get('complete') and d.get('baseline',{}).get('status')=='PASS' and not counts['INCONCLUSIVE']
        score=round(100*counts['KILLED']/eligible,3) if complete and eligible else ''
        row={k:d.get(k,'') for k in ('run_id','scenario_id','treatment','model_label','repetition','codebase_condition')}
        row.update({'baseline_status':d.get('baseline',{}).get('status',''),
                    'mutants_killed':counts['KILLED'],'mutants_survived':counts['SURVIVED'],
                    'mutants_inconclusive':counts['INCONCLUSIVE'],'mutants_attempted':len(ms),
                    'mutation_score_pct':score,'score_status':('COMPLETE' if complete and eligible else 'NOT_ESTIMABLE')})
        rows.append(row)
        for m in ms:details.append({'run_id':d['run_id'],'scenario_id':d['scenario_id'],
                                   'mutant_id':m['mutant_id'],'state':m['state'],'seconds':m.get('seconds',''),
                                   'test_log':m.get('log','')})
    keys=['run_id','scenario_id','treatment','model_label','repetition','codebase_condition',
          'baseline_status','mutants_killed','mutants_survived','mutants_inconclusive','mutants_attempted',
          'mutation_score_pct','score_status']
    export_csv(out/'reports'/'mutation_suites.csv',rows,keys)
    export_csv(out/'reports'/'mutation_details.csv',details,['run_id','scenario_id','mutant_id','state','seconds','test_log'])
    grouped=defaultdict(list)
    for x in rows:
        if isinstance(x['mutation_score_pct'],(int,float)):
            grouped[(x['scenario_id'],x['treatment'],x['model_label'])].append(float(x['mutation_score_pct']))
    gr=[{'scenario_id':key[0],'treatment':key[1],'model_label':key[2],
         'n_valid_suites':len(v),'mean_mutation_score_pct':round(sum(v)/len(v),3)} for key,v in sorted(grouped.items())]
    export_csv(out/'reports'/'mutation_by_scenario.csv',gr,
               ['scenario_id','treatment','model_label','n_valid_suites','mean_mutation_score_pct'])
    save_json(out/'reports'/'mutation_summary.json',{'n_suites':len(rows),'n_score_estimable':sum(x['score_status']=='COMPLETE' for x in rows),
        'n_baseline_pass':sum(x['baseline_status']=='PASS' for x in rows),
        'note':'Scores condicionais ao conjunto fixo de mutantes não equivalentes e à execução de baseline bem-sucedida. Mutantes equivalentes exigem revisão manual.'})
    print('Gerados: mutation_suites.csv, mutation_details.csv, mutation_by_scenario.csv, mutation_summary.json')

def generate(args):
    repo=Path(args.repo).resolve();files=args.file
    replacements=[('===','!==','strict_eq_to_ne'),('!==','===','strict_ne_to_eq'),
                  ('>=','>','ge_to_gt'),('<=','<','le_to_lt'),('>','>=','gt_to_ge'),('<','<=','lt_to_le'),
                  ('true','false','true_to_false'),('false','true','false_to_true')]
    candidates=[]
    for file in files:
        p=checked_dest(repo,file);s=p.read_text(encoding='utf-8');lines=s.splitlines(keepends=True)
        offset=0
        for ln,line in enumerate(lines,1):
            # Suggestion only: avoid comments/imports and strings where possible; MANUAL REVIEW REQUIRED.
            if not line.strip() or line.lstrip().startswith(('//','*','import ','export type ')):
                offset+=len(line);continue
            for token,swap,label in replacements:
                pattern=rf'(?<![=!<>]){re.escape(token)}(?![=])' if token in ('>','<') else rf'(?<![=]){re.escape(token)}(?![=])'
                for match in re.finditer(pattern,line):
                    left=line[:match.start()];right=line[match.end():]
                    old=line.rstrip('\r\n')
                    new=left+swap+right.rstrip('\r\n')
                    if old==new or s.count(old)!=1:continue
                    candidates.append({'id':f'{args.scenario}_{len(candidates)+1:04d}',
                       'scenario_id':args.scenario,'file':file,'old':old,'new':new,
                       'operator':label,'line_hint':ln,'review_status':'PENDING'})
                    if len(candidates)>=args.limit:break
                if len(candidates)>=args.limit:break
            offset+=len(line)
            if len(candidates)>=args.limit:break
        if len(candidates)>=args.limit:break
    save_json(args.out,{'note':'Candidatos NÃO validados. Revise semântica, exclusividade, compilação e equivalência antes de rodar.','mutants':candidates})
    print(f'{len(candidates)} candidatos gerados em {args.out}. Revisão manual obrigatória.')

def add_parser(sub):
    g=sub.add_parser('mutation-generate',help='Sugerir mutantes TypeScript/JS para revisão manual')
    g.add_argument('--repo',required=True);g.add_argument('--scenario',required=True,choices=[f'C{i:02}' for i in range(1,6)])
    g.add_argument('--file',action='append',required=True,help='Arquivo relativo à raiz da implementação; repetir')
    g.add_argument('--out',required=True);g.add_argument('--limit',type=int,default=20);g.set_defaults(func=generate)
    p=sub.add_parser('mutation',help='Executar baseline e mutantes em servidor HTTP isolado')
    p.add_argument('--source',required=True,help='outputs(2).zip ou diretório contendo outputs')
    p.add_argument('--repo',required=True,help='Checkout Git da implementação C2 congelada')
    p.add_argument('--manifest',required=True,help='Manifesto JSON revisado de mutantes')
    p.add_argument('--out',default='coverage_results/mutation')
    p.add_argument('--scenario',choices=[f'C{i:02}' for i in range(1,6)])
    p.add_argument('--limit',type=int);p.add_argument('--dry-run',action='store_true');p.add_argument('--allow-execution',action='store_true')
    p.add_argument('--expected-commit',default=EXPECTED_COMMIT);p.add_argument('--allow-other-commit',action='store_true')
    p.add_argument('--server-cmd',required=True,help='Comando que inicia API a partir do workspace')
    p.add_argument('--test-cmd',default='npx vitest run {test_files}',help='Comando de teste; {test_files} expande para arquivos desta suíte')
    p.add_argument('--setup-cmd',default='npm ci',help='Executado uma vez no workspace antes de testar')
    p.add_argument('--setup-timeout',type=int,default=600)
    p.add_argument('--server-timeout',type=int,default=30);p.add_argument('--test-timeout',type=int,default=120)
    p.add_argument('--port',type=int,default=38765);p.add_argument('--health-path',default='/health')
    p.add_argument('--fail-fast',action='store_true');p.set_defaults(func=execute)
    r=sub.add_parser('mutation-report',help='Exportar resultados de mutation testing')
    r.add_argument('--out',default='coverage_results/mutation');r.set_defaults(func=report)
