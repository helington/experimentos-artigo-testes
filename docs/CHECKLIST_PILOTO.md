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

## Aprovação do piloto v1.2.0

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
