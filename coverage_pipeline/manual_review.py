"""Avaliação por interfaces web, sem chamadas de API ou automação do navegador."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import re
import coverage_pipeline as pipeline


def manifest_at(out):
    manifest = json.loads((out / 'private_manifest.json').read_text())
    if manifest['prompt_version'] != pipeline.PROMPT_VERSION:
        raise ValueError('Versão do prompt mudou; prepare novamente as entradas.')
    return manifest


def export(args):
    out = Path(args.out)
    manifest = manifest_at(out)
    jobs = list(manifest['jobs'])
    random.Random(20261129).shuffle(jobs)
    if args.limit is not None:
        if args.limit < 1:
            raise ValueError('--limit deve ser positivo.')
        jobs = jobs[:args.limit]
    dest = out / 'manual' / 'packages'
    dest.mkdir(parents=True, exist_ok=True)
    for info in jobs:
        job = json.loads((out / 'prepared' / (info['blind_id'] + '.json')).read_text())
        if pipeline.sha_obj(job) != info['input_hash']:
            raise ValueError('Entrada preparada foi alterada: ' + info['blind_id'])
        content = json.dumps({
            'scenario_id': job['scenario_id'], 'behaviors': job['catalog'],
            'test_cases': job['test_cases'],
        }, ensure_ascii=False, indent=2)
        prompt = (
            'Avalie somente a suíte deste arquivo, sem consultar outras conversas ou fontes externas.\n\n'
            + pipeline.SYSTEM_PROMPT
            + '\nNa raiz do JSON de resposta, inclua também os campos de identificação abaixo, '
            'copiados exatamente. Eles servem apenas para associar a resposta à entrada:\n'
            + json.dumps({'blind_id': info['blind_id'], 'input_hash': info['input_hash']}, ensure_ascii=False)
            + '\n\nDADOS PARA AVALIAÇÃO:\n' + content + '\n'
        )
        package = dest / (info['blind_id'] + '.txt')
        metadata = dest / (info['blind_id'] + '.meta.json')
        record = {'blind_id': info['blind_id'], 'input_hash': info['input_hash'],
                  'prompt_hash': pipeline.sha_bytes(prompt.encode()), 'prompt_version': pipeline.PROMPT_VERSION}
        if metadata.exists() and json.loads(metadata.read_text()) != record:
            raise ValueError('Pacote existente divergente. Use nova pasta --out.')
        package.write_text(prompt, encoding='utf-8')
        pipeline.dump_json(metadata, record)
    print(f'{len(jobs)} pacotes em {dest}. Envie somente os arquivos .txt, um por conversa, aos dois juízes.')


def import_response(args):
    timestamp = datetime.fromisoformat(args.evaluated_at.replace('Z', '+00:00'))
    if timestamp.tzinfo is None:
        raise ValueError('--evaluated-at precisa incluir o fuso horário.')
    out = Path(args.out)
    manifest = manifest_at(out)
    text = Path(args.response).read_text(encoding='utf-8-sig').strip()
    # Aceitar apenas um bloco JSON completo; não tentar reparar avaliações.
    if text.startswith('```'):
        match = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n```', text, re.S)
        if not match:
            raise ValueError('Resposta deve conter somente JSON ou um único bloco JSON.')
        text = match.group(1)
    response = json.loads(text)
    blind_id = response.get('blind_id')
    info = next((j for j in manifest['jobs'] if j['blind_id'] == blind_id), None)
    if info is None:
        raise ValueError('blind_id não pertence ao manifesto.')
    if response.get('input_hash') != info['input_hash']:
        raise ValueError('Resposta pertence a outra versão da entrada.')
    package = out / 'manual' / 'packages' / (blind_id + '.txt')
    metadata = json.loads(package.with_suffix('.meta.json').read_text())
    if metadata['input_hash'] != info['input_hash'] or metadata['prompt_hash'] != pipeline.sha_bytes(package.read_bytes()):
        raise ValueError('Pacote foi alterado; não importar.')
    job = json.loads((out / 'prepared' / (blind_id + '.json')).read_text())
    if pipeline.sha_obj(job) != info['input_hash']:
        raise ValueError('Entrada preparada foi alterada.')
    validated = pipeline.validate_response(response, job)
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.judge):
        raise ValueError('Nome de juiz inválido.')
    config = {'provider': 'manual-' + args.platform, 'model': args.model,
              'mode': args.mode, 'prompt_version': pipeline.PROMPT_VERSION,
              'collection': 'manual-web-v1'}
    dest = out / 'judges' / args.judge
    configfile = dest / 'config.json'
    if configfile.exists() and json.loads(configfile.read_text()) != config:
        raise ValueError('Configuração do juiz mudou. Use outro --judge; não misture API e web.')
    target = dest / (blind_id + '.json')
    if target.exists():
        raise ValueError('Já há avaliação para esta suíte e juiz; arquivo preservado.')
    pipeline.dump_json(configfile, config)
    pipeline.dump_json(target, {
        'blind_id': blind_id, 'input_hash': info['input_hash'],
        'config_hash': pipeline.sha_obj(config), 'model': args.model,
        'provider': config['provider'], 'prompt_version': pipeline.PROMPT_VERSION,
        'prompt_hash': metadata['prompt_hash'],
        'imported_at': datetime.now(timezone.utc).isoformat(),
        'evaluated_at': args.evaluated_at, 'session_reference': args.session_reference,
        'raw_response_hash': pipeline.sha_bytes(text.encode()), 'usage': {},
        'response': validated,
    })
    print(f'Importada avaliação de {blind_id} por {args.judge}.')


def add_parser(sub):
    p = sub.add_parser('export-manual', help='Exportar pacotes cegos para ChatGPT/Gemini web')
    p.add_argument('--out', default='coverage_results')
    p.add_argument('--limit', type=int)
    p.set_defaults(func=export)
    p = sub.add_parser('import-manual', help='Validar e importar uma resposta JSON da interface web')
    p.add_argument('--out', default='coverage_results')
    p.add_argument('--judge', required=True)
    p.add_argument('--platform', choices=['chatgpt', 'gemini'], required=True)
    p.add_argument('--model', required=True, help='Nome exato exibido no seletor da interface')
    p.add_argument('--mode', required=True, help='Modo utilizado, conforme interface')
    p.add_argument('--response', required=True)
    p.add_argument('--evaluated-at', required=True, help='Data/hora da avaliação com fuso, ISO 8601')
    p.add_argument('--session-reference', default='', help='Referência privada opcional da conversa')
    p.set_defaults(func=import_response)
