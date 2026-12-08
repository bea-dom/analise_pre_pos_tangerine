# Estado atual e pendências

Atualize este arquivo ao terminar ou começar uma frente de trabalho.

## Pronto (nesta pasta)
- **Tratamento genérico:**
  - mapeamento de colunas e de medidas;
  - status por medida e casos removidos;
  - regras opcionais de reteste parcial e de versão da cartela;
  - resumo de erros e tratamentos.
- **Análise:**
  - cobertura, estatísticas, teste t, Wilcoxon, d pareado e Holm;
  - páginas por turma (perfil, dispersão e distribuição), página de qualidade dos dados e gráfico pareado (escola e turma);
  - planilha de estatísticas.
- **Verificação:** `ferramentas/verificar.py` (rodar, comparar com a referência, rodar com as regras opcionais desligadas, limpar saídas).

## Em desenvolvimento no projeto de origem (ainda NÃO copiado para cá)
O projeto do TCC (fora desta pasta) tem estas peças em andamento. Quando estiverem validadas, traga-as para cá de forma genérica e documente no README.

1. **Farol por criança** (funções `indicadores_criancas`, `salvar_indicadores` e `resumo_farol` em `analise.py` do projeto de origem, e a seção "Farol por criança" no notebook de análise). É um indicador **relativo à turma**:
   - **Percentil na turma**, por medida, na pós: `(posto médio − 0,5) / n × 100`.
   - **Índice** = média dos percentis.
   - 🔴 **"precisa de apoio"**: os 25% de menor índice da turma, com no mínimo 2 crianças e os empates no corte incluídos.
   - 🟢 **"acima da média da turma"**: índice > 50.
   - 🟡 **"atenção"**: as demais crianças.
   - ⚪ **sem pós**: a criança não fez a avaliação da pós.
   - Os parâmetros são `MEDIDAS_INDICE`, `PROPORCAO_APOIO`, `MINIMO_APOIO`, `CORTE_ACIMA` e `INCLUIR_NOMES`.
   - **Decisão em aberto:** usar `por_minuto` como base do índice, porque já combina velocidade e acerto, e mostrar a precisão (corretos ÷ tentados) como coluna informativa. Para isso, o tratamento precisa guardar `<m>_tentados` na base.
2. **Relatório para professoras** (`professores.py` e o notebook `report_tangerine_professores.ipynb` no projeto de origem). Gera uma página por turma a partir de um modelo `.pptx`, com:
   - as médias da turma e os itens com mais erros;
   - por criança: o escore da pós com o avanço entre parênteses, a precisão e o farol.

   Os dados por criança propostos (no máximo 5) são letras, palavras e pseudopalavras por minuto (pós e Δ), a precisão e um **próximo passo sugerido**. As regras do próximo passo ainda precisam ser validadas pela equipe pedagógica.

## Ideias e melhorias
- **Guardar `tentados` e a precisão na base tratada**, necessários para o farol e o relatório das professoras.
- **Nomes opcionais:** hoje `aluno_nome` e `nome_digitado` são obrigatórios em `CAMPOS`. Tornar opcionais permitiria exportações já anonimizadas. Sem nome, "Outro Estudante" não pode ser reconciliado.
- **Checagem na análise:** avisar logo no início se uma medida de `MEDIDAS` não existe na base, em vez do `KeyError` atual.
- **Dados sintéticos** em `data/exemplo/`, para testar e demonstrar o pacote sem dados reais.
- **Mais de duas fases** (meio do ano etc.): hoje `FASES` é fixo nos dois módulos.
- **Duração diferente de 60 s:** `ROTULO_METRICA` diz "em 1 min". Deveria vir de `duracao_s`.
