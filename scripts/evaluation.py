#!/usr/bin/env python3
"""Prepare blinded case reviews and aggregate the reconciled ratings."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import secrets
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / 'outputs/main'
LABELS = {
    'validade': ('valido', 'invalido', 'indeterminado'),
    'rastreavel': ('sim', 'nao'),
    'pressuposto': ('sem_pressuposto', 'plausivel_nao_especificado', 'inventado'),
    'redundante': ('sim', 'nao'),
}
RATING = ['comportamentos_verificados', *LABELS]
BLIND = ['caso_id', 'suite_id', 'cenario', 'objetivo', 'precondicoes',
         'entradas', 'passos', 'resultado_esperado']
REFERENCE = ['behavior_id', 'scenario_id', 'scenario_nome', 'requirement_id',
             'requirement_nome', 'requirement_descricao', 'comportamento_original',
             'condicoes_entradas', 'acao_resultado_esperado']


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def write_csv(path, fields, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def catalog_by_scenario(rows):
    catalog = defaultdict(set)
    seen = set()
    for row in rows:
        behavior = row['behavior_id'].strip()
        scenario = row['scenario_id'].strip()
        if not behavior or not scenario or behavior in seen:
            raise ValueError(f'Identificador ausente ou duplicado no catálogo: {behavior!r}')
        seen.add(behavior)
        catalog[scenario].add(behavior)
    return catalog


def spreadsheet_text(value):
    if value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def prepare(main, folder, catalog_path):
    if folder.exists():
        raise ValueError(f'A pasta {folder} já existe. Preserve as fichas e escolha outra pasta.')
    reference = read_csv(catalog_path)
    catalog = catalog_by_scenario(reference)
    plan = read_csv(main / 'plan.csv')
    if not plan:
        raise ValueError('Plano da coleta principal vazio.')
    suites = []
    cases = []
    run_ids = set()
    for planned in plan:
        run_id = planned['run_id']
        directory = main / 'runs' / run_id
        meta_file = directory / 'metadata.json'
        if run_id in run_ids or planned['phase'] != 'main':
            raise ValueError(f'Rodada inválida ou duplicada: {run_id}')
        run_ids.add(run_id)
        if not meta_file.is_file():
            raise ValueError(f'Coleta incompleta: faltam metadados de {run_id}.')
        meta = json.loads(meta_file.read_text(encoding='utf-8'))
        if any(str(meta.get(key)) != value for key, value in planned.items()):
            raise ValueError(f'Metadados divergentes do plano: {run_id}')
        scenario = planned['scenario_id']
        if not catalog.get(scenario):
            raise ValueError(f'Cenário sem comportamentos no catálogo: {scenario}')
        suite_id = 'S-' + secrets.token_hex(8)
        usable = meta['status'] == 'COMPLETE' and meta['output_valid'] is True
        suites.append({
            **planned, 'suite_id': suite_id, 'avaliavel': usable,
            **{key: meta.get(key, '') for key in (
                'status', 'prompt_version', 'elapsed_seconds', 'input_tokens', 'output_tokens')},
        })
        if not usable:
            continue
        final = json.loads((directory / 'final.json').read_text(encoding='utf-8'))
        if final['scenario_id'] != scenario or len(final['test_cases']) != meta['test_cases_count']:
            raise ValueError(f'Saída divergente dos metadados: {run_id}')
        for index, case in enumerate(final['test_cases'], 1):
            blind = dict(zip(BLIND[3:], map(spreadsheet_text, [
                case['objective'], case['preconditions'], case['inputs'],
                '\n'.join(case['steps']), case['expected_result'],
            ])))
            cases.append({
                'caso_id': 'C-' + secrets.token_hex(8), 'suite_id': suite_id, 'cenario': scenario,
                **blind, 'indice_original': index, 'id_original': case['test_id'],
            })

    secrets.SystemRandom().shuffle(cases)
    folder.mkdir(parents=True)
    private = folder / 'privado'
    private.mkdir(mode=0o700)
    snapshot = {'suites': suites, 'cases': cases,
                'catalog': {key: sorted(value) for key, value in catalog.items()}}
    (private / 'chave.json').write_text(json.dumps(snapshot, ensure_ascii=False, indent=2),
                                       encoding='utf-8')
    write_csv(folder / 'referencia.csv', REFERENCE, [
        {field: spreadsheet_text(row.get(field) or '') for field in REFERENCE}
        for row in reference
    ])
    for evaluator in ('a', 'b'):
        write_csv(folder / f'avaliador_{evaluator}.csv', BLIND + RATING + ['observacoes'],
                  [{key: row[key] for key in BLIND} for row in cases])
    print(f'Exportadas {len(cases)} fichas de casos de {len(suites)} rodadas em {folder}')


def ratings(path, cases, catalog):
    result = {}
    for row in read_csv(path):
        case_id = row['caso_id'].strip()
        if case_id not in cases or case_id in result:
            raise ValueError(f'{path.name}: ID desconhecido ou duplicado: {case_id}')
        for field, values in LABELS.items():
            if row[field].strip().lower() not in values:
                raise ValueError(f'{path.name}: {case_id}, {field} deve ser um de {values}')
        raw_ids = row[RATING[0]].strip().upper()
        ids = set(raw_ids.split(';')) if raw_ids else set()
        ids = {item.strip() for item in ids}
        if ids - set(catalog[cases[case_id]['cenario']]):
            raise ValueError(f'{path.name}: {case_id}, IDs fora do catálogo do cenário')
        rating = {field: row[field].strip().lower() for field in LABELS}
        if ids and (rating['validade'] != 'valido' or rating['rastreavel'] != 'sim'):
            raise ValueError(f'{path.name}: {case_id}, cobertura exige caso válido e rastreável')
        result[case_id] = {RATING[0]: ';'.join(sorted(ids)), **rating,
                           'observacoes': spreadsheet_text(row.get('observacoes', '').strip())}
    if cases.keys() - result.keys():
        raise ValueError(f'{path.name}: faltam {len(cases.keys() - result.keys())} avaliações.')
    return result


def agreement(left, right, field):
    size = len(left)
    if not size:
        return {'campo': field, 'casos': 0, 'acordo_pct': '', 'kappa': ''}
    counts_a = Counter(item[field] for item in left.values())
    counts_b = Counter(item[field] for item in right.values())
    observed = sum(left[key][field] == right[key][field] for key in left) / size
    expected = sum(n * counts_b[label] for label, n in counts_a.items()) / size**2
    return {'campo': field, 'casos': size, 'acordo_pct': round(100 * observed, 4),
            'kappa': round((observed - expected) / (1 - expected), 4) if expected < 1 else ''}


def reconcile(folder, left_path, right_path, consensus_path):
    snapshot = json.loads((folder / 'privado/chave.json').read_text(encoding='utf-8'))
    cases = {row['caso_id']: row for row in snapshot['cases']}
    catalog = snapshot['catalog']
    left = ratings(left_path, cases, catalog)
    right = ratings(right_path, cases, catalog)
    differences = {
        key: case for key, case in cases.items()
        if any(left[key][field] != right[key][field] for field in RATING)
    }
    consensus = ratings(consensus_path, differences, catalog) if consensus_path else {}
    report = folder / 'privado'
    write_csv(report / 'concordancia.csv', ['campo', 'casos', 'acordo_pct', 'kappa'],
              [agreement(left, right, field) for field in RATING])
    columns = [f'{field}_{side}' for side in ('a', 'b') for field in RATING + ['observacoes']]
    write_csv(folder / 'divergencias.csv', BLIND + columns, [
        {**{field: case[field] for field in BLIND},
         **{f'{field}_{side}': values[key][field]
            for side, values in (('a', left), ('b', right)) for field in RATING + ['observacoes']}}
        for key, case in differences.items()
    ])
    if differences and not consensus_path:
        template = folder / 'consenso.csv'
        if not template.exists():
            write_csv(template, BLIND + RATING + ['observacoes'],
                      [{field: case[field] for field in BLIND} for case in differences.values()])
        print(f'{len(differences)} divergências. Preencha consenso.csv e passe --consenso.')
        return
    final_ratings = {**left, **consensus}
    summarize(report, snapshot, cases, final_ratings, differences)


def summarize(report, snapshot, cases, final_ratings, differences):
    suites = {row['suite_id']: row for row in snapshot['suites']}
    by_suite = defaultdict(list)
    case_rows = []
    for key, case in cases.items():
        suite = suites[case['suite_id']]
        rating = final_ratings[key]
        by_suite[case['suite_id']].append(rating)
        case_rows.append({
            **{field: case[field] for field in BLIND},
            **{field: suite[field] for field in ('run_id', 'treatment', 'model_id', 'repetition')},
            'indice_original': case['indice_original'], 'id_original': case['id_original'],
            'origem_avaliacao': 'consenso' if key in differences else 'acordo',
            **rating,
        })
    write_csv(report / 'casos_teste.csv',
              BLIND + ['run_id', 'treatment', 'model_id', 'repetition', 'indice_original',
                       'id_original', 'origem_avaliacao'] + RATING + ['observacoes'], case_rows)

    def percent(numerator, denominator):
        return round(100 * numerator / denominator, 4) if denominator else ''

    suite_rows = []
    groups = defaultdict(list)
    for suite_id, suite in suites.items():
        judgments = by_suite[suite_id]
        covered = {item for row in judgments for item in row[RATING[0]].split(';') if item}
        total = len(snapshot['catalog'][suite['scenario_id']])
        usable = suite['avaliavel']
        row = {
            **suite, 'casos': len(judgments) if usable else '',
            'comportamentos_cobertos': len(covered) if usable else '',
            'comportamentos_referencia': total,
            'cobertura_pct': percent(len(covered), total) if usable else '',
            'validade_pct': percent(sum(r['validade'] == 'valido' for r in judgments), len(judgments)),
            'pressupostos_sem_suporte_pct': percent(
                sum(r['pressuposto'] != 'sem_pressuposto' for r in judgments), len(judgments)),
        }
        suite_rows.append(row)
        groups[tuple(row[field] for field in ('scenario_id', 'treatment', 'model_id'))].append(row)
    write_csv(report / 'metricas_por_suite.csv', list(suite_rows[0]), suite_rows)
    metrics = ['cobertura_pct', 'validade_pct', 'pressupostos_sem_suporte_pct',
               'casos', 'elapsed_seconds', 'input_tokens', 'output_tokens']
    summaries = []
    for (scenario, treatment, model), group in sorted(groups.items()):
        row = {'scenario_id': scenario, 'treatment': treatment, 'model_id': model,
               'rodadas': len(group), 'falhas': sum(not item['avaliavel'] for item in group)}
        for metric in metrics:
            values = [float(item[metric]) for item in group if item[metric] not in ('', None)]
            row[f'mediana_{metric}'] = median(values) if values else ''
        summaries.append(row)
    write_csv(report / 'resumo.csv', list(summaries[0]), summaries)
    print(f'Resultados apurados em {report}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export = commands.add_parser('exportar')
    export.add_argument('--catalogo', type=Path, required=True)
    export.add_argument('--saida', type=Path, default=ROOT / 'outputs/avaliacao')
    tally = commands.add_parser('apurar')
    tally.add_argument('--pasta', type=Path, default=ROOT / 'outputs/avaliacao')
    tally.add_argument('--a', type=Path)
    tally.add_argument('--b', type=Path)
    tally.add_argument('--consenso', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'exportar':
            prepare(MAIN, args.saida, args.catalogo)
        else:
            reconcile(args.pasta, args.a or args.pasta / 'avaliador_a.csv',
                      args.b or args.pasta / 'avaliador_b.csv', args.consenso)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'Erro: {error}\n')


if __name__ == '__main__':
    main()
