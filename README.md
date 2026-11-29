# Do Requisito ao Teste

Quais comportamentos os testes gerados por IA conseguem verificar quando os
requisitos vêm de uma entrevista? O que muda quando esses requisitos são
organizados ou acompanhados de critérios de aceite? É isso que o estudo compara.

Neste repositório ficam os scripts que rodam a coleta com dois modelos do Claude
(Opus 5.5 e Sonnet 5.5) pelo Claude Code CLI, guardam as respostas e preparam as
fichas para avaliação. A coleta reúne 150 rodadas: cinco cenários × três
tratamentos × dois modelos × cinco repetições. Em cada rodada, o modelo recebe
uma das três versões dos requisitos e trabalha a partir de um repositório Git
vazio, chamado C1. A condição C2 repete o mesmo desenho com uma codebase pronta,
que o modelo pode ler (veja [Condição C2](#condição-c2-codebase-pronta)).

> A primeira versão da pipeline usava o Codex CLI com `gpt-6.1-sol` e
> `gpt-6.1-terra`. A coleta foi reiniciada com os modelos do Claude. As rodadas
> e pilotos do Codex não entram na análise desta versão.

## Preparar a coleta após clonar

1. Na raiz do clone, confira se há Python 3.10 ou superior, Git e o Claude Code
   CLI (`claude`) no `PATH`. A pipeline foi validada com o Claude Code
   `2.1.330` (versão mínima exigida pelo Opus 5.5: 2.1.280) no macOS.
2. Receba pelo canal autorizado do grupo os arquivos `T1.md` (transcrição/
   elicitação bruta), `T2.md` (requisitos estruturados) e `T3.md` (requisitos
   com critérios de aceite Given–When–Then) e salve-os em `inputs/`. Confira os
   hashes em `docs/CHECKLIST_PILOTO.md`.
3. Autentique o Claude Code com a conta que vai executar a coleta
   (`claude auth status`). As chamadas usam a cota dessa conta. Os IDs dos
   modelos ficam em `configs/experiment.json` (`claude-opus-5-5` e
   `claude-sonnet-5-5`, esforço `high`).

```bash
mkdir -p inputs
git init --quiet workspaces/C1
claude --version
claude auth status
```

O C1 deve conter apenas `.git` e estar sem commits.

### Como cada rodada chama o Claude

Cada rodada abre uma sessão nova e descartável com `claude -p`, executada dentro
de C1:

- `--tools ""`: nenhuma ferramenta (sem leitura de arquivos, shell ou rede). Só
  resta o canal interno `StructuredOutput`, usado por `--json-schema`;
- `--json-schema schemas/output_schema.json`: a resposta é validada contra o schema;
- `--safe-mode`, `--strict-mcp-config` e `--disable-slash-commands`: sem
  CLAUDE.md, skills, plugins, hooks ou servidores MCP do usuário;
- `--system-prompt prompts/system_v1.0.0.txt`: substitui o prompt padrão de
  agente de código, então diretório, git status e memória não chegam ao modelo;
- `--no-session-persistence`: nada é salvo para retomar;
- `--output-format stream-json --verbose`: os eventos ficam em `events.jsonl`.

O prompt de usuário é o mesmo `prompts/base_v1.2.0.txt` da versão anterior. O
CLI ainda injeta um lembrete de contexto da conta, com e-mail e data, e
instruções gerenciadas pela organização, quando houver. Esse contexto é
constante entre rodadas e deve ser registrado como diferença inevitável. O
runner recusa a rodada (`MODEL_MISMATCH`) se o modelo efetivo diferir do planejado.

## Piloto e coleta principal em lotes

Antes da coleta principal, rode o piloto (C01 × 3 tratamentos × 2 modelos = 6
rodadas), revise as saídas e marque `preflight_approved: true` na configuração:

```bash
python3 scripts/experiment.py run --phase pilot
```

Depois, rode a coleta principal em lotes:

```bash
python3 scripts/experiment.py run --phase main --limit 20
python3 scripts/experiment.py run --phase main --limit 40
```

O limite é acumulado. O runner pula rodadas que já têm metadados. Se uma rodada
falhar por limite de uso ou erro do CLI (`CLI_FAILED`/`TIMEOUT`), repita com
`--retry-failed`: a tentativa falha é movida para
`outputs/<fase>/failed_attempts/`, sem ser apagada, e a rodada é refeita.
Rodadas com `VALIDATION_FAILED` ou `MODEL_MISMATCH` não são repetidas
automaticamente.

Cada geração fica em `outputs/main/runs/<run_id>/`, com prompt, tratamento,
comando, eventos, resposta (`final.json`) e metadados (tokens, custo estimado,
versão do CLI e modelo efetivo). `python3 scripts/experiment.py export --phase main`
regenera `outputs/main/geracoes.csv`.

## Condição C2: codebase pronta

Na C2, o modelo recebe a implementação completa do sistema, congelada num
commit, e pode lê-la. O desenho é o mesmo da C1: 150 rodadas, com cinco
cenários × três tratamentos × dois modelos × cinco repetições.

- **Codebase:** [task-schedule-MONO](https://github.com/LucasFernandesCS/task-schedule-MONO),
  no commit `aa7753da406eae12b125fa10e807b615d89e19cf`. É uma API em Node.js,
  Express, Prisma e PostgreSQL, com frontend em React. A codebase não é
  versionada aqui: `workspaces/` é ignorada pelo Git, e a configuração registra a
  URL e o commit em `codebase_sources` e `codebase_commits`.
- **Acesso do modelo:** só leitura, com `--tools "Read,Glob,Grep"`. Não há
  shell, edição nem rede. No modo `-p`, o CLI só permite ler o diretório de
  trabalho. Num teste de isolamento, as tentativas de ler o catálogo, os
  arquivos T e a raiz do repositório foram negadas.
- **Prompt:** `prompts/base_v1.2.0-c2.txt`. É o `base_v1.2.0.txt` com cinco
  trechos alterados: o objetivo, o bloco "SEM CODEBASE" (agora "COM CODEBASE") e
  as regras 1, 5 e 8, que passam a aceitar a codebase como fonte de regras e de
  contratos técnicos, somente para leitura. O resto é idêntico ao da C1.
- **Verificação antes de cada rodada:** o preflight exige que `workspaces/C2`
  esteja no commit congelado e sem nenhum arquivo alterado, novo ou ignorado.
- **Novos campos nos metadados:** `tool_calls` (ferramentas usadas, sem contar
  `StructuredOutput`) e `permission_denials` (acessos negados).
- **Configuração:** as diferenças da C2 ficam em `condition_overrides.C2`. A C2
  tem a própria aprovação (`preflight_approved`), registrada como `true` em
  28/11/2026, depois do piloto.

```bash
git clone https://github.com/LucasFernandesCS/task-schedule-MONO.git workspaces/C2
git -C workspaces/C2 checkout --quiet aa7753da406eae12b125fa10e807b615d89e19cf
python3 scripts/experiment.py run --phase pilot --condition C2
python3 scripts/experiment.py run --phase main --condition C2
```

Sem `--condition`, a pipeline roda a C1 exatamente como antes, com as mesmas
pastas e o mesmo plano. As saídas da C2 ficam em
`outputs/pilot-v1.2.0-c2-C2/` e `outputs/main-C2/`.

**Piloto da C2** (C01 × 3 tratamentos × 2 modelos, com 6 de 6 rodadas válidas):

- **Leitura:** todas as rodadas leram a codebase, com 14 a 19 chamadas de
  ferramenta, e nenhum acesso foi negado. Depois das rodadas, `workspaces/C2`
  continuava limpa.
- **Casos:** o Opus gerou 18 a 19 casos por rodada, e o Sonnet, 11 a 17. Entre
  91% e 95% dos casos saíram automatizáveis, e cada rodada gerou um arquivo
  Vitest que chama a API em `http://localhost:3000`. Na C1, nenhum caso saiu
  automatizável.
- **Tempo e custo:** o Opus levou 125 a 153 s e US$ 0,47 a 0,54 por rodada; o
  Sonnet, 64 a 89 s e US$ 0,18 a 0,21. Para as 150 rodadas, a estimativa é de
  4 a 5 horas e cerca de US$ 50 a 60 equivalentes em API.

**Coleta principal da C2** (28 e 29/11/2026): 150 de 150 rodadas `COMPLETE`,
com JSON válido e o modelo efetivo igual ao planejado. Nenhum acesso foi
negado, e `workspaces/C2` continuou limpa. Duas tentativas falharam e foram
refeitas com `--retry-failed`: uma com o Mac sem rede e outra no limite de uso
da assinatura. As duas ficam em `outputs/main-C2/failed_attempts/`.

| Modelo | Tratamento | Casos (mediana) | Automatizáveis | Arquivos Vitest | Leituras (mediana) |
|---|---|---|---|---|---|
| Opus | T1 | 20 | 92% | 28 | 20 |
| Opus | T2 | 20 | 93% | 27 | 19 |
| Opus | T3 | 18 | 95% | 29 | 18 |
| Sonnet | T1 | 16 | 89% | 26 | 18 |
| Sonnet | T2 | 17 | 91% | 25 | 18 |
| Sonnet | T3 | 14 | 94% | 26 | 20 |

A coleta somou cerca de 5,2 horas de execução e US$ 58 equivalentes em API.

**Pendente:**
- adaptar `scripts/evaluation.py`, que hoje lê só `outputs/main`, para incluir
  `outputs/main-C2`;
- montar o ambiente que executa as suítes contra a implementação de referência.

## Avaliação cega e apuração

Após concluir a coleta principal, use a versão conferida do catálogo de
comportamentos, com as colunas `behavior_id` e `scenario_id`. A exportação exige
metadados para todas as rodadas planejadas, inclusive as que falharam.

```bash
python3 scripts/evaluation.py exportar --catalogo ~/Downloads/catalogo_comportamentos.csv
```

Entregue `outputs/avaliacao/avaliador_a.csv` e `avaliador_b.csv` separadamente,
junto com `referencia.csv`. Esse arquivo traz a referência funcional sem as
colunas de presença em T1/T2/T3. Os avaliadores recebem os casos em
ordem aleatória e IDs neutros. O ID de suíte permite identificar redundâncias
dentro da mesma geração. A pasta `privado/` é de uso de quem coordena a análise.
A redação dos casos ainda pode dar pistas sobre o tratamento.

Preencha as colunas abaixo sem alterar os IDs. Preserve o formato CSV e os
cabeçalhos ao salvar.

| Coluna | Preenchimento |
|---|---|
| `validade` | `valido`, `invalido` ou `indeterminado`, conforme a expectativa frente à referência |
| `rastreavel` | `sim` ou `nao`, conforme seja possível relacionar o caso à referência funcional |
| `comportamentos_verificados` | IDs do cenário que o caso verifica corretamente, por exemplo `B01;B07`. Deixe em branco para casos sem verificação correta atribuível. |
| `pressuposto` | `sem_pressuposto`, `plausivel_nao_especificado` ou `inventado`. Faça o julgamento cego frente à referência funcional. |
| `redundante` | `sim` ou `nao`, olhando os casos da mesma suíte |
| `observacoes` | Justificativa e evidência, incluindo a razão de uma expectativa indeterminada |

O julgamento cego avalia a referência funcional. Determinar se uma expectativa
estava disponível no tratamento específico requer cruzar a rastreabilidade por
T1/T2/T3 depois de fechar os julgamentos.

```bash
python3 scripts/evaluation.py apurar
# Se houver divergências, preencha consenso.csv usando divergencias.csv.
python3 scripts/evaluation.py apurar --consenso outputs/avaliacao/consenso.csv
```

A apuração calcula acordo percentual e kappa de Cohen. Para os IDs
verificados, compara o conjunto completo atribuído ao caso. Kappa fica vazio
quando é indefinido. A versão final em `outputs/avaliacao/privado/` contém
`casos_teste.csv`, `metricas_por_suite.csv` e `resumo.csv` com as medianas
por cenário, tratamento e modelo. Um comportamento verificado conta uma vez
por suíte. Rodadas sem saída aproveitável entram na contagem de falhas, com
métricas semânticas em branco. Uma saída válida sem casos tem cobertura zero.
A avaliação de execução real dos testes depende da implementação de referência.


## Compartilhamento do projeto

O Git inclui o código, a documentação e o plano da coleta principal. Obtenha
`T1.md`, `T2.md` e `T3.md` pelo canal autorizado do grupo e salve-os em
`inputs/`. Confira os hashes do checklist antes de coletar. Recrie C1 com
`git init --quiet workspaces/C1`. Os logs e resultados ficam locais por padrão.
Preserve uma cópia deles no armazenamento do grupo, com acesso controlado.
