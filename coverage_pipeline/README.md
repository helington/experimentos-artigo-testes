# Pipeline de avaliação de cobertura funcional — B01–B40

Avaliação automatizada das **300 suítes geradas** no estudo: 150 em C1 (sem
codebase) e 150 em C2 (com implementação), nos cinco cenários C01–C05. Cada suíte
é confrontada com oito comportamentos do catálogo, totalizando **2.400 decisões**.
A pipeline é independente do runner de geração e usa Python 3.10+, sem bibliotecas
Python de terceiros.

O resultado principal utiliza **um juiz automático: Gemini 4 Argon (Medium), via
Antigravity CLI**, autenticado com conta Google. A avaliação considera as descrições
dos testes, não a execução dos arquivos de automação. Os resultados não constituem
validação humana nem mutation score.

## Método e protocolo atual

- Rubrica: `catalog/catalogo_B01_B40_rubrica.csv`, derivada do oráculo em
  `catalog/referencia_oraculo.csv` e `outputs/avaliacao/referencia.csv`.
- Entradas: campos descritivos como objetivo, pré-condições, entradas, passos e
  resultados esperados. Arquivos de automação não concedem cobertura por si só.
- Cegamento: IDs opacos e remoção dos rótulos de condição, tratamento e modelo
  gerador dos pacotes enviados ao juiz. O próprio texto pode revelar características
  da condição; o cegamento não é garantido.
- Classificações: `INTEGRAL`, `PARCIAL`, `NAO_COBERTO` e `INDETERMINADO`, acompanhadas
  de critérios, IDs de evidência, requisitos ausentes e justificativa.
- Protocolo: **`coverage-judge-v1.1.0`**. A versão e o hash do prompt são conferidos
  na preparação e na execução. A configuração do juiz é fixada para a retomada.

### Critérios explicitados antes do lote completo

Em B20, B36 e B39, uma alternativa explicitamente exercitada do “ou” é suficiente,
sem dispensar as outras condições e resultados exigidos pelo comportamento.

Quando houver requisito de persistência ou ausência de efeito, aceitar evidência
explícita em asserção, etapa de verificação ou resultado esperado que declare o
estado salvo/preservado ou a ausência do efeito. Não obrigar GET ou consulta ao banco.
**Retornar um campo na resposta não comprova persistência; retornar erro HTTP não
comprova ausência de efeito.** Mencionar o efeito somente no objetivo também não basta.
Não acrescentar exigência de persistência a comportamentos que não a pedem.

O piloto v1.0.0 teve 12 suítes por juiz, 96 decisões pareadas e 15 divergências.
A inspeção qualitativa dessas divergências motivou a clarificação de persistência
em v1.1.0. O piloto foi refeito nas mesmas 12 suítes; teve oito divergências.
Essa revisão do protocolo ocorreu após observar o piloto e deve ser reportada como
ajuste metodológico, não como validação independente ou prova de correção dos juízes.
O piloto original foi preservado e não deve ser misturado à avaliação principal.

A coleta principal passou a usar apenas Gemini por restrições de cota/tempo.
Avaliações Codex existentes podem compor análise complementar no subconjunto
pareado, sem representar validação das 300 suítes. Não há avaliação humana nesta
etapa; a rubrica operacional e os julgamentos não foram validados por especialistas
independentes.

## Estrutura

```text
coverage_pipeline/
├── coverage_pipeline.py
├── cli_judges.py
├── single_report.py
├── manual_review.py
├── mutation.py
├── catalog/
│   ├── catalogo_B01_B40_rubrica.csv
│   └── referencia_oraculo.csv
└── tests/
```

- `coverage_pipeline.py`: preparação cega, julgamento, retomada e relatórios pareados.
- `cli_judges.py`: adaptadores de assinatura, schema JSON e conferência dos eventos.
- `single_report.py`: resultado principal com um juiz, sem depender do Codex.
- `manual_review.py`: exportação/importação de respostas pelas interfaces web.
- `mutation.py`: extensão experimental separada para execução e testes de mutação.

## Preparar o ambiente

Execute os comandos **na raiz do repositório do estudo**:

```bash
python3 --version
python3 -B -m unittest discover -s coverage_pipeline/tests -v
```

A origem precisa conter `outputs/main/geracoes.csv`, `outputs/main-C2/geracoes.csv`
e os respectivos `runs/<run_id>/final.json`. Apenas gerações `COMPLETE` e válidas
entram na preparação. O padrão exige 300 suítes; `--allow-incomplete` é reservado
para testes controlados.

```bash
python3 -B coverage_pipeline/coverage_pipeline.py prepare \
  --source . --out coverage_results_v1_1
```

Também é possível informar um ZIP com a mesma estrutura em `--source`.
**Não repita a preparação sobre uma coleta com julgamentos se tiver alterado
prompt, rubrica ou dados.** Nesse caso, use uma nova pasta `--out` e reavalie as suítes.

A preparação grava o manifesto privado, as 300 entradas cegas e o prompt em
`coverage_results_v1_1/protocol/system_prompt.txt`. O manifesto não deve ser enviado
aos juízes. As pastas de resultados e `.tools/` estão ignoradas pelo Git.

## Instalar e autenticar o Antigravity CLI

O antigo `gemini-cli` não aceita mais login de contas individuais Google AI Pro/Ultra.
Use seu sucessor oficial, **Antigravity CLI (`agy`)**. A versão utilizada na coleta
foi **1.5.20**, com modelo fixo **`gemini-4-argon-medium`**.

Siga o [guia oficial de instalação](https://antigravity.google/docs/getting-started?tab=cli).
Para instalar localmente, baixe o instalador oficial, confira-o e execute com destino
na pasta ignorada `.tools/`:

```bash
curl -fsSL https://antigravity.google/cli/install.sh -o /tmp/antigravity-install.sh
# Confira o instalador antes de executar.
bash /tmp/antigravity-install.sh --dir "$PWD/.tools/antigravity"
.tools/antigravity/agy
```

Conclua o login com a conta Google da assinatura, sem chave de API ou ADC.
Confira os modelos disponíveis e a versão:

```bash
.tools/antigravity/agy models
.tools/antigravity/agy --version
```

Se a instalação estiver no PATH, use `--cli-bin agy`. Mudança de executável ou versão
pode exigir novo nome de juiz e novo piloto; não edite a configuração salva para
forçar mistura de execuções. O CLI pode se atualizar automaticamente.

Fontes: [descontinuação do Gemini CLI para contas individuais](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals),
[autenticação](https://antigravity.google/docs/install),
[execução headless](https://antigravity.google/docs/cli/headless/).

## Executar as avaliações com Gemini

Comece com `--limit 1` em uma preparação nova para verificar autenticação e formato.
Para um piloto de 12 novas suítes:

```bash
python3 -B coverage_pipeline/coverage_pipeline.py judge \
  --out coverage_results_v1_1 --judge gemini_assinatura \
  --provider antigravity-cli --cli-bin .tools/antigravity/agy \
  --model gemini-4-argon-medium \
  --limit 12 --retries 1 --timeout 240 --allow-external
```

`--limit` conta **novas suítes tentadas nessa execução**, incluindo falhas, não o
acumulado histórico. A ordem é determinística. Depois de conferir o piloto, retire
`--limit` para completar as restantes; ou use `--limit 10` para lotes menores.

```bash
python3 -B coverage_pipeline/coverage_pipeline.py judge \
  --out coverage_results_v1_1 --judge gemini_assinatura \
  --provider antigravity-cli --cli-bin .tools/antigravity/agy \
  --model gemini-4-argon-medium \
  --retries 1 --timeout 240 --allow-external
```

A execução usa a cota da conta autenticada, sujeita aos limites da assinatura. O
adaptador remove variáveis de API/ADC e desabilita uso de créditos G1 adicionais.
Não garante cota suficiente para concluir um lote sem pausas.

### Retomada, falhas e progresso

- Uma avaliação é salva somente quando a resposta completa passa na validação.
- O mesmo comando pula resultados compatíveis já concluídos e tenta os pendentes.
- Não inicie duas execuções do mesmo juiz simultaneamente.
- O terminal mostra início, conclusão e duração de cada suíte.
- Três falhas consecutivas interrompem a execução; confira `errors/` antes de retomar.
- Ao atingir cota da assinatura, aguarde o reinício indicado pelo CLI.
- `--timeout 240` limita cada tentativa; `--retries 1` evita repetições imediatas.
- `Ctrl+C` preserva resultados concluídos, mas a avaliação interrompida pode precisar
  ser refeita e já ter consumido cota. Prefira deixar lotes pequenos terminarem.
- Falhas técnicas, respostas inválidas e ausência de avaliação não recebem cobertura zero.
- A retomada rejeita mudança de modelo, esforço, versão do prompt ou configuração do CLI.
  Atalhos e caminhos reais que apontem ao mesmo executável são aceitos como equivalentes.

### Isolamento e limitações do adaptador

Cada avaliação usa sessão nova, diretório temporário e somente a entrada cega.
O prompt é enviado diretamente no argumento do processo, evitando que o CLI
transforme stdin em um arquivo a ser lido por ferramenta. Como outros argumentos
locais, ele pode ficar visível a ferramentas de inspeção de processos da máquina.

O adaptador usa schema JSON, desabilita expansão de comandos/skills, impõe
permissões estritas e nega comandos, arquivos, web e MCP. Eventos de ferramenta
ou subagente causam rejeição da avaliação. O modelo informado no evento inicial
precisa coincidir com o solicitado. Isso é confirmação do cliente, não atestado
independente do backend.

Não se usa `--continue` ou retomada de conversa. Ainda pode haver instruções do
produto ou personalizações globais. O bloqueio de ferramentas não equivale a um
sandbox completo para o CLI, e não garante ausência de contexto interno do produto.
A versão do CLI, configuração, consumo e eventos são registrados para auditoria.

## Gerar o resultado principal

```bash
python3 -B coverage_pipeline/coverage_pipeline.py report \
  --out coverage_results_v1_1 --judge gemini_assinatura
```

Saídas em `coverage_results_v1_1/reports/single/gemini_assinatura/`:

| Arquivo | Conteúdo |
| --- | --- |
| `resumo.json` | Progresso, configuração, contagens por classificação e média disponível. |
| `cobertura_suites.csv` | Uma linha para cada suíte prevista, status de avaliação e cobertura. |
| `cobertura_por_cenario.csv` | Médias, desvio padrão amostral e extremos das repetições por cenário × C1/C2 × modelo gerador × tratamento. |
| `decisoes.csv` | Classificações, critérios, evidências e justificativas. |
| `avaliacoes_invalidas.csv` | Avaliações rejeitadas por divergência de hashes, versão ou estrutura. |

**Cobertura integral = número de comportamentos `INTEGRAL` / 8 × 100.**
`PARCIAL` e `INDETERMINADO` são contados separadamente, sem peso arbitrário e sem
crédito integral. Não há consenso, concordância ou kappa no relatório de juiz único.

É possível gerar relatórios parciais. Suítes pendentes/inválidas ficam com cobertura
vazia. Grupos informam `n_planned`, `n_evaluated` e `group_complete`; suas médias são
provisórias enquanto incompletos. Espere o desenho completo para comparar os grupos.
A unidade de pareamento do estudo continua sendo o cenário (cinco), com repetições
aninhadas; as 300 suítes não devem ser tratadas automaticamente como 300 observações
independentes. Os CSVs são estatísticas descritivas, não testes de hipótese ou prova
de superioridade de um tratamento.

## Onde os arquivos ficam

```text
coverage_results_v1_1/
├── private_manifest.json
├── prepared/
├── protocol/system_prompt.txt
├── judges/gemini_assinatura/
│   ├── config.json
│   ├── <blind_id>.json
│   ├── errors/
│   └── traces/
└── reports/single/gemini_assinatura/
```

O manifesto relaciona os IDs cegos às condições originais. Os resultados não são
versionados por padrão: mantenha um backup autorizado, pois um clone do código não
recupera automaticamente as avaliações locais.

## Alternativas e análises complementares

### Codex por assinatura

A coleta complementar utilizou Codex CLI **0.171.0**, autenticado com ChatGPT,
modelo `gpt-6.2-sol`, esforço `medium`. A autenticação é verificada antes do lote.
A sessão é efêmera, a configuração pessoal é ignorada, shell/apps/busca são
desabilitados e eventos de ferramentas são rejeitados. O fluxo utilizado não
confirma independentemente o modelo efetivo: ele é registrado como `null`.

```bash
codex login
codex login status
python3 -B coverage_pipeline/coverage_pipeline.py judge \
  --out coverage_results_v1_1 --judge codex_assinatura --provider codex-cli \
  --model gpt-6.2-sol --cli-effort medium \
  --limit 10 --retries 1 --timeout 240 --allow-external
```

Para o subconjunto avaliado por ambos:

```bash
python3 -B coverage_pipeline/coverage_pipeline.py report \
  --out coverage_results_v1_1 --judge-a codex_assinatura --judge-b gemini_assinatura
```

As saídas pareadas ficam em `reports/`, separadas de `reports/single/`. Incluem
`decisoes.csv`, `divergencias_para_auditoria.csv`, `cobertura_suites.csv`,
`cobertura_por_cenario.csv` e `resumo.json`. Consenso credita cobertura integral
somente se ambos os juízes concordarem. Concordância e kappa não medem validade
humana; resultados pareados não devem substituir o resultado principal do Gemini.
`audit-sample` continua consumindo o CSV pareado, não o CSV de juiz único.

### APIs pagas

`judge` também mantém `openai`, `gemini` e `openai-compatible`. Eles não utilizam
automaticamente a cota de assinatura; para os endpoints externos, configure a
chave e o ID de modelo disponíveis em sua conta. Exemplo opcional:

```bash
export OPENAI_API_KEY='SUA_CHAVE_LOCAL'
python3 -B coverage_pipeline/coverage_pipeline.py judge \
  --out coverage_results_v1_1 --judge openai_api --provider openai \
  --api-key-env OPENAI_API_KEY --model ID_DO_MODELO \
  --limit 1 --allow-external
```

Use nomes de juiz distintos para API, web e CLI. O provedor `gemini-cli` legado
é recusado para evitar repetir o login descontinuado. O modo `openai-compatible`
aceita `--base-url`; a pipeline não verifica se esse endpoint é realmente local.

## Privacidade e validade

Pacotes, prompts, respostas e traces podem conter informações herdadas dos requisitos.
`--allow-external` confirma o envio, mas não anonimiza dados. Não envie o manifesto
privado aos avaliadores e não publique resultados ou entradas sem revisão apropriada.
Nunca versionar chaves, `.env`, caches de autenticação ou executáveis locais.

Dois modelos podem compartilhar vieses; um único juiz também pode errar mesmo com
justificativas consistentes. A avaliação semântica não executa os testes e não mede
a capacidade de detectar defeitos. C1/C2 diferem também em ferramentas e partes do
prompt da geração: a comparação representa essas condições experimentais completas.

As extensões abaixo continuam disponíveis, mas não fazem parte da cobertura funcional
principal. Mutation score depende de execução separada e validação no sistema real.

---

## Mutation testing — extensão experimental C2

A versão atual da pipeline inclui os subcomandos `mutation-generate`, `mutation` e `mutation-report`.
**Nenhum mutation score das 150 suítes foi medido no projeto real nesta distribuição.** Foi testada apenas a orquestração com uma API de demonstração local. Para calcular os resultados reais, é indispensável um checkout **executável** da implementação C2 (commit congelado) e um conjunto fixo de mutantes revisados.

### Premissas e limitações

- Apenas C2 contém arquivos de automação. Suítes C1 sem automação **não recebem mutation score zero**: seu resultado fica não estimável.
- Cada mutante deve estar associado a **um cenário** (C01–C05) e fazer exatamente **uma substituição textual unívoca** em arquivo da implementação. A geração opcional de candidatos é somente uma sugestão e exige revisão humana para remover mudanças que não compilam, equivalentes e sem efeito observável.
- Para as suítes de API HTTP, a aplicação é **reiniciada com cada mutante**. Alterações no arquivo da implementação sem reiniciar o servidor não constituem teste de mutação confiável.
- Cada suíte é executada primeiramente sobre o código original. Quando a baseline falha, o score fica **não estimável**, não zero.
- Erro de inicialização do servidor ou timeout ficam **INCONCLUSIVE**. O script considera um teste que passa na baseline e falha com mutante como `KILLED`, mas é necessário auditar falhas de infraestrutura e artefatos inesperados antes de publicar os resultados.
- O denominador definitivo exclui mutantes equivalentes/inválidos. O score exportado é uma estimativa condicional aos mutantes selecionados; revisar equivalência e elegibilidade **antes** das comparações entre tratamentos.
- Os comandos informados em `--setup-cmd`, `--server-cmd` e `--test-cmd` são executados pelo shell local; os arquivos de automação gerados também são código executável. **Execute somente num ambiente descartável, sem credenciais, com rede restrita e permissões mínimas.** O workspace fica em diretório temporário e o checkout original não é alterado.

### 1. Obter o checkout congelado

```bash
# Num checkout SEPARADO e autorizado da aplicação C2:
git rev-parse HEAD
# Esperado: aa7753da406eae12b125fa10e807b615d89e19cf
```

Não desative a checagem de commit salvo se souber exatamente por que o código difere. A flag `--allow-other-commit` existe para testes controlados, e não para a análise principal.

### 2. Definir mutantes fixos e revisados

Crie um `mutants_c2.json` na seguinte estrutura, **substituindo os exemplos por trechos exatos verificados no checkout**:

```json
{
  "mutants": [
    {
      "id": "C01_M001",
      "scenario_id": "C01",
      "file": "src/exemplo.ts",
      "old": "if (password.length < 8)",
      "new": "if (password.length < 7)",
      "operator": "boundary"
    }
  ]
}
```

O caminho `src/exemplo.ts` e a linha acima são **ilustrativos**, não uma afirmação sobre a implementação real. Cada `old` deve aparecer uma única vez no arquivo. Para os cinco cenários, inclua mutantes aplicáveis a cada um deles. O conjunto deve ser fixado **antes** de examinar os scores das condições.

Também existe um gerador simples de candidatos para TypeScript/JavaScript:

```bash
python3 coverage_pipeline/coverage_pipeline.py mutation-generate \
  --repo /caminho/implementacao-C2 --scenario C03 \
  --file src/arquivo-real.ts --limit 20 --out candidatos_C03.json
```

Ele procura operadores `===`, `!==`, comparações e valores booleanos. **Não valida semântica, equivalência, escopo da alteração ou compilação.** Revise o JSON e remova mutantes inadequados antes de rodar a análise.

### 3. Validar o manifesto SEM executar nada

```bash
python3 coverage_pipeline/coverage_pipeline.py mutation \
  --source '/caminho/outputs(2).zip' \
  --repo /caminho/implementacao-C2 \
  --manifest mutants_c2.json \
  --scenario C03 --limit 1 --dry-run \
  --server-cmd 'npm run start' \
  --test-cmd 'npx vitest run {test_files}'
```

O dry-run valida commit, caminhos e substituições. **Não compila, não inicia a API e não comprova a validade dos mutantes.** Adapte `--server-cmd`, `--setup-cmd` e `--health-path` à aplicação; esses comandos são exemplos genéricos.

### 4. Piloto: uma suíte C2

```bash
python3 coverage_pipeline/coverage_pipeline.py mutation \
  --source '/caminho/outputs(2).zip' \
  --repo /caminho/implementacao-C2 \
  --manifest mutants_c2.json \
  --scenario C03 --limit 1 \
  --setup-cmd 'npm ci' \
  --server-cmd 'npm run start' \
  --test-cmd 'npx vitest run {test_files}' \
  --port 38765 --health-path '/health' \
  --out coverage_results_v1_1/mutation_pilot \
  --allow-execution
```

A opção `{test_files}` é substituída por caminhos relativos dos testes extraídos **daquela suíte**, com quoting de shell. Se o servidor só expuser outra rota de saúde, ajuste `--health-path`. A variável de ambiente `PORT` e a variável `API_BASE_URL=http://127.0.0.1:38765` são fornecidas; a aplicação deve respeitar `PORT`.

**Cuidado:** `npm run start` pode executar build antigo em vez do código mutante. A aplicação precisa consumir o código alterado a cada inicialização, ou o `--server-cmd` precisa reconstruí-la antes de subir o servidor. Confirme isso manualmente com um mutante conhecido antes do lote completo.

### 5. Execução completa e exportação

Depois de validar o piloto, usar **outra** pasta `--out` e retirar `--limit`/`--scenario`. Por exemplo:

```bash
python3 coverage_pipeline/coverage_pipeline.py mutation \
  --source '/caminho/outputs(2).zip' \
  --repo /caminho/implementacao-C2 \
  --manifest mutants_c2.json \
  --setup-cmd 'npm ci' \
  --server-cmd 'npm run start' \
  --test-cmd 'npx vitest run {test_files}' \
  --out coverage_results_v1_1/mutation_main --allow-execution

python3 coverage_pipeline/coverage_pipeline.py mutation-report \
  --out coverage_results_v1_1/mutation_main
```

Saídas:

- `suites/<run_id>.json`: baseline, decisões por mutante e hashes para retomada.
- `reports/mutation_suites.csv`: scores **por suíte**, somente onde são estimáveis.
- `reports/mutation_details.csv`: estados por mutante e links para logs locais.
- `reports/mutation_by_scenario.csv`: médias das repetições dentro de cada cenário/tratamento/modelo.
- `reports/mutation_summary.json`: contagens de suítes elegíveis.

Execuções concluídas são reaproveitadas na retomada desde que a configuração e os dados permaneçam iguais. Se alterar implementação, manifesto, comandos ou critérios metodológicos, use outra pasta de resultados.

### Interpretação estatística

Compare somente suites expostas ao **mesmo conjunto elegível de mutantes por cenário**. Registre o número de mutantes por cenário, falhas da baseline, resultados inconclusivos, falsos positivos e equivalentes. A unidade de pareamento continua sendo o cenário (5), com repetições aninhadas. Não atribua automaticamente o mesmo peso a cenários com números distintos de mutantes nem declare superioridade de T3 baseada apenas em scores agregados.

---

## Avaliação pelas interfaces ChatGPT e Gemini, sem API

Os comandos `export-manual` e `import-manual` permitem usar as interfaces das
assinaturas existentes, sem chamadas ou cobrança de API pela pipeline. A operação
é manual e está sujeita aos limites dos planos. Não há automação de navegador.

1. Exporte o piloto (os mesmos pacotes vão para ambos os juízes):

```bash
python3 -B coverage_pipeline/coverage_pipeline.py export-manual --out coverage_results_v1_1 --limit 12
```

2. Em `coverage_results_v1_1/manual/packages/`, envie **somente um arquivo `.txt` por
   conversa nova**. Use o mesmo arquivo, em conversas separadas, no ChatGPT e no
   Gemini. Não envie o manifesto privado, arquivos `.meta.json`, a rubrica de outros
   cenários, rótulos experimentais ou a resposta do outro juiz. O TXT já contém as
   instruções, a rubrica do cenário e a suíte. Se necessário, copie e cole o conteúdo
   completo, sem editar. Não use esta conversa de desenvolvimento como juiz.
3. Escolha um modelo e modo fixos em cada plataforma; evite seleção automática,
   personalizações, memória entre conversas e ferramentas adicionais quando puder
   desativá-las. As interfaces podem injetar contexto e não garantem versão estável
   do modelo: registre isso como limitação metodológica. A pipeline não consegue
   verificar qual modelo realmente produziu uma resposta copiada da interface.
4. Salve o JSON completo retornado em arquivo local, sem reescrever classificações.
   A resposta deve incluir `blind_id`, `input_hash` e `evaluations`, conforme o pacote.
   Use, por exemplo, `coverage_results_v1_1/manual/respostas/chatgpt/ID.json` e a pasta
   equivalente para Gemini (crie as pastas antes de salvar).
5. Importe cada resposta. Substitua o nome/mode pelo texto real da interface e a
   data/hora pelo instante real da avaliação:

```bash
python3 -B coverage_pipeline/coverage_pipeline.py import-manual \
  --out coverage_results_v1_1 --judge chatgpt_web --platform chatgpt \
  --model 'NOME EXATO NO SELETOR' --mode 'MODO UTILIZADO' \
  --evaluated-at '2026-11-29T15:00:00-03:00' \
  --response coverage_results_v1_1/manual/respostas/chatgpt/ID.json

python3 -B coverage_pipeline/coverage_pipeline.py import-manual \
  --out coverage_results_v1_1 --judge gemini_web --platform gemini \
  --model 'NOME EXATO NO SELETOR' --mode 'MODO UTILIZADO' \
  --evaluated-at '2026-11-29T15:00:00-03:00' \
  --response coverage_results_v1_1/manual/respostas/gemini/ID.json
```

O importador verifica os identificadores, hashes e as oito decisões usando o mesmo
validador da API; aceita JSON puro ou um único bloco de código JSON. Rejeita
sobrescrita de avaliação existente e mudança da configuração do juiz. Não verifica
semanticamente se a justificativa é correta. Dados faltantes ou inválidos não viram
cobertura zero. Preserve a resposta original e registre ocorrências de saída inválida;
se precisar repetir uma avaliação, registre a repetição e seu motivo, sem escolher
respostas por serem mais favoráveis ao tratamento.

6. Gere os relatórios (parciais enquanto faltarem avaliações):

```bash
python3 -B coverage_pipeline/coverage_pipeline.py report \
  --out coverage_results_v1_1 --judge-a chatgpt_web --judge-b gemini_web
```

Após conferir o piloto, repita `export-manual` sem `--limit` para exportar as 300
suítes. Duas plataformas implicam **600 avaliações**, independentemente do número
de comportamentos. Não há economia de trabalho manual equivalente à automação
por API. Não misture avaliações de interfaces e API no mesmo nome de juiz nem
registre nomes da interface como se fossem IDs verificáveis da API.
