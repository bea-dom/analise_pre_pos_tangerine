"""Tratamento das exportações do Tangerine para a análise pré × pós.

Fluxo (chamado pelo notebook `tratamento_tangerine.ipynb`):
    carregar -> remover_copias -> corrigir_textos -> separar_testes -> atribuir_aluno
    -> marcar_retestes -> [marcar_versao] -> pontuar -> remover_erros_coleta -> consolidar -> gabarito

Nenhuma regra é específica de uma coleta: o que depende da coleta (reteste parcial, versões da
cartela de uma medida, padrões de comentário) chega como parâmetro do notebook e pode ser desligado.

Todas as funções trabalham com nomes de coluna padronizados (ver `padronizar`), então só o
mapeamento de campos depende do formato do arquivo bruto.
"""
import hashlib
import re
import unicodedata

import numpy as np
import pandas as pd

FASES = ("pré", "pós")
CAMPOS_OBRIGATORIOS = ("id_aplicacao", "inicio_ms", "escola", "turma", "aluno_codigo", "aluno_nome", "nome_digitado")
CAMPOS_OPCIONAIS = ("comentarios", "avaliador")
CAMPOS_MEDIDA = ("corretos", "tentados", "tempo_restante", "autostop")
CAMPOS_TEXTO = ("escola", "turma", "aluno_nome", "nome_digitado", "comentarios", "avaliador")
PADRAO_MOJIBAKE = r"Ã|Â"

# Catálogo de erros/tratamentos: código -> (erro, como foi encontrado, tratamento, unidade).
# Cada etapa registra ocorrências com esses códigos; o resumo de erros sai delas.
CATALOGO = {
    "copia_pre_na_pos": ("Aplicação da pré repetida na exportação da pós", "_id da pós que já existe na pré",
                         "Removida da pós (vale a versão da pré)", "aplicações"),
    "id_repetido": ("_id repetido no mesmo arquivo", "Contagem de _id", "Mantida uma linha", "aplicações"),
    "acentos": ("Acentos corrompidos (UTF-8 lido como Latin-1, ex.: 'ColÃ©gio')", "Busca por 'Ã'/'Â' nos textos",
                "Texto recodificado (latin-1 → utf-8)", "aplicações"),
    "espacos": ("Espaços duplicados ou nas pontas", "Comparação do texto com sua versão normalizada",
                "Espaços removidos (coringas SKIPPED/999/ORIGINAL_VALUE mantidos)", "aplicações"),
    "teste_tablet": ("Registro de teste do tablet (não é aluno)", "Nome digitado ou comentário seguem PADRAO_TESTE_*",
                     "Removido (casos removidos)", "aplicações"),
    "outro_reconciliado": ("'Outro Estudante' que está na lista da turma", "Nome digitado = nome da lista (sem acento/caixa)",
                           "aluno_id = código da lista (gabarito: original_reconciliado)", "aplicações"),
    "outro_criado": ("'Outro Estudante' fora da lista (código do Tangerine é o mesmo para crianças diferentes)",
                     "Rótulo 'Outro Estudante' sem nome correspondente na lista",
                     "aluno_id NB_ criado a partir do nome (gabarito: criado_notebook)", "aplicações"),
    "reteste": ("Aplicação refeita (reteste)", "Comentário com PADRAO_RETESTE",
                "Na escolha da aplicação que vale, o reteste tem prioridade", "aplicações"),
    "autostop": ("Grade parou sozinha (autostop: a criança errou os primeiros itens)", "Campo autostop = True",
                 "Escore = 0 (o resumo do Tangerine pode vir SKIPPED)", "medidas"),
    "ok_divergente": ("Grade diferente do escore-resumo do Tangerine", "Nº de '1' na grade ≠ resumo",
                      "Vale a contagem da grade", "medidas"),
    "grade_perdida": ("Grade de itens perdida na exportação (só 999)", "Grade sem valores 1/0/.",
                      "Sem dado por item: vale o escore-resumo do Tangerine (0 se autostop)", "medidas"),
    "invalido_reteste_parcial": ("Medida não refeita num reteste parcial (só outra medida foi refeita)",
                                 "Comentário com RETESTE_PARCIAL['padrao']",
                                 "Medida dessa aplicação desconsiderada (vale a outra aplicação da criança)", "medidas"),
    "invalido_ultimo_item": ("Último item lido não marcado (escore negativo)", "Resumo < 0 e grade sem itens não alcançados",
                             "Medida retirada (casos removidos); as outras medidas da aplicação mantidas", "medidas"),
    "invalido_tempo_implausivel": ("Tempo implausível (minuto encerrado logo no início)", "Taxa > TAXA_MAX itens/min",
                                   "Medida retirada (casos removidos); as outras medidas da aplicação mantidas", "medidas"),
    "nao_realizado": ("Teste não realizado", "Tempo restante = duração, ou resumo SKIPPED sem autostop",
                      "Medida retirada (casos removidos); as outras medidas da aplicação mantidas", "medidas"),
    "multiplas_aplicacoes": ("Criança avaliada mais de uma vez na fase", "aluno_id repetido na fase",
                             "1 linha por criança: reteste; senão 1ª aplicação (pré) / última (pós)",
                             "aplicações excedentes"),
    "versao_nao_informada": ("Versão da cartela não informada", "Comentário sem nenhum padrão de VERSOES_CARTELA",
                             "versao_<medida> = 'não informada'", "crianças"),
    "comentario_alerta": ("Comentário sugere problema de coleta", "Comentário com PADRAO_ALERTA_COLETA",
                          "Não tratado automaticamente: revisar (seção 4 do notebook de tratamento)", "aplicações"),
}


# rótulos curtos (para o relatório em PDF)
ROTULO_CURTO = {
    "copia_pre_na_pos": "Cópia da pré na exportação da pós", "id_repetido": "_id repetido",
    "acentos": "Acentos corrompidos", "espacos": "Espaços extras", "teste_tablet": "Teste do tablet (removido)",
    "outro_reconciliado": "'Outro Estudante' ligado à lista", "outro_criado": "'Outro Estudante' com código NB_",
    "reteste": "Reteste", "autostop": "Autostop (escore 0)", "ok_divergente": "Grade ≠ resumo (vale a grade)",
    "grade_perdida": "Grade perdida (vale o resumo)", "invalido_reteste_parcial": "Não refeita em reteste parcial",
    "invalido_ultimo_item": "Último item não marcado (retirada)",
    "invalido_tempo_implausivel": "Tempo implausível (retirada)", "nao_realizado": "Teste não realizado (retirada)",
    "multiplas_aplicacoes": "Mais de uma aplicação na fase", "versao_nao_informada": "Versão da cartela não informada",
    "comentario_alerta": "Comentário: possível erro de coleta",
}


def ocorrencias(df, mascara, fase, codigo, medida=""):
    """Uma linha por caso (sem nomes): usada no resumo de erros geral e por escola/turma."""
    x = df.loc[mascara]
    return pd.DataFrame({"codigo": codigo, "fase": fase, "medida": medida, "_id": x["id_aplicacao"].values,
                         "aluno_id": x["aluno_id"].values if "aluno_id" in x else None,
                         "escola": x["escola"].values, "turma": x["turma"].values})


# ---------------------------------------------------------------- carregamento e mapeamento
def _colunas_item(cfg):
    return [cfg["item"].format(i=i) for i in range(1, cfg["n_itens"] + 1)]


def padronizar(bruto, campos, medidas, nome_base):
    """Seleciona e renomeia só as colunas essenciais; erro claro se alguma faltar no arquivo."""
    esperadas = {f"CAMPOS['{k}']": campos.get(k) for k in CAMPOS_OBRIGATORIOS}
    for m, cfg in medidas.items():
        esperadas |= {f"MEDIDAS_BRUTAS['{m}']['{k}']": cfg[k] for k in CAMPOS_MEDIDA}
        esperadas |= {f"MEDIDAS_BRUTAS['{m}'] item {i}": c for i, c in enumerate(_colunas_item(cfg), 1)}
    faltam = [f"{param} -> '{col}'" for param, col in esperadas.items() if not col or col not in bruto.columns]
    if faltam:
        lista = "\n  ".join(faltam[:15]) + (f"\n  ... e mais {len(faltam) - 15}" if len(faltam) > 15 else "")
        raise KeyError(f"{nome_base}: {len(faltam)} coluna(s) do mapeamento não existem no arquivo:\n  {lista}\n"
                       f"Ajuste CAMPOS / MEDIDAS_BRUTAS na célula de parâmetros.")

    df = pd.DataFrame({k: bruto[campos[k]] for k in CAMPOS_OBRIGATORIOS})
    ausentes = [k for k in CAMPOS_OPCIONAIS if not campos.get(k) or campos[k] not in bruto.columns]
    for k in CAMPOS_OPCIONAIS:
        df[k] = np.nan if k in ausentes else bruto[campos[k]]
    blocos = [df]
    for m, cfg in medidas.items():
        blocos.append(pd.DataFrame({f"{m}.{k}": bruto[cfg[k]] for k in CAMPOS_MEDIDA}))
        itens = bruto[_colunas_item(cfg)].copy()
        itens.columns = [f"{m}.item_{i}" for i in range(1, cfg["n_itens"] + 1)]
        blocos.append(itens)
    return pd.concat(blocos, axis=1).reset_index(drop=True), ausentes


def carregar(arquivos, campos, medidas):
    """arquivos = {"pré": caminho, "pós": caminho}. Devolve {fase: DataFrame padronizado}."""
    bases = {}
    for fase in FASES:
        df, ausentes = padronizar(pd.read_excel(arquivos[fase]), campos, medidas, fase)
        for k in ausentes:
            print(f"AVISO {fase}: campo opcional '{k}' não encontrado; regras que dependem dele não serão aplicadas.")
        bases[fase] = df
    return bases


# ---------------------------------------------------------------- limpeza
def remover_copias(bases):
    """Uma linha por aplicação: remove _id repetido e, na pós, aplicações que já estão na pré."""
    oc = []
    for fase in FASES:
        rep = bases[fase]["id_aplicacao"].duplicated()
        oc.append(ocorrencias(bases[fase], rep, fase, "id_repetido"))
        bases[fase] = bases[fase][~rep]
    na_pre = bases["pós"]["id_aplicacao"].isin(bases["pré"]["id_aplicacao"])
    oc.append(ocorrencias(bases["pós"], na_pre, "pós", "copia_pre_na_pos"))
    bases["pós"] = bases["pós"][~na_pre].reset_index(drop=True)
    bases["pré"] = bases["pré"].reset_index(drop=True)
    return oc


def _corrigir_acentos(x):
    if isinstance(x, str) and re.search(PADRAO_MOJIBAKE, x):   # 'ColÃ©gio' -> 'Colégio'
        try:
            return x.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return x


def _limpar_espacos(x):
    return re.sub(r"\s+", " ", x).strip() if isinstance(x, str) else x   # coringas (SKIPPED, 999...) mantidos


def corrigir_textos(bases):
    oc = []
    for fase in FASES:
        df = bases[fase]
        acentos = pd.Series(False, index=df.index)
        espacos = pd.Series(False, index=df.index)
        for c in CAMPOS_TEXTO:
            a = df[c].map(_corrigir_acentos)
            acentos |= a.astype(str) != df[c].astype(str)
            e = a.map(_limpar_espacos)
            espacos |= e.astype(str) != a.astype(str)
            df[c] = e
        oc += [ocorrencias(df, acentos, fase, "acentos"), ocorrencias(df, espacos, fase, "espacos")]
    return oc


def normalizar(s):
    if pd.isna(s):
        return np.nan
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


# ---------------------------------------------------------------- casos removidos
def _data_hora(ms):
    return pd.to_datetime(ms, unit="ms", utc=True).tz_convert("America/Sao_Paulo").strftime("%d/%m/%Y %H:%M")


def registrar_removidos(df, mascara, fase, motivo, medida="todas",
                        o_que_saiu="aplicação inteira", detalhe=None, rotulo_outro=None):
    linhas = []
    for idx, r in df.loc[mascara].iterrows():
        nome = r.get("aluno_nome_final")
        if nome is None:
            nome = r["nome_digitado"] if r["aluno_nome"] == rotulo_outro else r["aluno_nome"]
        linhas.append({
            "fase": fase, "_id": r["id_aplicacao"], "aluno_id": r.get("aluno_id", r["aluno_codigo"]),
            "aluno_nome": nome, "escola": r["escola"], "turma": r["turma"],
            "data_hora": _data_hora(r["inicio_ms"]), "avaliador": r["avaliador"], "medida": medida,
            "o_que_saiu": o_que_saiu, "motivo": motivo,
            "detalhe": "" if detalhe is None else detalhe.loc[idx], "comentario_avaliador": r["comentarios"]})
    return linhas


def separar_testes(bases, padrao_nome, padrao_comentario, rotulo_outro):
    """Remove aplicações de teste do tablet. Devolve (linhas de casos removidos, ocorrências)."""
    removidos, oc = [], []
    for fase in FASES:
        df = bases[fase]
        m = df["nome_digitado"].astype(str).str.contains(padrao_nome, regex=True)
        m |= df["comentarios"].astype(str).str.strip().str.fullmatch(padrao_comentario)
        removidos += registrar_removidos(df, m, fase, "Registro de teste do tablet (não é aluno)",
                                         rotulo_outro=rotulo_outro)
        oc.append(ocorrencias(df, m, fase, "teste_tablet"))
        bases[fase] = df[~m].reset_index(drop=True)
    return removidos, oc


# ---------------------------------------------------------------- identificação do aluno
def codigo_anonimo(chave):
    """Código estável que não expõe o nome: mesma criança, mesmo código na pré e na pós."""
    return "NB_" + hashlib.md5(str(chave).encode("utf-8")).hexdigest()[:8]


def atribuir_aluno(bases, rotulo_outro):
    """aluno_id = código da lista; para 'Outro Estudante', o código da lista com o mesmo nome
    (reconciliado) ou um código anônimo NB_ criado aqui."""
    todas = pd.concat(bases.values())
    lista = todas[todas["aluno_nome"] != rotulo_outro]
    lista = lista.assign(chave=lista["aluno_nome"].map(normalizar))
    codigo_por_nome = lista.drop_duplicates("chave").set_index("chave")["aluno_codigo"]
    nome_por_codigo = lista.drop_duplicates("aluno_codigo").set_index("aluno_codigo")["aluno_nome"]
    oc = []
    for fase in FASES:
        df = bases[fase]
        outro = df["aluno_nome"].eq(rotulo_outro)
        chave = df["nome_digitado"].map(normalizar)
        achado = chave.map(codigo_por_nome)
        df["aluno_id"] = np.where(~outro, df["aluno_codigo"],
                         np.where(achado.notna(), achado, chave.map(codigo_anonimo)))
        df["origem_id"] = np.where(~outro, "original",
                          np.where(achado.notna(), "original_reconciliado", "criado_notebook"))
        df["aluno_nome_final"] = np.where(~outro, df["aluno_nome"],
                                 np.where(achado.notna(), achado.map(nome_por_codigo),
                                          df["nome_digitado"].astype(str).str.title()))
        oc += [ocorrencias(df, df["origem_id"].eq("original_reconciliado"), fase, "outro_reconciliado"),
               ocorrencias(df, df["origem_id"].eq("criado_notebook"), fase, "outro_criado")]
    return oc


# ---------------------------------------------------------------- comentários
NAO_INFORMADA = "não informada"


def marcar_retestes(bases, padrao_reteste, reteste_parcial=None):
    """reteste = comentário com `padrao_reteste`. reteste_parcial = reteste em que só a medida
    reteste_parcial['medida'] foi refeita (comentário com reteste_parcial['padrao']); as outras
    medidas dessa aplicação não valem. reteste_parcial=None desliga a regra."""
    oc = []
    for fase, df in bases.items():
        c = df["comentarios"].map(normalizar).fillna("")
        df["reteste"] = c.str.contains(padrao_reteste, regex=True) if padrao_reteste else False
        df["reteste_parcial"] = (df["reteste"] & c.str.contains(reteste_parcial["padrao"], regex=True)
                                 if reteste_parcial else False)
        oc.append(ocorrencias(df, df["reteste"], fase, "reteste"))
    return oc


def marcar_versao(bases, medida, versoes):
    """Coluna versao_<medida> da aplicação, a partir do comentário: o rótulo da primeira versão
    cujo padrão aparece (versoes = {rótulo: padrão}, na ordem de prioridade) ou vazio."""
    for df in bases.values():
        c = df["comentarios"].map(normalizar).fillna("")
        df[f"versao_{medida}"] = np.select([c.str.contains(p, regex=True) for p in versoes.values()],
                                           list(versoes), default=None)


def comentarios_para_revisar(bases, padroes_usados, padrao_informativo, padrao_alerta):
    """Comentários que nenhuma regra usa. Os que sugerem problema de coleta vêm primeiro."""
    linhas = []
    for fase in FASES:
        df = bases[fase]
        c = df["comentarios"].map(normalizar)
        vazio = c.isna() | c.isin(["", "skipped", "999", "original_value", "nan"])
        usado = pd.Series(False, index=df.index)
        for p in [p for p in padroes_usados if p]:
            usado |= c.fillna("").str.contains(p, regex=True)
        so_informativo = c.fillna("").str.fullmatch(padrao_informativo) if padrao_informativo else False
        sel = ~vazio & ~usado & ~so_informativo
        linhas.append(pd.DataFrame({
            "fase": fase, "_id": df.loc[sel, "id_aplicacao"], "aluno_id": df.loc[sel, "aluno_id"],
            "escola": df.loc[sel, "escola"], "turma": df.loc[sel, "turma"],
            "possivel_problema_de_coleta": c[sel].str.contains(padrao_alerta, regex=True),
            "comentario": df.loc[sel, "comentarios"]}))
    out = pd.concat(linhas, ignore_index=True)
    return out.sort_values(["possivel_problema_de_coleta", "fase"], ascending=[False, True]).reset_index(drop=True)


# ---------------------------------------------------------------- escores
def pontuar(df, medida, cfg, taxa_max, invalidar=None):
    """Escore a partir da grade (1 = correto, 0 = incorreto, . = não alcançado).

    Cria {medida}_corretos, {medida}_por_minuto e {medida}_status. Status:
    ok / ok_divergente (grade ≠ resumo; vale a grade) / resumo (grade perdida; vale o resumo) /
    autostop (escore 0) / nao_realizado / invalido_ultimo_item / invalido_tempo_implausivel /
    invalido_reteste_parcial (aplicações marcadas em `invalidar`). Os 'nao_' e 'invalido_' ficam sem escore.
    """
    m, dur = medida, cfg["duracao_s"]
    g = df[[f"{m}.item_{i}" for i in range(1, cfg["n_itens"] + 1)]].astype(str)
    uns, pontos = (g == "1").sum(axis=1), (g == ".").sum(axis=1)
    grade_ok = g.isin(["1", "0", "."]).all(axis=1)
    resumo_c = pd.to_numeric(df[f"{m}.corretos"], errors="coerce")
    resumo_t = pd.to_numeric(df[f"{m}.tentados"], errors="coerce")
    resto = pd.to_numeric(df[f"{m}.tempo_restante"], errors="coerce").fillna(0)
    auto = df[f"{m}.autostop"].astype(str).eq("True")
    resumo_skipped = df[f"{m}.corretos"].astype(str).eq("SKIPPED")

    corretos = pd.Series(np.where(grade_ok, uns, resumo_c), index=df.index, dtype="float")
    status = pd.Series(np.where(grade_ok, "ok", "resumo"), index=df.index, dtype="object")
    status[grade_ok & resumo_c.notna() & (resumo_c >= 0) & (uns != resumo_c)] = "ok_divergente"
    status[auto] = "autostop"
    status[(resto >= dur) | (resumo_skipped & ~auto)] = "nao_realizado"
    status[(resumo_c < 0) | (grade_ok & (pontos == 0) & resumo_t.isna() & ~auto)] = "invalido_ultimo_item"
    tempo_usado = (dur - resto).where(dur - resto > 0)
    status[(corretos * 60 / tempo_usado > taxa_max) & ~auto] = "invalido_tempo_implausivel"
    if invalidar is not None:
        status[invalidar] = "invalido_reteste_parcial"

    invalido = status.str.startswith(("nao_", "invalido"))
    corretos[invalido] = np.nan
    corretos[status == "autostop"] = 0
    df[f"{m}_corretos"] = corretos
    df[f"{m}_por_minuto"] = (corretos * 60 / tempo_usado).round(1)
    df[f"{m}_status"] = status
    df[f"{m}_grade_ok"] = grade_ok
    return status


def remover_erros_coleta(bases, medidas, motivos):
    """Apaga só a medida com indício de erro de coleta (status em `motivos`); a outra medida da
    aplicação fica. Se todas as medidas da aplicação têm erro, a aplicação sai inteira."""
    removidos = []
    for fase in FASES:
        df = bases[fase]
        erro = {m: df[f"{m}_status"].isin(motivos) for m in medidas}
        todas = np.logical_and.reduce(list(erro.values()))
        for m, cfg in medidas.items():
            detalhe = ("resumo Tangerine: corretos=" + df[f"{m}.corretos"].astype(str) +
                       ", tentados=" + df[f"{m}.tentados"].astype(str) +
                       ", tempo restante=" + df[f"{m}.tempo_restante"].astype(str))
            outras = [o for o in medidas if o != m]
            for idx in df.index[erro[m]]:
                escopo = (("aplicação inteira (as duas medidas com erro)" if len(medidas) == 2
                           else "aplicação inteira (todas as medidas com erro)") if todas[idx]
                          else f"só {m} ({' e '.join(outras)} mantida{'s' if len(outras) > 1 else ''})")
                removidos += registrar_removidos(df, df.index == idx, fase, motivos[df.at[idx, f"{m}_status"]],
                                                 medida=m, o_que_saiu=escopo, detalhe=detalhe)
            df.loc[erro[m], [f"{m}_corretos", f"{m}_por_minuto"]] = np.nan
            df.loc[erro[m], f"{m}_status"] = "removido_erro_coleta"
        bases[fase] = df[~todas].reset_index(drop=True)
    return removidos


# ---------------------------------------------------------------- base final e gabarito
def consolidar(df, fase, medidas, medida_versao=None):
    """Uma linha por aluno na fase. Por medida, entre as aplicações com escore válido:
    reteste primeiro; senão a 1ª aplicação (pré) ou a última (pós).
    Se medida_versao: versao_<medida> = a da aplicação escolhida para essa medida; se ela não
    informar, a da aplicação de referência; senão 'não informada'."""
    df = df.sort_values("inicio_ms")
    ref = df.drop_duplicates("aluno_id", keep="first" if fase == "pré" else "last").set_index("aluno_id")
    base = ref[["escola", "turma"]].copy()
    base["n_aplicacoes"] = df.groupby("aluno_id").size()
    ultima = df.drop_duplicates("aluno_id", keep="last").set_index("aluno_id")
    for m in medidas:
        validos = df[df[f"{m}_corretos"].notna()]
        esc = validos.sort_values(["reteste", "inicio_ms"], ascending=[False, fase == "pré"])
        esc = esc.drop_duplicates("aluno_id").set_index("aluno_id")
        for c in ("corretos", "por_minuto", "status"):
            base[f"{m}_{c}"] = esc[f"{m}_{c}"]
        base[f"{m}_id_origem"] = esc["id_aplicacao"]
        sem_valido = ~base.index.isin(esc.index)
        base.loc[sem_valido, f"{m}_status"] = ultima[f"{m}_status"]
        if m == medida_versao:
            col = f"versao_{m}"
            versao = esc[col].reindex(base.index).fillna(ref[col]).fillna(NAO_INFORMADA)
    if medida_versao:
        base[f"versao_{medida_versao}"] = versao   # última coluna
    base.insert(0, "fase", fase)
    return base.reset_index()


DESCRICAO_ORIGEM = {
    "original": "Código do arquivo original (lista da turma no Tangerine)",
    "original_reconciliado": "Código do arquivo original; em alguma fase a criança foi registrada como "
                             "'Outro Estudante' e foi ligada ao código da lista pelo nome",
    "criado_notebook": "Código criado pelo notebook (NB_...; criança fora da lista da turma)",
}


def gabarito(bases_identificadas, base_final):
    """Uma linha por aluno_id: nome, escola, turma na pré e na pós, origem do código."""
    ordem = {"original_reconciliado": 0, "original": 1, "criado_notebook": 2}
    todas = pd.concat([df.assign(fase=f) for f, df in bases_identificadas.items()])
    todas = todas.assign(_o=todas["origem_id"].map(ordem)).sort_values(["_o", "inicio_ms"])
    gab = todas.groupby("aluno_id").agg(aluno_nome=("aluno_nome_final", "first"), escola=("escola", "last"),
                                        origem_id=("origem_id", "first"))
    for fase, sufixo in (("pré", "pre"), ("pós", "pos")):
        gab[f"turma_{sufixo}"] = todas[todas["fase"] == fase].groupby("aluno_id")["turma"].last()
    fases = base_final.groupby("aluno_id")["fase"].agg(lambda f: " e ".join(sorted(f, reverse=True)))
    gab["fases_na_base_final"] = fases.reindex(gab.index).fillna("nenhuma (aplicações retiradas)")
    gab["origem_id_descricao"] = gab["origem_id"].map(DESCRICAO_ORIGEM)
    return (gab.reset_index()[["aluno_id", "aluno_nome", "escola", "turma_pre", "turma_pos", "origem_id",
                               "origem_id_descricao", "fases_na_base_final"]]
            .sort_values(["escola", "turma_pos", "turma_pre", "aluno_nome"]).reset_index(drop=True))


# ---------------------------------------------------------------- ocorrências e resumo de erros
def ocorrencias_status(bases, medidas):
    """Ocorrências dos status de escore que estão no catálogo (antes de retirar os erros de coleta)."""
    oc = []
    for fase, df in bases.items():
        for m in medidas:
            for st in df[f"{m}_status"].unique():
                if st in CATALOGO:
                    oc.append(ocorrencias(df, df[f"{m}_status"].eq(st), fase, st, medida=m))
            oc.append(ocorrencias(df, ~df[f"{m}_grade_ok"], fase, "grade_perdida", medida=m))
    return oc


def ocorrencias_multiplas(bases):
    return [ocorrencias(df, df["aluno_id"].duplicated(), fase, "multiplas_aplicacoes") for fase, df in bases.items()]


def ocorrencias_versao(base_final, medida):
    x = base_final.assign(id_aplicacao=base_final[f"{medida}_id_origem"])
    sem = x[f"versao_{medida}"].eq(NAO_INFORMADA) & x[f"{medida}_corretos"].notna()
    return [ocorrencias(x[x["fase"] == f], sem[x["fase"] == f], f, "versao_nao_informada", medida=medida)
            for f in FASES]


def ocorrencias_comentarios(revisar):
    x = revisar[revisar["possivel_problema_de_coleta"]]
    return [pd.DataFrame({"codigo": "comentario_alerta", "fase": x["fase"], "medida": "", "_id": x["_id"],
                          "aluno_id": x["aluno_id"], "escola": x["escola"], "turma": x["turma"]})]


def _descrever(t):
    cat = pd.DataFrame(CATALOGO, index=["erro", "como_foi_encontrado", "tratamento", "unidade"]).T
    return t.join(cat, on="codigo")


def resumo_erros(ocorr, nao_verificados=()):
    """Tabela geral: um erro (e medida) por linha, com casos na pré, na pós e no total.
    Inclui os erros do catálogo sem nenhum caso (verificados, mas não encontrados), exceto os de
    regras desligadas (`nao_verificados`)."""
    cont = (ocorr.groupby(["codigo", "medida", "fase"]).size().unstack("fase")
            .reindex(columns=list(FASES)).fillna(0).astype(int))
    todos = pd.MultiIndex.from_tuples([(c, "") for c in CATALOGO
                                       if c not in cont.index.get_level_values(0) and c not in nao_verificados],
                                      names=["codigo", "medida"])
    cont = pd.concat([cont, pd.DataFrame(0, index=todos, columns=list(FASES))])
    cont["total"] = cont.sum(axis=1)
    cont = cont.reset_index()
    cont["_ordem"] = cont["codigo"].map({c: i for i, c in enumerate(CATALOGO)})
    out = _descrever(cont.sort_values(["_ordem", "medida"]).drop(columns="_ordem"))
    out.insert(0, "item", range(1, len(out) + 1))
    return out[["item", "codigo", "erro", "medida", "como_foi_encontrado", "unidade", "pré", "pós", "total",
                "tratamento"]].reset_index(drop=True)


def resumo_erros_por_turma(ocorr):
    """Formato longo: escola, turma (da aplicação), erro, medida, casos na pré/pós/total."""
    t = (ocorr.fillna({"escola": "(sem escola)", "turma": "(sem turma)"})
         .groupby(["escola", "turma", "codigo", "medida", "fase"]).size().unstack("fase")
         .reindex(columns=list(FASES)).fillna(0).astype(int))
    t["total"] = t.sum(axis=1)
    t = t.reset_index()
    t["_ordem"] = t["codigo"].map({c: i for i, c in enumerate(CATALOGO)})
    t = _descrever(t.sort_values(["escola", "turma", "_ordem", "medida"]).drop(columns="_ordem"))
    return t[["escola", "turma", "codigo", "erro", "medida", "pré", "pós", "total", "tratamento"]].reset_index(drop=True)
