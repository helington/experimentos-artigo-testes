# Critérios de aceite do piloto (predefinir antes de executar)

- [ ] Oráculo e T1/T2/T3 congelados e rastreáveis; documentos reais inseridos nos inputs
- [x] C1 vazio, com apenas os metadados Git e sem commits
- [x] Identificadores efetivos e versões de Sol e Terra confirmados no CLI
- [ ] Versão do Codex CLI, flags, ambiente, permissões e acesso à rede registrados
- [ ] Cada geração em sessão independente; sem acesso a outras saídas anteriores
- [x] Prompt v1.2.0 e schema congelados
- [x] Executar uma geração para cada combinação de tratamento e modelo em C1 (6 gerações); cenário de piloto fixado antes da coleta
- [x] Resposta tem JSON válido e campos esperados, sem truncamento
- [ ] Ausência de edições da aplicação, fuga para rede, oráculo ou outros documentos
- [ ] Saídas de teste são arquivos seguros; sem path traversal
- [ ] Avaliar viabilidade de executar artefatos em ambiente isolado contra C2
- [ ] Tempo/tokens/taxas de erro permitem o estudo; critérios de timeout definidos
- [ ] Regras para falhas CLI, artefatos vazios, incompletos e reexecuções definidas
- [ ] Dados do piloto excluídos de outputs/main e das análises finais
- [ ] Dupla avaliação semântica cega e protocolo de divergência preparados

A aprovação do piloto exige decisão documentada do grupo; o modo mock testa apenas a instrumentação.

## Histórico: aprovação do piloto v1.2.0 com Codex (não vale para a versão Claude)

Aprovado nesta conversa em 22/11/2026 para o protocolo de geração. As seis rodadas de C01 foram concluídas em sessões distintas com JSON válido. Produziram 42 casos descritivos e nenhum arquivo automatizado. O teste direto do perfil de isolamento permitiu ler C1 e bloqueou um marcador externo. A revisão dos logs do piloto não encontrou chamadas de ferramentas.

A coleta principal usa C1 vazio, os modelos `gpt-6.1-sol` e `gpt-6.1-terra`, cinco repetições por combinação e a seed de ordenação `20261122`. A versão do CLI conferida no registro foi `0.171.0`. Os comandos efetivamente usados no piloto estão nos arquivos `command.json` das seis rodadas.

Os pilotos ficam em `outputs/pilot` e `outputs/pilot-v1.2.0`. A validação do catálogo B01–B40 e a preparação da avaliação cega seguem pendentes para a análise. A aprovação registrada aqui cobre a geração.

### Arquivos congelados

Hashes SHA-256 para conferência na raiz do projeto.

```text
973f9988d8c601e4b0047896585ea2ffc159ee2a5cab3ef1a4e7d11536943ab3  configs/experiment.json
d1e72e9e44bffd802634095968866705b24549ff682436bde8318df3bfe53959  scripts/experiment.py
5bc0de28802810220613731ac8afb0f424f6742cb1d48ce65c15b493312e04cc  prompts/base_v1.2.0.txt
81c578223561d9dafd3f8b61d5a116e53d9eb0ceb769d6c05a20198e9881d837  schemas/output_schema.json
a267ca70db4f8f51ad763a0a38a3ab6f30ca33852ae542b307565effa9b7a0f2  inputs/T1.md
58a059b1c7ad41deaeb5aad54a8a502b08295e4db5d551dcff73c2442b832c0e  inputs/T2.md
5adb7c435d368de06b8117122b449604c52b7e1ba9bc0f417198def037c0c797  inputs/T3.md
4cb3486d1c03b2c307b570c4796991b0e21bb725b1e50cc4e3b5f8dfa3ead249  outputs/main/plan.csv
```

## Versão Claude (requisitos-testes-claude-v1)

A coleta foi reiniciada com `claude-opus-5-5` e `claude-sonnet-5-5` pelo Claude
Code CLI `2.1.330`, esforço `high`, mesma seed de ordenação `20261122`, mesmo
prompt `v1.2.0` e mesmo schema. O piloto do Codex não aprova esta versão.

- [x] T1/T2/T3 recebidos em `inputs/` (commit `1010e25`) e conferidos com os hashes acima
- [x] Teste de instrumentação com documento fictício: sessão sem ferramentas
      (somente `StructuredOutput`), sem MCP, cwd em C1, JSON válido
- [x] Piloto C01 (6 rodadas) executado em 22/11/2026 com o CLI 2.1.330: 6/6 `COMPLETE`,
      JSON válido, modelo efetivo igual ao planejado, nenhuma ferramenta além de
      `StructuredOutput`, C1 continuou vazio. Opus: 10/10/10 casos (T1/T2/T3),
      ~50–58 s por rodada; Sonnet: 7/6/10 casos, ~26–38 s. Nenhum caso marcado
      como automatizável e nenhum arquivo Vitest gerado (falta contrato técnico em C1).
      Uma tentativa anterior com o CLI 2.1.197 falhou para o Opus (versão mínima 2.1.280)
      e foi descartada em `outputs/pilot-v1.2.0-cli2.1.197-descartado/`.
- [x] Piloto aprovado pelo grupo em 22/11/2026; `preflight_approved: true` registrado

### Arquivos congelados (versão Claude)

```text
40087eeb82b191f616386c217f79fcd5760a6bcf6aa87316e80a9bd1571eb6b9  configs/experiment.json
514f9e8e1053caad7ef247fd68247302b84acadaaf35d33b6a3556e7051f2146  scripts/experiment.py
5bc0de28802810220613731ac8afb0f424f6742cb1d48ce65c15b493312e04cc  prompts/base_v1.2.0.txt
63c8986c876da7fe3a6fd6c5224025faf0938ff3a92190db1c7f0edb37f19484  prompts/system_v1.0.0.txt
81c578223561d9dafd3f8b61d5a116e53d9eb0ceb769d6c05a20198e9881d837  schemas/output_schema.json
683478d016a29bd25179bce847d1abff3340d7b6aad6e1c55559c2b7faebf123  outputs/main/plan.csv
```

## Condição C2: codebase pronta

A C2 usa a mesma configuração da versão Claude, com três diferenças:

- a codebase [task-schedule-MONO](https://github.com/LucasFernandesCS/task-schedule-MONO),
  congelada no commit `aa7753da406eae12b125fa10e807b615d89e19cf`;
- ferramentas somente de leitura (`Read,Glob,Grep`);
- o prompt `v1.2.0-c2`.

A coleta da C1 foi feita com o `experiment.py` e o `experiment.json` cujos
hashes aparecem na seção anterior. As alterações da C2 não mudam o comportamento
da C1: o plano regenerado da C1 é idêntico ao commitado.

- [x] `workspaces/C2` clonada no commit congelado. O preflight exige o commit
      certo e a árvore limpa, inclusive sem arquivos ignorados.
- [x] Teste de isolamento em 28/11/2026, com o CLI 2.1.330: a leitura de
      `workspaces/C2` funcionou. Foram negadas as tentativas de ler o catálogo,
      `inputs/T3.md` e de usar Glob e Grep na raiz do repositório do experimento.
- [x] Mock da C2 (instrumentação) concluído. Ele não entra na análise e não é
      versionado.
- [x] Piloto C01 da C2 (6 rodadas) concluído em 28/11/2026. Resultados:
      - 6 de 6 rodadas `COMPLETE`, com JSON válido e o modelo efetivo igual ao
        planejado;
      - de 14 a 19 chamadas de leitura por rodada, sem nenhuma negada;
      - `workspaces/C2` continuou limpa;
      - Opus: 18, 19 e 19 casos (T1, T2 e T3), de 125 a 153 s por rodada;
      - Sonnet: 17, 15 e 11 casos, de 64 a 89 s por rodada;
      - de 91% a 95% dos casos automatizáveis, com um arquivo Vitest por rodada.
- [ ] Prompt `v1.2.0-c2` revisado pelo grupo. A regra 1 dá o mesmo peso ao
      documento e ao código e não define precedência entre eles.
- [ ] Piloto da C2 aprovado pelo grupo e
      `condition_overrides.C2.preflight_approved: true` registrado.
- [ ] Ambiente para executar as suítes contra a implementação de referência
      (API e PostgreSQL), aplicado igualmente às suítes da C1 e da C2.

### Arquivos congelados (C2)

```text
0d3cd634de9fa9ae93dce927a44d2decf450405ef17463b1bcf9368848e11468  configs/experiment.json
d3ff5ab00468f68eb72508921cddf5d934691dd38266f1056e1b77b378767f1a  scripts/experiment.py
d46e9d0026e55193003bfa4e0157e63e4159239fd34c9e102f4bf071235c5ad9  prompts/base_v1.2.0-c2.txt
63c8986c876da7fe3a6fd6c5224025faf0938ff3a92190db1c7f0edb37f19484  prompts/system_v1.0.0.txt
81c578223561d9dafd3f8b61d5a116e53d9eb0ceb769d6c05a20198e9881d837  schemas/output_schema.json
90f8ead883ca857c5c2aeb8f9841848d5c950620808fdb6c12fd7e9d7f857cbc  outputs/main-C2/plan.csv
```
