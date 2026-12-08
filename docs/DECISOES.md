# Decisões de projeto (e por quê)

Registro das escolhas que não são óbvias pelo código. Antes de mudar uma delas, confira o motivo aqui. Se mudar, atualize este arquivo.

## Tratamento

| Decisão | Por quê |
|---|---|
| **O escore é recalculado pela grade** (nº de `1`), e não pelo resumo do Tangerine. | O resumo diverge da grade em alguns casos (status `ok_divergente`), e a grade é o registro item a item. Quando a grade se perde (`999` ou valor fora de `1/0/.`), usa-se o resumo (status `resumo`). |
| **`autostop` = escore 0, e não ausência de escore.** | O Tangerine para o teste quando a criança erra os primeiros itens. Isso é informação: ela não leu. |
| Uma medida com **tempo implausível** (> `TAXA_MAX` itens/min) ou com o **último item não marcado** sai da base. | São sinais de erro de coleta, como o minuto encerrado logo no início ou o aplicador que esqueceu de marcar onde a criança parou. Manter esses valores distorceria as médias. A medida vai para `casos_removidos` com o motivo, para auditoria. |
| **Remove-se só a medida com erro**, e as outras medidas da aplicação ficam. | Os testes de uma aplicação são independentes. Perder a aplicação inteira por um erro em uma medida desperdiçaria dados. |
| **Reteste vale primeiro.** Sem reteste, vale a **1ª aplicação da pré** e a **última da pós**. | Na pré, a 1ª aplicação é a que reflete o estado antes da intervenção. Na pós, a última é a mais próxima do fim da intervenção. A escolha é feita **por medida**, entre as aplicações com escore válido. |
| **Reteste parcial** (opcional): só uma medida foi refeita, e as outras daquela aplicação não valem. | Numa coleta, o comentário "reteste só letras" indicava que as outras medidas não tinham sido reaplicadas a sério. A regra é genérica (`RETESTE_PARCIAL`), e `None` a desliga. |
| **Versão da cartela** (opcional) é lida do comentário e vira a coluna `versao_<medida>`. | Numa coleta, a cartela de letras foi aplicada em maiúsculas ou em minúsculas, o que pode afetar o escore. Por isso a versão é registrada e exibida, mas **não** é usada para ajustar o escore. |
| **"Outro Estudante"**: procura-se o nome digitado na lista da turma; se não houver, o código é `NB_` + md5 do nome normalizado. | Assim a mesma criança tem o mesmo código na pré e na pós, sem expor o nome. O código é determinístico entre execuções. |
| **Aplicações da pré repetidas na exportação da pós são removidas pelo `_id`.** | O Tangerine às vezes exporta o histórico inteiro. |
| A revisão de comentários é **manual e assistida**: o notebook lista os comentários que nenhuma regra usou, com os alertas primeiro. | Comentários são texto livre. Nenhuma regex cobre tudo, e um humano precisa olhar. |

## Análise

| Decisão | Por quê |
|---|---|
| **Universo = todas as crianças da base tratada.** A cobertura é dividida em com par, sem par e sem escore. | Mostra quanto da turma a análise representa. Esconder as faltas daria uma falsa impressão de completude. |
| **Estatísticas e testes usam só as crianças com par.** | A comparação pré × pós precisa ser feita dentro da mesma criança. Misturar crianças diferentes nas duas fases enviesaria a diferença. |
| As **crianças sem par aparecem nos gráficos** com marcador vazado. | A professora precisa ver todas as crianças da turma. |
| **Turma final = turma da pós.** | O relatório serve a quem está com a criança agora. |
| **`METRICA = "corretos"` por padrão** (itens lidos corretamente em 1 min). | É a medida padrão de fluência (EGRA). `por_minuto` extrapola para quem terminou antes do tempo e fica como alternativa. |
| **Teste t pareado e Wilcoxon pareado**, lado a lado. | Turmas pequenas e muitos zeros na pré violam a normalidade. O Wilcoxon é o controle, e quando os dois concordam a conclusão é mais firme. |
| **Wilcoxon com o `zero_method` padrão** (descarta diferenças zero). O nº efetivo aparece em `n Wilcoxon`. | É o comportamento padrão do scipy. Crianças com 0 → 0 não informam a direção da mudança. |
| **`d pareado = média(dif) / dp(dif)`.** | É o tamanho de efeito coerente com o teste pareado (d_z). Ele é maior que o d de Cohen entre grupos, e isso precisa ser dito ao comparar com a literatura. |
| **Holm por (medida, nível)**: todas as turmas formam uma família, e todas as escolas formam outra. | Corrige as múltiplas comparações dentro de cada pergunta ("qual turma melhorou em palavras?") sem penalizar perguntas diferentes entre si. |
| A interpretação é **sem causalidade**. | Não há grupo de comparação. Um p pequeno mostra mudança, não efeito da intervenção. O README e os PDFs dizem isso. |
| O **gráfico pareado** tem pontos por criança com linha ligando pré e pós, e boxplot e densidade ao lado. | Mostra ao mesmo tempo a distribuição e as trajetórias individuais, incluindo quem piorou. O jitter é determinístico (md5 do `aluno_id`), para que o PDF seja reprodutível. |
| A densidade (KDE) fica **em escala de contagem** (`kde_contagem`). | Assim ela fica comparável ao histograma das páginas por turma. |

## Código e pasta

| Decisão | Por quê |
|---|---|
| A lógica fica em `src/tangerine/`, e os notebooks só orquestram e mostram resultados. | Funções testáveis e reaproveitáveis, com notebooks curtos para quem não programa. |
| Tudo o que é da coleta fica na **célula `parameters`**. | Para outra coleta, edita-se só essa célula. A tag permite automatizar (`ferramentas/verificar.py`, papermill). |
| **Sem dados de exemplo no repositório.** | É LGPD: dados de crianças. Um conjunto sintético seria bem-vindo (veja `PENDENCIAS.md`). |
