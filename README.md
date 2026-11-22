# Do Requisito ao Teste

Quais comportamentos os testes gerados por IA conseguem verificar quando os
requisitos vêm de uma entrevista? O que muda quando esses requisitos são
organizados ou acompanhados de critérios de aceite? É isso que o estudo compara.

Neste repositório ficam os scripts que rodam a coleta com Sol e Terra, guardam
as respostas e preparam as fichas para avaliação. A coleta reúne 150 rodadas
nos mesmos cinco cenários. Em cada rodada, o modelo recebe uma das três versões
dos requisitos e trabalha a partir de um repositório Git vazio, chamado C1.

## Preparar a coleta após clonar

1. Na raiz do clone, confira se há Python 3.10 ou superior, Git e Codex CLI no
   `PATH`. O piloto foi validado no macOS com o Codex CLI `0.171.0`.
2. Receba pelo canal autorizado do grupo os arquivos originais `T1.md`,
   `T2.md` e `T3.md` e salve-os em `inputs/`. Receba também a pasta
   `outputs/main/runs/` com as rodadas já concluídas e restaure-a no mesmo
   caminho. O CSV de resumo sozinho não permite retomar a coleta.
3. Autentique o Codex CLI com a conta que vai executar a coleta. As chamadas
   usam a franquia dessa conta ou do workspace associado. Confirme que ela tem
   acesso a `gpt-6.1-sol` e `gpt-6.1-terra`, mantenha os IDs da configuração
   e valide o perfil de isolamento na máquina da coleta.

```bash
mkdir -p inputs
git init --quiet workspaces/C1
git -C workspaces/C1 status --short --branch
codex --version
codex login status
# Se ainda não estiver autenticado
codex login
```

O C1 deve conter apenas `.git` e estar sem commits. Confira em
`docs/CHECKLIST_PILOTO.md` os hashes dos arquivos recebidos e do protocolo
congelado. O piloto v1.2.0 já foi aprovado para geração. O perfil do runner
permite ler C1 e os arquivos mínimos do sistema e do CLI, com rede bloqueada
para os comandos do agente. O CLI precisa de conexão com o serviço de inferência.

## Continuar a coleta principal em lotes

As primeiras 10 posições do plano já foram registradas. Com as pastas dessas
rodadas restauradas, confira o resumo e execute até a posição 20:

```bash
python3 scripts/experiment.py export --phase main
python3 scripts/experiment.py run --phase main --limit 20
```

Antes de executar o segundo comando, confira que `outputs/main/geracoes.csv`
lista as 10 rodadas recebidas. Com elas presentes, `--limit 20` gera as posições
11 a 20. O limite é acumulado. Use `--limit 30`, `--limit 40` e assim por diante,
conferindo o saldo do Codex e o CSV entre lotes. Se interromper um lote, repita
o mesmo limite. O runner pula rodadas com metadados, inclusive falhas. Se uma
rodada falhar por limite de uso, preserve os logs e combine com o grupo como
registrar a falha antes de continuar.

Cada geração fica em `outputs/main/runs/<run_id>/`, com prompt, tratamento,
resposta original, logs e metadados. Guarde os diretórios completos para
retomar a coleta em outra máquina e para a avaliação. Use apenas a coleta
principal na análise. Os pilotos estão em `outputs/pilot` e
`outputs/pilot-v1.2.0`.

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
