"""Adaptadores locais de juízes por assinatura. Sem chamadas diretas de API."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

ADAPTER_VERSION = 'subscription-cli-v3'
API_ENV = ('OPENAI_API_KEY', 'CODEX_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY',
           'GOOGLE_GENAI_USE_VERTEXAI', 'GOOGLE_GENAI_USE_GCA', 'GOOGLE_GEMINI_BASE_URL',
           'OPENAI_BASE_URL', 'OPENAI_API_BASE', 'GEMINI_BASE_URL',
           'AGY_ADC_AUTH', 'GOOGLE_APPLICATION_CREDENTIALS', 'AGY_API_KEY',
           'AGY_GEMINI_API_KEY')


def response_schema():
    criteria = {'type': 'object', 'additionalProperties': False,
                'properties': {k: {'type': 'string', 'enum': ['VERIFICADO', 'INCOMPLETO', 'NAO_VERIFICADO', 'INDETERMINADO']}
                               for k in ('preconditions', 'inputs', 'actions', 'expected_results')}}
    criteria['required'] = list(criteria['properties'])
    props = {
        'behavior_id': {'type': 'string'},
        'classification': {'type': 'string', 'enum': ['INTEGRAL', 'PARCIAL', 'NAO_COBERTO', 'INDETERMINADO']},
        'evidence_test_ids': {'type': 'array', 'items': {'type': 'string'}},
        'criteria': criteria,
        'missing_requirements': {'type': 'array', 'items': {'type': 'string'}},
        'justification': {'type': 'string'},
    }
    return {'type': 'object', 'additionalProperties': False, 'required': ['evaluations'],
            'properties': {'evaluations': {'type': 'array', 'minItems': 8, 'maxItems': 8,
                           'items': {'type': 'object', 'additionalProperties': False,
                                     'required': list(props), 'properties': props}}}}


def subscription_env():
    env = dict(os.environ)
    for key in API_ENV:
        env.pop(key, None)
    env['NO_COLOR'] = '1'
    return env


def run(command, cwd, env, timeout, prompt=None):
    proc = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)
    try:
        stdout, stderr = proc.communicate(prompt, timeout=timeout)
    except BaseException:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.communicate(timeout=5)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            proc.communicate()
        raise
    if proc.returncode:
        # Não salvar ambientes ou credenciais. As mensagens do CLI são diagnósticos.
        raise ValueError(f'CLI encerrou com código {proc.returncode}: {(stderr or stdout)[-3000:]}')
    return stdout, stderr


def preflight(provider, args):
    if provider == 'gemini-cli':
        raise ValueError('Gemini CLI não aceita mais contas individuais. Use --provider antigravity-cli com agy.')
    binary = shutil.which(args.cli_bin or ('codex' if provider == 'codex-cli' else 'agy'))
    if not binary:
        raise ValueError('CLI não encontrado. Instale/autentique o CLI ou informe --cli-bin.')
    binary = str(Path(binary).resolve())
    env = subscription_env()
    with tempfile.TemporaryDirectory(prefix='judge-preflight-') as work:
        version, _ = run([binary, '--version'], work, env, 60)
        if provider == 'codex-cli':
            out, err = run([binary, 'login', 'status'], work, env, 30)
            if 'chatgpt' not in (out + err).lower():
                raise ValueError('Use codex login com ChatGPT; autenticação por API não é aceita neste adaptador.')
        else:
            # O login precisa ser concluído interativamente em agy antes do piloto.
            # Não acessar nem copiar credenciais do keyring.
            pass
    return {'adapter_version': 'antigravity-subscription-v2' if provider == 'antigravity-cli' else ADAPTER_VERSION, 'binary': binary,
            'cli_version': version.strip(), 'auth': 'subscription-login',
            'effort': args.cli_effort if provider == 'codex-cli' else 'cli-default',
            'isolation': 'temporary-cwd-strict-deny-tools-v1' if provider == 'antigravity-cli' else 'temporary-cwd-tools-disabled-v1'}


def call(provider, model, content, system_prompt, args):
    if provider == 'antigravity-cli':
        return call_antigravity(model, content, system_prompt, args)
    meta = args.cli_metadata
    env = subscription_env()
    with tempfile.TemporaryDirectory(prefix='blind-judge-') as work:
        root = Path(work)
        if provider == 'codex-cli':
            output = root / 'answer.json'
            schema_path = root / 'schema.json'
            schema_path.write_text(json.dumps(response_schema()))
            command = [meta['binary'], '-a', 'never', 'exec', '--ignore-user-config',
                       '--ignore-rules', '--ephemeral', '--skip-git-repo-check',
                       '--sandbox', 'read-only', '--json', '--model', model,
                       '--disable', 'shell_tool', '--disable', 'unified_exec',
                       '--disable', 'apps', '--disable', 'skill_search',
                       '-c', 'web_search="disabled"',
                       '-c', 'model_reasoning_effort=' + json.dumps(args.cli_effort),
                       '-c', 'developer_instructions=' + json.dumps(system_prompt),
                       '--output-schema', str(schema_path), '-o', str(output), '-']
            stdout, _ = run(command, work, env, args.timeout, content)
            if getattr(args, 'cli_trace', None):
                Path(args.cli_trace).parent.mkdir(parents=True, exist_ok=True)
                Path(args.cli_trace).write_text(stdout)
            events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
            for event in events:
                item = event.get('item', {})
                if item.get('type') not in (None, 'agent_message', 'reasoning'):
                    raise ValueError('Codex produziu evento não permitido: ' + str(item.get('type')))
                if event.get('type') in ('turn.failed', 'error'):
                    raise ValueError('Falha registrada nos eventos do Codex.')
            raw = output.read_text()
            usage = next((e.get('usage', {}) for e in reversed(events) if e.get('type') == 'turn.completed'), {})
            return raw, {'tokens': usage, 'cli': meta, 'tool_calls': 0,
                         'requested_model': model, 'effective_model': None}
        # Configuração local impõe OAuth e não altera os arquivos pessoais do usuário.
        settings = {
            'security': {'auth': {'selectedType': 'oauth-personal', 'enforcedType': 'oauth-personal'}},
            'tools': {'core': []}, 'mcpServers': {},
            'admin': {'mcp': {'enabled': False}, 'extensions': {'enabled': False}, 'skills': {'enabled': False}},
            'hooksConfig': {'enabled': False}, 'skills': {'enabled': False},
            'context': {'fileName': '__NO_EVALUATION_CONTEXT__.md'},
        }
        settings_path = root / 'settings.json'
        settings_path.write_text(json.dumps(settings))
        env['GEMINI_CLI_SYSTEM_SETTINGS_PATH'] = str(settings_path)
        policy = root / 'deny-tools.toml'
        policy.write_text('[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 999\n')
        system_file = root / 'judge-system.txt'
        system_file.write_text(system_prompt + '\nSchema de saída obrigatório:\n' + json.dumps(response_schema()))
        env['GEMINI_SYSTEM_MD'] = str(system_file)
        command = [meta['binary'], '--model', model, '--output-format', 'stream-json',
                   '--extensions', 'none', '--policy', str(policy),
                   '--prompt', 'Avalie a suíte recebida na entrada padrão conforme as instruções do sistema.']
        stdout, _ = run(command, work, env, args.timeout, content)
        if getattr(args, 'cli_trace', None):
            Path(args.cli_trace).parent.mkdir(parents=True, exist_ok=True)
            Path(args.cli_trace).write_text(stdout)
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        if any(e.get('type') in ('tool_use', 'tool_result', 'error') for e in events):
            raise ValueError('Gemini registrou ferramenta ou erro; avaliação rejeitada.')
        init = next((e for e in events if e.get('type') == 'init'), {})
        actual_model = init.get('model')
        if actual_model != model:
            raise ValueError(f'Modelo efetivo Gemini divergiu: solicitado {model}, recebido {actual_model}.')
        result = next((e for e in reversed(events) if e.get('type') == 'result'), {})
        if result.get('status') not in ('success',):
            raise ValueError('Gemini não informou conclusão bem-sucedida.')
        raw = ''.join(e.get('content', '') for e in events if e.get('type') == 'message' and e.get('role') == 'assistant')
        return raw, {'tokens': result.get('stats', {}), 'cli': meta,
                     'tool_calls': 0, 'requested_model': model, 'effective_model': actual_model}


def call_antigravity(model, content, system_prompt, args):
    meta = args.cli_metadata
    env = subscription_env()
    with tempfile.TemporaryDirectory(prefix='blind-agy-judge-') as work:
        root = Path(work)
        schema = root / 'schema.json'
        schema.write_text(json.dumps(response_schema()))
        settings = {
            'toolPermission': 'strict', 'allowNonWorkspaceAccess': False,
            'useG1Credits': False,
            'permissions': {'deny': ['command(*)', 'read_file(*)', 'write_file(*)',
                                     'read_url(*)', 'execute_url(*)', 'mcp(*)']},
        }
        command = [meta['binary'], '--model', model, '--mode', 'plan',
                   '--disable-slash-commands', '--output-format', 'stream-json',
                   '--json-schema', str(schema), '--settings', json.dumps(settings),
                   '--print-timeout', f'{args.timeout}s',
                   '-p', system_prompt + '\nNão use ferramentas, arquivos, rede ou outros agentes. Todos os dados estão nesta mensagem.\nDADOS DA SUÍTE:\n' + content]
        stdout, _ = run(command, work, env, args.timeout)
        if getattr(args, 'cli_trace', None):
            Path(args.cli_trace).parent.mkdir(parents=True, exist_ok=True)
            Path(args.cli_trace).write_text(stdout)
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        for event in events:
            step = event.get('step_update', {})
            if step.get('step_type') == 'tool' or step.get('tool_info') or step.get('subagent_info'):
                raise ValueError('Antigravity registrou ferramenta/subagente; avaliação rejeitada.')
        init = next((e.get('init', {}) for e in events if e.get('event') == 'init'), {})
        if init.get('model') != model:
            raise ValueError('Antigravity não confirmou o modelo solicitado no evento inicial.')
        result = next((e.get('result', {}) for e in reversed(events) if e.get('event') == 'result'), {})
        if result.get('status') != 'SUCCESS':
            raise ValueError('Antigravity não concluiu a avaliação: ' + str(result.get('error', 'sem resultado'))[:2000])
        raw = json.dumps(result['structured_output'], ensure_ascii=False) if 'structured_output' in result else result.get('response', '')
        return raw, {'tokens': result.get('usage', {}), 'cli': meta, 'tool_calls': 0,
                     'requested_model': model, 'effective_model': init.get('model')}
