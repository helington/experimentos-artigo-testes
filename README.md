# Geração de casos de teste com a codebase crua (C1)

A fase principal do estudo cruza cinco cenários (C01 a C05), três representações dos requisitos, um repositório vazio e dois modelos, Sol e Terra,, com cinco repetições por combinação. São **150 gerações** em ordem pseudorrandômica determinada pelo `schedule_seed`.

Na definição da professora, C1 é um repositório Git vazio, inicializado sem commits e contendo apenas os metadados `.git`. O prompt v1.2.0 orienta a geração a partir do documento de requisitos e pede que as lacunas de automação sejam registradas. Este runner cobre planejamento, geração e coleta.

Os arquivos em `inputs/` vêm de *Testes - Entrevistas e Requisitos-2.pdf*. T1 contém a elicitação bruta, T2 os requisitos estruturados e T3 os requisitos com critérios de aceite. A seção de referência funcional fica fora dos três inputs. Cada geração recebe o documento inteiro do seu tratamento e pede testes somente para o cenário selecionado, identificado pelo mesmo código e título em todos os tratamentos.

## Preparação da coleta

1. Em `configs/experiment.json`, confira os IDs `gpt-6.1-sol` e `gpt-6.1-terra` em `models` antes da coleta. O caminho `codebase_paths.C1` já aponta para `workspaces/C1`, relativo à raiz da pipeline.
2. Se o workspace vazio ainda não existir em outra cópia da pipeline, inicialize-o com `git init --quiet workspaces/C1`. Use somente esse diretório como workspace do agente.
3. Confirme autenticação e versão do Codex CLI. Registre o estado vazio do repositório, os modelos efetivos, as flags e as permissões. O runner usa um perfil Codex que permite leitura de C1 e dos arquivos mínimos do sistema, desativa rede para comandos do agente e mantém a conexão do CLI com o serviço de inferência. Antes da coleta, valide o perfil na máquina que vai executar o piloto.
4. Revise `docs/CHECKLIST_PILOTO.md` e o preflight. O piloto está configurado para C01, com uma geração por combinação de tratamento e modelo. O cenário pode ser ajustado em `pilot_scenario` antes da coleta.

## Comandos

```bash
python3 scripts/experiment.py plan --phase main
python3 scripts/experiment.py run --phase pilot --mock
# Após o preflight
python3 scripts/experiment.py run --phase pilot
# Após revisar os resultados e fechar o protocolo
python3 scripts/experiment.py run --phase main
```

O runner grava o plano em `outputs/<fase>/plan.csv` e exporta os metadados em `outputs/<fase>/geracoes.csv`. Cada execução tem um diretório em `outputs/<fase>/runs/` com prompt, tratamento, saída original e metadados. Mock, piloto e coleta principal ficam em `outputs/mock-v1.2.0`, `outputs/pilot-v1.2.0` e `outputs/main`. O piloto anterior (v1.1.0) fica em `outputs/pilot`. Use apenas a coleta principal na análise.

Cada execução usa uma sessão nova. O runner mantém as falhas nos dados e pula execuções que já têm metadados. A validação da saída verifica a estrutura básica. Correção dos casos, cobertura, mutação e execução dos testes ficam para a avaliação.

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
