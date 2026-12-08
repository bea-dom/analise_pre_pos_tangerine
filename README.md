# Análise pré × pós de avaliações Tangerine

Dois notebooks que transformam as exportações do [Tangerine](https://www.tangerinecentral.org/) (pré e pós-intervenção) em uma base limpa e geram, por **escola e turma**:

- **estatísticas pré × pós:** cobertura, médias, medianas, quantas crianças melhoraram, teste t pareado e Wilcoxon pareado, com correção de Holm;
- **gráficos por criança:** perfil, dispersão, distribuição e um gráfico pareado com uma linha ligando a mesma criança na pré e na pós;
- **um PDF por escola** e uma planilha Excel com todas as tabelas;
- **registro do tratamento:** o que foi corrigido ou removido dos dados, e por quê.

Funciona com qualquer teste do Tangerine **cronometrado em grade**, como nomeação de letras, leitura de palavras e de pseudopalavras, aplicado em duas fases. Para outro teste desse tipo, você só edita as **células de parâmetros**.

---

## 1. Instalação

Requer Python 3.10 ou mais recente.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |    Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Estrutura

```
tangerine-analise-pre-pos/
├── notebooks/
│   ├── tratamento_tangerine.ipynb   # 1º: dados brutos -> base tratada
│   └── analise_tangerine.ipynb      # 2º: base tratada -> estatísticas, gráficos e PDFs
├── src/tangerine/
│   ├── tratamento.py                # funções do tratamento
│   └── analise.py                   # funções da análise
├── data/raw/                        # coloque aqui as exportações (não vão para o Git)
├── ferramentas/verificar.py         # roda os notebooks sem Jupyter e compara saídas (para quem altera o código)
├── docs/                            # decisões de projeto e pendências
├── CLAUDE.md                        # contexto para continuar o desenvolvimento com o Claude Code
├── requirements.txt
└── README.md
```

As pastas `data/processed/` e `reports/` são criadas na primeira execução. O `.gitignore` impede que dados ou relatórios sejam enviados ao GitHub.

## 3. Passo a passo

### 3.1 Exporte os dados

No Tangerine, exporte **um arquivo `.xlsx` por fase** (pré e pós), com todas as colunas do formulário, e coloque os dois em `data/raw/`.

Não tem problema se a exportação da pós também trouxer as aplicações da pré: elas são reconhecidas pelo `_id` e retiradas.

### 3.2 Configure e rode o tratamento

Abra `notebooks/tratamento_tangerine.ipynb` e edite **só a primeira célula de código (PARÂMETROS)**:

| Parâmetro | O que é |
|---|---|
| `COLETA` | Prefixo dos arquivos de saída. Use um nome por coleta (ex.: `"escolaX_2025"`) para não sobrescrever outras. |
| `ARQUIVOS` | Caminho dos arquivos da pré e da pós, relativo à pasta do projeto. |
| `DIR_SAIDA` | Onde salvar a base tratada (padrão: `data/processed`). |
| `CAMPOS` | Em que coluna do arquivo bruto está cada informação: id da aplicação, início, escola, turma, código, nome da criança etc. `comentarios` e `avaliador` são opcionais. |
| `MEDIDAS_BRUTAS` | Um bloco por teste (veja abaixo). |
| `ROTULO_OUTRO` | Texto que o formulário usa quando a criança não está na lista da turma (padrão: `"Outro Estudante"`). |
| `TAXA_MAX` | Itens por minuto acima dos quais o escore é considerado erro de coleta (padrão: 150). |
| `PADRAO_TESTE_*` | Expressões regulares que reconhecem aplicações de teste do tablet, pelo nome digitado ou pelo comentário. Inclua os nomes que a equipe usa nos testes. |
| `PADRAO_RETESTE` | Comentário que indica aplicação refeita; o reteste passa a valer. |
| `PADRAO_COMENTARIO_INFORMATIVO` / `PADRAO_ALERTA_COLETA` | Quais comentários não precisam de revisão e quais sugerem problema de coleta. |
| `RETESTE_PARCIAL` | **Opcional** (`None` desliga). Reteste em que só uma medida foi refeita: as outras daquela aplicação não valem. |
| `VERSOES_CARTELA` | **Opcional** (`None` desliga). Versões da cartela de uma medida (ex.: letras maiúsculas e minúsculas), lidas do comentário. |
| `MOTIVOS_REMOCAO` | Situações que tiram a medida da base, como erro de coleta. |

**`MEDIDAS_BRUTAS`**: o nome da chave (ex.: `"palavras"`) é o nome da medida em todas as saídas.

```python
MEDIDAS_BRUTAS = {
    "palavras": {
        "item": "words_{i}",            # colunas da grade: words_1, words_2, ...
        "n_itens": 64,                  # nº de itens do teste
        "duracao_s": 60,                # duração em segundos
        "corretos": "words.number_of_items_correct",     # resumo do Tangerine
        "tentados": "words.number_of_items_attempted",
        "tempo_restante": "words.time_remaining",
        "autostop": "words.gridAutoStopped",
    },
}
```

Rode o notebook inteiro (**Run All**).

- **Se uma coluna do mapeamento não existir**, o notebook para logo no início e lista quais são.
- **Comentários para revisar:** na **seção 4**, leia a tabela de comentários que nenhuma regra usou. Os que sugerem problema de coleta aparecem primeiro. Se algum indicar teste refeito ou interrompido, ajuste os padrões ou trate o caso e rode de novo.

### 3.3 Configure e rode a análise

Abra `notebooks/analise_tangerine.ipynb` e edite a célula de **PARÂMETROS**:

| Parâmetro | O que é |
|---|---|
| `COLETA` | **O mesmo** do tratamento. |
| `DIR_DADOS` / `DIR_RELATORIOS` | Onde está a base tratada e onde salvar os relatórios. |
| `TITULO` | Título que aparece nos PDFs. |
| `METRICA` | `"corretos"`: itens corretos no tempo do teste. `"por_minuto"`: taxa por minuto, que extrapola para quem terminou antes do tempo. |
| `GRAFICO_PAREADO` | `True`/`False`: página com o gráfico pré × pós por criança. |
| `MEDIDA_COM_VERSAO` | A mesma medida de `VERSOES_CARTELA` no tratamento, ou `None`. |
| `MEDIDAS` | Uma entrada por medida, **com os mesmos nomes de `MEDIDAS_BRUTAS`**: `titulo`, `unidade` (no plural, para os eixos), `max` (= `n_itens`), `bin` (largura das faixas do histograma) e `passo_eixo` (marcas do eixo). |

Rode o notebook inteiro.

### 3.4 Sem abrir o Jupyter (opcional)

```bash
cd notebooks
jupyter nbconvert --to notebook --execute --inplace tratamento_tangerine.ipynb
jupyter nbconvert --to notebook --execute --inplace analise_tangerine.ipynb
```

## 4. Saídas

**Tratamento** (`data/processed/`):

| Arquivo | Conteúdo |
|---|---|
| `<COLETA>_avaliacoes_tratado.csv` | Uma linha por criança e fase, só com códigos. Por medida: `_corretos`, `_por_minuto`, `_status` e `_id_origem` (aplicação usada). |
| `<COLETA>_gabarito_alunos.xlsx` | ⚠️ Código → nome, escola e turma. Diz se o código veio do Tangerine ou foi criado pelo notebook. |
| `<COLETA>_casos_removidos.xlsx` | ⚠️ O que saiu da base e por quê. |
| `<COLETA>_resumo_erros_tratamentos.xlsx` | Erros encontrados e tratamentos, geral e por escola/turma, sem nomes. |

**Análise** (`reports/<COLETA>/`):

| Arquivo | Conteúdo |
|---|---|
| `<COLETA>_<escola>.pdf` | Capa com a tabela por turma → qualidade dos dados → gráfico pareado da escola → por turma, 1 página por medida + o gráfico pareado da turma. |
| `<COLETA>_estatisticas_turmas.xlsx` | Abas `estatisticas` (inclui os testes), `erros_tratamentos` e `versao_<medida>` (se houver versões). |
| `graficos/<escola>/*.png` | Os gráficos em imagem, para usar em apresentações. |

## 5. O que o tratamento faz

1. **Limpeza:** remove aplicações da pré repetidas na exportação da pós e `_id` duplicados; corrige acentos corrompidos (`ColÃ©gio` → `Colégio`) e espaços extras; separa os testes do tablet.
2. **Código da criança (`aluno_id`):** usa o código da lista da turma. Para "Outro Estudante", procura o nome digitado na lista; se não achar, cria um código anônimo `NB_xxxxxxxx`, que não expõe o nome e é o mesmo nas duas fases.
3. **Escore:** é recalculado a partir da grade (nº de `1`). Cada medida recebe um status:
   - `ok`;
   - `ok_divergente`: a grade é diferente do resumo do Tangerine, e vale a grade;
   - `resumo`: a grade se perdeu, e vale o resumo;
   - `autostop`: o escore é 0;
   - status inválidos: não realizado, último item não marcado, tempo implausível. Nesses casos a medida sai da base e vai para os casos removidos, e as outras medidas da aplicação ficam.
4. **Uma linha por criança e fase:** vale o reteste. Se não houver reteste, vale a **1ª** aplicação na pré e a **última** na pós.

## 6. Como ler a análise

- **Turma final:** a da pós. Quem mudou de turma aparece na turma nova.
- **Cobertura:**
  - **com par:** escore válido nas duas fases;
  - **sem par:** escore válido em só uma fase;
  - **sem escore nas duas fases.**

  Zero é escore válido.
- **Estatísticas e testes:** usam **só as crianças com par**. Os gráficos mostram também as sem par, com marcadores vazados.
- **Teste t pareado:** testa se a média das diferenças (pós − pré) é zero. Supõe diferenças aproximadamente normais, o que é pouco confiável em turmas pequenas ou com muitos zeros.
- **Wilcoxon pareado:** não exige normalidade. Diferenças iguais a zero são descartadas.
- **d pareado:** tamanho do efeito (~0,2 pequeno, ~0,5 médio, ~0,8 grande).
- **Holm:** os p-valores são ajustados por medida, juntando todas as turmas num grupo e todas as escolas em outro.
- **Causa:** um p pequeno mostra que houve mudança entre a pré e a pós, **não** que ela foi causada pela intervenção. Para isso seria preciso um grupo de comparação.

## 7. Privacidade (LGPD)

- Os dados são de crianças. **Nunca** envie ao Git os arquivos de `data/` ou `reports/`. O `.gitignore` já bloqueia esses arquivos e qualquer `.xlsx` ou `.csv`.
- O gabarito e os casos removidos contêm **nomes**: guarde-os em local seguro.
- Os relatórios e a base tratada usam só o `aluno_id`.
- **Antes de dar commit em um notebook, limpe as saídas** (*Edit → Clear All Outputs*). As saídas podem mostrar códigos e comentários das aplicações.

## 8. Limitações

- **Duas fases fixas:** pré e pós. Uma terceira fase exige mudar o código.
- **Formato da grade:** os testes precisam ser grades com `1` (correto), `0` (incorreto) e `.` (não alcançado). Questionários sem tempo, como compreensão com poucas perguntas, não se encaixam.
- **Rótulo do eixo:** os eixos dizem "em 1 min". Se seu teste tiver outra duração, ajuste `ROTULO_METRICA` em `src/tangerine/analise.py`.

## 9. Problemas comuns

| Mensagem | Solução |
|---|---|
| `KeyError: ... coluna(s) do mapeamento não existem no arquivo` | Corrija `CAMPOS` / `MEDIDAS_BRUTAS` com os nomes de coluna da sua exportação. |
| `FileNotFoundError` na análise | Rode o tratamento antes, com o mesmo `COLETA`. |
| `KeyError: '<medida>_corretos'` na análise | Os nomes em `MEDIDAS` precisam ser iguais aos de `MEDIDAS_BRUTAS`. |
| `StopIteration` na primeira célula de código | O notebook não achou a pasta `src/tangerine/`. Abra-o de dentro da pasta do projeto, sem mover `notebooks/` nem `src/`. |

## 10. Para quem vai alterar o código

- **Contexto do projeto e convenções:** `CLAUDE.md`. O Claude Code lê esse arquivo automaticamente ao abrir a pasta, e ele também serve de guia para pessoas.
- **Por que cada regra é como é:** `docs/DECISOES.md`.
- **O que está pronto e o que falta:** `docs/PENDENCIAS.md`.
- **Verificar que uma mudança não alterou resultados.** São necessários dados em `data/raw/`.
  ```bash
  python ferramentas/verificar.py --referencia   # antes de mudar
  python ferramentas/verificar.py                # depois: roda e compara todas as tabelas
  python ferramentas/verificar.py --limpar       # antes do commit: apaga as saídas dos notebooks
  ```
  As saídas ficam em `.verificacao/`, que não vai para o Git.
