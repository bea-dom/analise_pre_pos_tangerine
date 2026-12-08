# Contexto para o Claude — análise pré × pós de avaliações Tangerine

Leia isto antes de mexer no código. O uso para quem roda os notebooks está no `README.md`. O **porquê** das regras está em `docs/DECISOES.md`, e o que falta fazer, em `docs/PENDENCIAS.md`.

## O que é
- Dois notebooks transformam as exportações `.xlsx` do Tangerine (testes cronometrados em grade, aplicados na pré e na pós-intervenção) em:
  - uma base tratada;
  - estatísticas, testes pareados, gráficos e um PDF por escola, com uma seção por turma.
- Nasceu num TCC (UFABC) sobre o Kalulu, um app de alfabetização para crianças do 1º ano. Os usuários finais são pesquisadores e equipes pedagógicas.
- A pasta é **autocontida e genérica**:
  - tudo o que é específico de uma coleta fica nas **células de parâmetros** dos notebooks;
  - regras específicas são opcionais (`None` desliga).
  - **Não reintroduza no código nomes de escolas, padrões de comentário ou campos de uma coleta.**

## Preferências
- Responder e escrever em **português do Brasil**. Isso inclui código, nomes de funções e colunas, comentários, saídas e documentação.
- Textos para professoras devem ser objetivos e orientados à ação.
- **LGPD**, porque os dados são de crianças:
  - nunca versionar `data/`, `reports/`, `.xlsx` ou `.csv`;
  - não usar nomes de crianças nem de escolas reais em exemplos, testes ou documentação;
  - relatórios usam só o `aluno_id`;
  - o nome só aparece no gabarito e nos casos removidos, e em saídas marcadas "uso interno".

## Estrutura
```
notebooks/tratamento_tangerine.ipynb  # bruto -> data/processed/<COLETA>_*
notebooks/analise_tangerine.ipynb     # base tratada -> reports/<COLETA>/ (PDF, xlsx, graficos/)
src/tangerine/tratamento.py           # funções puras do tratamento (sem I/O de notebook)
src/tangerine/analise.py              # estatística, testes, gráficos matplotlib e páginas do PDF
ferramentas/verificar.py              # roda os notebooks sem Jupyter e compara saídas (ver abaixo)
docs/                                 # decisões e pendências
```

### Notebooks
- **Os notebooks são a fonte.** Não existe gerador.
  - Edite com NotebookEdit ou com `nbformat`.
  - Mantenha a **célula 1 com a tag `parameters`**, porque `ferramentas/verificar.py` a procura pela tag.
  - Mantenha a célula 2 com a descoberta de `ROOT`: sobe pastas até achar `src/tangerine`.
- **Antes de entregar para o Git, limpe as saídas** (`python ferramentas/verificar.py --limpar`), porque as saídas podem ter códigos e comentários.

## Modelo de dados
- **Entrada do tratamento:** um arquivo por fase.
  - `CAMPOS` mapeia informação → coluna bruta. Os campos obrigatórios estão em `CAMPOS_OBRIGATORIOS`.
  - `MEDIDAS_BRUTAS[medida]` traz `item` (`"words_{i}"`), `n_itens`, `duracao_s`, `corretos`, `tentados`, `tempo_restante` e `autostop`.
  - A grade usa `1` (correto), `0` (incorreto) e `.` (não alcançado). `999` = grade perdida.
  - `padronizar` levanta `KeyError` listando as colunas que faltam.
- **Base tratada** (`<COLETA>_avaliacoes_tratado.csv`): **1 linha por `aluno_id` × `fase`** (`"pré"`/`"pós"`).
  - Colunas: `escola`, `turma`, `n_aplicacoes`.
  - Por medida: `<m>_corretos`, `<m>_por_minuto`, `<m>_status` e `<m>_id_origem`.
  - Por último, opcionalmente: `versao_<m>`.
  - `por_minuto = corretos × 60 / tempo_usado`.
  - Status: `ok`, `ok_divergente`, `resumo`, `autostop` (escore 0), `nao_realizado`, `invalido_*`. O catálogo está em `tratamento.CATALOGO`.
- **Gabarito** (`<COLETA>_gabarito_alunos.xlsx`): `aluno_id` → nome, `escola`, `turma_pre`, `turma_pos` e origem do código.
  - Códigos `NB_` + md5[:8] do nome normalizado são estáveis entre fases e entre execuções.
- **Análise:** `tabela_medida` monta 1 linha por criança com `pré`, `pós`, `cobertura` (com par / sem par / sem escore), `pareado`, `escola` e `turma_final`.
  - `turma_final` é a turma da pós.
  - `METRICA` escolhe `corretos` ou `por_minuto`.

## Regras que não podem quebrar
1. **Universo** = crianças da base tratada.
   - Estatísticas e testes usam **só as crianças com par**.
   - Os gráficos mostram também as sem par, com marcador vazado.
   - Zero é escore válido.
2. **Escolha da aplicação:** reteste primeiro; senão a **1ª da pré** e a **última da pós**.
   - A escolha é feita por medida, entre as aplicações com escore válido (`consolidar`).
3. **Medida inválida** sai da base e vai para `casos_removidos`, com o motivo. As outras medidas da aplicação ficam.
4. **Testes:**
   - `scipy.stats.ttest_rel` com IC95 e `wilcoxon` (`zero_method` padrão: descarta diferenças zero);
   - `d pareado = média(dif) / dp(dif)`;
   - **Holm** por (`medida`, `nível`), em que nível é turma ou escola.
5. **Determinismo:**
   - o jitter do gráfico pareado vem do md5 do `aluno_id` (`_desloc`);
   - não usar aleatoriedade sem semente;
   - rodar duas vezes precisa dar os mesmos arquivos.
6. **Cores:**
   - pré `#257de0` (círculo), pós `#f47230` (quadrado);
   - texto `#191919` / `#666666`, grade `#e6e6e6`.

## Como verificar uma mudança
```bash
python ferramentas/verificar.py --referencia      # 1x antes de mudar: roda tudo e guarda as saídas em .verificacao/referencia
# ... edite ...
python ferramentas/verificar.py                   # roda de novo em .verificacao/atual e compara tabelas (CSV/XLSX) com a referência
python ferramentas/verificar.py --sem-opcionais   # roda com RETESTE_PARCIAL / VERSOES_CARTELA / MEDIDA_COM_VERSAO = None
```
- Precisa de dados reais em `data/raw/`. Não há dados de exemplo, por causa da LGPD.
- Uma refatoração deve dar "idêntico" em todas as tabelas.
- PDFs e PNGs não são comparados byte a byte. Abra alguns e olhe.
- Se a mudança altera resultados de propósito, diga quais e por quê.

## Armadilhas já encontradas
- **pandas 3** (testado com 3.1, numpy 2.5, scipy 1.18, matplotlib 3.11, Python 3.13):
  - `stack()` mantém NaN, então use `.dropna()`;
  - evite atribuição encadeada (`df[a][b] = ...`).
- **xlsxwriter** não tem modo append: escreva todas as abas num único `pd.ExcelWriter`.
- **Ordem de colunas da base:** `versao_<m>` é a última. Mudar a ordem quebra a comparação com saídas antigas.
- **matplotlib:** use o backend `Agg`. A análise já chama `matplotlib.use("Agg")` e `an.estilo()`.
- **Windows / Git Bash:**
  - em heredoc, `"\\n"` dentro de código Python vira quebra real. Escreva scripts de patch em arquivo.
  - `nbconvert` pode não estar instalado. `ferramentas/verificar.py` usa `nbclient`, que vem com o `jupyter`.
- Rótulos de eixo dizem "em 1 min" (`ROTULO_METRICA`). Isso vale para testes de 60 s.
