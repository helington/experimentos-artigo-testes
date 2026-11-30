"""Relatórios descritivos de cobertura funcional com um único juiz automático."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import statistics
import coverage_pipeline as pipeline


def report_single(args):
    if getattr(args, 'judge_a', None) or getattr(args, 'judge_b', None):
        raise ValueError('Use --judge sozinho ou --judge-a/--judge-b para o modo pareado.')
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.judge):
        raise ValueError('Nome de juiz inválido.')
    base = Path(args.out)
    manifest = json.loads((base / 'private_manifest.json').read_text())
    judge_dir = base / 'judges' / args.judge
    config = json.loads((judge_dir / 'config.json').read_text())
    if config.get('prompt_version') != manifest.get('prompt_version'):
        raise ValueError('Versão do juiz diverge da versão do manifesto.')
    if manifest.get('system_prompt_sha256') and config.get('system_prompt_sha256') != manifest['system_prompt_sha256']:
        raise ValueError('Hash do prompt do juiz diverge do manifesto.')
    config_hash = pipeline.sha_obj(config)
    suites, decisions, invalid = [], [], []
    groups = defaultdict(list)
    for info in manifest['jobs']:
        blind_id = info['blind_id']
        result_path = judge_dir / (blind_id + '.json')
        row = {**info, 'judge': args.judge, 'evaluation_status': 'MISSING',
               'integral_count': '', 'partial_count': '', 'not_covered_count': '',
               'indeterminate_count': '', 'coverage_pct': ''}
        evaluations = None
        if result_path.exists():
            try:
                result = json.loads(result_path.read_text())
                if (result.get('blind_id') != blind_id or result.get('input_hash') != info['input_hash']
                        or result.get('prompt_version') != manifest['prompt_version']
                        or result.get('config_hash') != config_hash):
                    raise ValueError('Metadados/hash da avaliação divergentes.')
                job = json.loads((base / 'prepared' / (blind_id + '.json')).read_text())
                if pipeline.sha_obj(job) != info['input_hash']:
                    raise ValueError('Hash da entrada preparada divergente.')
                evaluations = pipeline.validate_response(result['response'], job)['evaluations']
                if len(evaluations) != 8:
                    raise ValueError('Esperadas oito decisões por suíte.')
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
                evaluations = None
                row['evaluation_status'] = 'INVALID'
                invalid.append({'blind_id': blind_id, 'error': str(error)})
        if evaluations is not None:
            counts = Counter(e['classification'] for e in evaluations)
            row.update(evaluation_status='COMPLETE', integral_count=counts['INTEGRAL'],
                       partial_count=counts['PARCIAL'], not_covered_count=counts['NAO_COBERTO'],
                       indeterminate_count=counts['INDETERMINADO'],
                       coverage_pct=100 * counts['INTEGRAL'] / 8)
            for evaluation in evaluations:
                decisions.append({
                    **{k: info[k] for k in ('blind_id', 'scenario_id', 'codebase_condition', 'model_label', 'treatment', 'repetition')},
                    'judge': args.judge, 'behavior_id': evaluation['behavior_id'],
                    'classification': evaluation['classification'],
                    'evidence_test_ids': ';'.join(evaluation['evidence_test_ids']),
                    **{f'criteria_{k}': v for k, v in evaluation['criteria'].items()},
                    'missing_requirements': json.dumps(evaluation['missing_requirements'], ensure_ascii=False),
                    'justification': evaluation['justification'],
                })
        suites.append(row)
        groups[tuple(info[k] for k in ('scenario_id', 'codebase_condition', 'model_label', 'treatment'))].append(row)
    output = base / 'reports' / 'single' / args.judge
    output.mkdir(parents=True, exist_ok=True)
    decision_cols = ['blind_id', 'scenario_id', 'codebase_condition', 'model_label', 'treatment', 'repetition',
                     'judge', 'behavior_id', 'classification', 'evidence_test_ids',
                     *[f'criteria_{k}' for k in pipeline.CATEGORIES], 'missing_requirements', 'justification']
    pipeline.export_csv(output / 'decisoes.csv', decisions, decision_cols)
    pipeline.export_csv(output / 'cobertura_suites.csv', suites, list(suites[0]) if suites else ['blind_id', 'coverage_pct'])
    pipeline.export_csv(output / 'avaliacoes_invalidas.csv', invalid, ['blind_id', 'error'])
    grouped = []
    for key, rows in sorted(groups.items()):
        values = [r['coverage_pct'] for r in rows if r['evaluation_status'] == 'COMPLETE']
        grouped.append({
            **dict(zip(('scenario_id', 'codebase_condition', 'model_label', 'treatment'), key)),
            'judge': args.judge, 'n_planned': len(rows), 'n_evaluated': len(values),
            'group_complete': len(values) == len(rows),
            'mean_coverage_pct': round(statistics.mean(values), 3) if values else '',
            'sd_coverage_pct': round(statistics.stdev(values), 3) if len(values) > 1 else '',
            'min_coverage_pct': min(values) if values else '',
            'max_coverage_pct': max(values) if values else '',
        })
    pipeline.export_csv(output / 'cobertura_por_cenario.csv', grouped,
        ['scenario_id', 'codebase_condition', 'model_label', 'treatment', 'judge', 'n_planned',
         'n_evaluated', 'group_complete', 'mean_coverage_pct', 'sd_coverage_pct', 'min_coverage_pct', 'max_coverage_pct'])
    complete = [r for r in suites if r['evaluation_status'] == 'COMPLETE']
    stats = {
        'mode': 'single_judge', 'judge': args.judge, 'model': config.get('model'),
        'provider': config.get('provider'), 'prompt_version': manifest['prompt_version'],
        'suites_planned': len(suites), 'suites_evaluated': len(complete),
        'suites_missing': sum(r['evaluation_status'] == 'MISSING' for r in suites),
        'suites_invalid': len(invalid), 'decisions_evaluated': len(decisions),
        'classification_counts': dict(Counter(d['classification'] for d in decisions)),
        'mean_coverage_pct_evaluated_suites': round(statistics.mean(r['coverage_pct'] for r in complete), 3) if complete else None,
        'report_complete': len(complete) == len(suites),
        'warning': 'Estimativa descritiva de um único juiz automático, sem validação humana. '
                   'Cobertura = INTEGRAL/8; PARCIAL e INDETERMINADO são contados separadamente, sem crédito integral. '
                   'Ausências e avaliações inválidas não viram zero. Não há consenso, concordância ou kappa. '
                   'Grupos incompletos podem não representar o desenho balanceado; não concluir diferenças entre tratamentos antes de completar a coleta.',
    }
    pipeline.dump_json(output / 'resumo.json', stats)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    print('Resultados em', output)
