"""Análise pré × pós por escola e turma: cobertura, estatísticas pareadas, gráficos e PDFs.

Chamado pelo notebook `analise_tangerine.ipynb`. Cada medida é descrita por um dicionário `cfg`:
    titulo, unidade, max (nº de itens do teste), bin (largura da faixa do histograma),
    passo_eixo (marcas do eixo); `preparar_medidas` acrescenta lim (limite do eixo) e eixo (rótulo).
"""
import hashlib
import math
import re
import unicodedata

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D

from .tratamento import CATALOGO, NAO_INFORMADA, ROTULO_CURTO

FASES = ["pré", "pós"]
TOTAL = "Escola (todas)"
ROTULO_METRICA = {
    "corretos": "{u} lidas corretamente em 1 min",
    "por_minuto": "{u} por minuto (taxa extrapolada)",
}
# paleta validada (azul/laranja distinguíveis com daltonismo); o laranja tem contraste < 3:1 com o
# branco, por isso as fases também diferem no marcador e há tabela de valores
COR = {"pré": "#257de0", "pós": "#f47230"}
MARCADOR = {"pré": "o", "pós": "s"}
TXT, TXT2, GRADE = "#191919", "#666666", "#e6e6e6"
A4 = (8.27, 11.69)


def estilo():
    plt.rcParams.update({
        "font.size": 9, "axes.titlesize": 10.5, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.labelcolor": TXT2, "axes.edgecolor": "#bdbdbd", "xtick.color": TXT2, "ytick.color": TXT2,
        "text.color": TXT, "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRADE, "grid.linewidth": 0.6, "axes.axisbelow": True,
        "legend.frameon": False, "figure.dpi": 110, "savefig.dpi": 200,
    })


def slug(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")


# ---------------------------------------------------------------- dados e cobertura
def tabela_medida(base, gab, medida, metrica):
    """Uma linha por criança da base tratada (universo), com escore pré/pós, situação em cada fase
    (válido / sem escore / não avaliada), cobertura e escola/turma final."""
    assert not base.duplicated(["aluno_id", "fase"]).any(), "base deveria ter 1 linha por criança e fase"
    alunos = pd.Index(sorted(base["aluno_id"].unique()), name="aluno_id")
    col = f"{medida}_{metrica}"
    larga = base.set_index(["aluno_id", "fase"])[col].unstack("fase").reindex(index=alunos, columns=FASES)
    avaliada = (base.assign(v=True).set_index(["aluno_id", "fase"])["v"].unstack("fase")
                .reindex(index=alunos, columns=FASES).fillna(False).astype(bool))
    for f in FASES:
        larga[f"situação {f}"] = np.where(larga[f].notna(), "válido",
                                 np.where(avaliada[f], "sem escore", "não avaliada"))
    n = larga[FASES].notna().sum(axis=1)
    larga["cobertura"] = n.map({2: "com par", 1: "sem par", 0: "sem escore nas duas fases"})
    larga["pareado"] = n == 2
    g = gab.set_index("aluno_id")
    larga["escola"] = g["escola"]
    larga["turma_final"] = g["turma_pos"].fillna(g["turma_pre"])   # quem mudou de turma: vale a da pós
    faltando = larga[larga["escola"].isna() | larga["turma_final"].isna()]
    assert faltando.empty, f"crianças sem escola/turma no gabarito: {list(faltando.index)}"
    return larga


def cobertura(t):
    sem_par = t[t["cobertura"] == "sem par"]
    so_pre = sem_par["pré"].notna()
    faltante = np.where(so_pre, sem_par["situação pós"], sem_par["situação pré"])
    return {
        "total crianças": len(t),
        "com par": int((t["cobertura"] == "com par").sum()),
        "sem par": len(sem_par),
        "sem escore nas duas fases": int((t["cobertura"] == "sem escore nas duas fases").sum()),
        "sem par: só pré": int(so_pre.sum()),
        "sem par: só pós": int((~so_pre).sum()),
        "sem par: fase faltante avaliada sem escore": int((faltante == "sem escore").sum()),
        "sem par: fase faltante não avaliada": int((faltante == "não avaliada").sum()),
    }


def estatisticas(t):
    """n, médias, medianas, Δ (pós − pré) e quantas melhoraram/pioraram, só com as crianças com par."""
    p = t.loc[t["pareado"]]
    if len(p) == 0:
        return {"n pareado": 0}
    pre, pos = p["pré"], p["pós"]
    return {"n pareado": len(p),
            "média pré": pre.mean(), "média pós": pos.mean(), "Δ média": pos.mean() - pre.mean(),
            "mediana pré": pre.median(), "mediana pós": pos.median(), "Δ mediana": pos.median() - pre.median(),
            "melhoraram": int((pos > pre).sum()), "iguais": int((pos == pre).sum()), "pioraram": int((pos < pre).sum())}


def testes_pareados(t, alfa=0.05):
    """Teste t pareado e Wilcoxon pareado (postos sinalizados) com as crianças com par.
    Diferença = pós − pré. d = média das diferenças ÷ desvio-padrão das diferenças (d de Cohen pareado).
    Wilcoxon: diferenças iguais a zero são descartadas (método padrão de Wilcoxon)."""
    p = t.loc[t["pareado"]]
    dif = (p["pós"] - p["pré"]).to_numpy(dtype=float)
    r = {"t": np.nan, "gl": np.nan, "p teste t": np.nan, "Δ média IC95 inf": np.nan, "Δ média IC95 sup": np.nan,
         "d pareado": np.nan, "Wilcoxon W": np.nan, "p Wilcoxon": np.nan, "n Wilcoxon (dif ≠ 0)": int((dif != 0).sum())}
    if len(dif) >= 2 and dif.std(ddof=1) > 0:
        tt = stats.ttest_rel(p["pós"], p["pré"])
        ic = tt.confidence_interval(1 - alfa)
        r.update({"t": tt.statistic, "gl": len(dif) - 1, "p teste t": tt.pvalue,
                  "Δ média IC95 inf": ic.low, "Δ média IC95 sup": ic.high,
                  "d pareado": dif.mean() / dif.std(ddof=1)})
    if (dif != 0).sum() >= 1:
        w = stats.wilcoxon(dif)
        r.update({"Wilcoxon W": w.statistic, "p Wilcoxon": w.pvalue})
    return r


def holm(p):
    """Correção de Holm para comparações múltiplas (p ajustado; NaN fica NaN)."""
    p = pd.Series(p, dtype=float)
    v = p.dropna().sort_values()
    m = len(v)
    aj = np.minimum(1, np.maximum.accumulate(v.to_numpy() * (m - np.arange(m))))
    return pd.Series(aj, index=v.index).reindex(p.index)


def tabela_geral(dados, metrica):
    linhas = []
    for m, t in dados.items():
        for (esc, tur), g in t.groupby(["escola", "turma_final"]):
            linhas.append({"medida": m, "métrica": metrica, "escola": esc, "turma": tur, "nível": "turma",
                           **cobertura(g), **estatisticas(g), **testes_pareados(g)})
        for esc, g in t.groupby("escola"):
            linhas.append({"medida": m, "métrica": metrica, "escola": esc, "turma": TOTAL, "nível": "escola",
                           **cobertura(g), **estatisticas(g), **testes_pareados(g)})
    est = pd.DataFrame(linhas)
    # Holm dentro de cada medida e nível: todas as turmas juntas; todas as escolas juntas
    for teste in ("p teste t", "p Wilcoxon"):
        est[f"{teste} (Holm)"] = est.groupby(["medida", "nível"])[teste].transform(holm)
    soma = est[["com par", "sem par", "sem escore nas duas fases"]].sum(axis=1)
    assert (soma == est["total crianças"]).all(), "as três contagens não somam o total"
    for m, t in dados.items():
        tot = est[(est["medida"] == m) & (est["turma"] == TOTAL)]["total crianças"].sum()
        assert tot == len(t), (m, tot, len(t))
    return est


# ---------------------------------------------------------------- eixos
def preparar_medidas(medidas, metrica, dados):
    """Limite do eixo: o máximo do teste; com `por_minuto`, sobe até a faixa do maior valor observado."""
    for m, cfg in medidas.items():
        vmax = dados[m][FASES].max().max()
        cfg["lim"] = cfg["max"] if pd.isna(vmax) or vmax <= cfg["max"] else \
            int(math.ceil(vmax / cfg["bin"]) * cfg["bin"])
        cfg["eixo"] = ROTULO_METRICA[metrica].format(u=cfg["unidade"].capitalize())
        cfg["vmax"] = vmax
    return medidas


def marcas(cfg):
    m = list(np.arange(0, cfg["lim"] + 0.001, cfg["passo_eixo"]))
    return m if m[-1] == cfg["lim"] else m + [cfg["lim"]]


def faixas(cfg):
    # bordas 0, bin, ..., lim; a última faixa é fechada à direita, então o valor máximo entra nela
    return np.arange(0, cfg["lim"] + 0.001, cfg["bin"])


def _eixo_y(ax, cfg):
    ax.set_ylim(-0.03 * cfg["lim"], cfg["lim"] * 1.06)   # folga para o marcador no valor máximo
    ax.set_yticks(marcas(cfg))


# ---------------------------------------------------------------- gráficos
def fmt(x):
    return "—" if x is None or pd.isna(x) else f"{x:.1f}".replace(".", ",")


def fmt_delta(x):
    return "—" if x is None or pd.isna(x) else ("+" if x > 0 else "") + fmt(x)


def ordenar(t):
    """Crianças com ao menos um escore válido, pelo escore da pré (empate: pós); só-pós no fim."""
    p = t[t[FASES].notna().any(axis=1)]
    return p.sort_values(["pré", "pós"], na_position="last").reset_index()


def _rotulos_sem_par(ax, p):
    for i, lab in enumerate(ax.get_xticklabels()):
        if not p["pareado"].iloc[i % len(p)]:
            lab.set_color("#9a9a9a"); lab.set_fontstyle("italic")


def _legenda_fases(ax, p, linha=True):
    h = [Line2D([], [], color=COR[f], marker=MARCADOR[f], markersize=5, linewidth=2 if linha else 0,
                markeredgecolor="white", label=f"{f.capitalize()}-intervenção") for f in FASES]
    if not p["pareado"].all():
        h.append(Line2D([], [], linestyle="none", label="* sem par: só a fase com escore aparece"))
    ax.legend(handles=h, loc="upper left", ncols=3, fontsize=7.5)


def grafico_perfil(ax, p, cfg):
    x = np.arange(len(p))
    for fase in FASES:
        y = p[fase].to_numpy(dtype=float)
        ax.fill_between(x, np.nan_to_num(y), where=~np.isnan(y), color=COR[fase], alpha=0.18, linewidth=0)
        ax.plot(x, y, color=COR[fase], linewidth=2, marker=MARCADOR[fase], markersize=4.5,
                markeredgecolor="white", markeredgewidth=0.8, clip_on=False, zorder=3)
    ax.set_xticks(x, [a if par else f"{a}*" for a, par in zip(p["aluno_id"], p["pareado"])],
                  rotation=90, fontsize=6.5)
    _rotulos_sem_par(ax, p)
    ax.set_xlim(-0.5, len(p) - 0.5)
    _eixo_y(ax, cfg)
    ax.set_ylabel(cfg["eixo"])
    ax.set_xlabel("Criança (aluno_id), ordenada pelo escore da pré")
    ax.set_title(f"1. Perfil por criança: {cfg['unidade']}, pré e pós")
    _legenda_fases(ax, p)


def grafico_dispersao(ax, p, cfg):
    n = len(p)
    rot = [f"{a}.{s}" + ("" if par else "*") for s in ("pre", "pos") for a, par in zip(p["aluno_id"], p["pareado"])]
    for k, fase in enumerate(FASES):   # NaN = fase ausente: o espaço fica em branco
        ax.scatter(np.arange(k * n, (k + 1) * n), p[fase], s=34, color=COR[fase], marker=MARCADOR[fase],
                   edgecolors="white", linewidths=0.8, zorder=3, clip_on=False)
    ax.axvline(n - 0.5, color="#bdbdbd", linewidth=1, linestyle=(0, (3, 3)))
    ax.set_xticks(np.arange(2 * n), rot, rotation=90, fontsize=5.5 if n > 15 else 6.5)
    _rotulos_sem_par(ax, p)
    ax.set_xlim(-0.8, 2 * n - 0.2)
    _eixo_y(ax, cfg)
    ax.set_ylabel(cfg["eixo"])
    ax.set_xlabel("Crianças na pré (aluno_id.pre) e, na mesma ordem, na pós (aluno_id.pos)")
    ax.set_title(f"2. Dispersão: {cfg['unidade']} de cada criança na pré e na pós")
    _legenda_fases(ax, p, linha=False)


def kde_contagem(valores, grade, largura_bin):
    """Densidade gaussiana refletida em 0 (escore não é negativo), escalada para nº de crianças."""
    v = np.asarray(valores, dtype=float)
    if len(v) < 2:
        return np.zeros_like(grade)
    h = max(1.06 * v.std(ddof=1) * len(v) ** (-1 / 5), largura_bin)
    z = lambda c: np.exp(-0.5 * ((grade[:, None] - c[None, :]) / h) ** 2).sum(axis=1)
    return (z(v) + z(-v)) / (len(v) * h * np.sqrt(2 * np.pi)) * len(v) * largura_bin


def grafico_distribuicao(ax, p, cfg, est):
    grade = np.linspace(0, cfg["lim"], 400)
    handles = []
    n = est.get("n pareado", 0)
    for fase in FASES:
        v = p[fase].dropna()
        assert len(v) == 0 or v.max() <= cfg["lim"], "escore fora do eixo"
        ax.hist(v, bins=faixas(cfg), color=COR[fase], alpha=0.22, edgecolor="white", linewidth=1)
        ax.plot(grade, kde_contagem(v, grade, cfg["bin"]), color=COR[fase], linewidth=2)
        handles.append(Line2D([], [], color=COR[fase], linewidth=2, label=f"{fase.capitalize()}: {len(v)} escores exibidos"))
        if n:
            ax.axvline(est[f"média {fase}"], color=COR[fase], linewidth=1.3)
            ax.axvline(est[f"mediana {fase}"], color=COR[fase], linewidth=1.3, linestyle=(0, (4, 3)))
    ax.set_xlim(0, cfg["lim"])
    ax.set_xticks(marcas(cfg))
    ax.set_ylim(bottom=0)
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.set_xlabel(f"{cfg['eixo']} (faixas de {cfg['bin']}; a última inclui {cfg['lim']})")
    ax.set_ylabel("Nº de crianças")
    ax.set_title(f"3. Distribuição: quantas crianças leem cada quantidade de {cfg['unidade']}")
    if n:
        handles += [Line2D([], [], color=TXT2, linewidth=1.3, label=f"média — só crianças com par (n={n})"),
                    Line2D([], [], color=TXT2, linewidth=1.3, linestyle=(0, (4, 3)),
                           label=f"mediana — só crianças com par (n={n})")]
    ax.legend(handles=handles, loc="upper right", fontsize=7.5)


def tabela_estatisticas(ax, est):
    ax.axis("off")
    dados = [["Média", fmt(est.get("média pré")), fmt(est.get("média pós")), fmt_delta(est.get("Δ média"))],
             ["Mediana", fmt(est.get("mediana pré")), fmt(est.get("mediana pós")), fmt_delta(est.get("Δ mediana"))]]
    t = ax.table(cellText=dados, colLabels=[f"n pareado = {est.get('n pareado', 0)}", "Pré", "Pós", "Δ (pós − pré)"],
                 loc="center", cellLoc="center", colWidths=[0.22, 0.18, 0.18, 0.2])
    t.auto_set_font_size(False); t.set_fontsize(9); t.scale(1, 1.35)
    for (r, c), cel in t.get_celld().items():
        cel.set_edgecolor(GRADE)
        if r == 0:
            cel.set_text_props(weight="bold", color=TXT)
            if c in (1, 2):
                cel.set_facecolor({1: "#e3eefb", 2: "#fde8dd"}[c])
        if c == 0:
            cel.set_text_props(weight="bold")


# ---------------------------------------------------------------- páginas e relatórios
def texto_cobertura(c):
    return (f"{c['com par']} com par · {c['sem par']} sem par (aparecem só na fase com escore) · "
            f"{c['sem escore nas duas fases']} sem escore nas duas fases · total {c['total crianças']}")


def pagina_turma(t, escola, turma, medida, cfg, dir_graf, nota=None):
    """Salva os 3 PNGs da turma/medida e devolve a página A4 do PDF (ou None se não há escore)."""
    g = t[(t["escola"] == escola) & (t["turma_final"] == turma)]
    p = ordenar(g)
    if len(p) == 0:
        return None
    est, cob = estatisticas(g), cobertura(g)
    titulo = f"{escola} · Turma {turma} · {cfg['titulo']}"
    pasta = dir_graf / slug(escola)
    pasta.mkdir(parents=True, exist_ok=True)

    for i, desenhar in enumerate([grafico_perfil, grafico_dispersao], start=1):
        f, ax = plt.subplots(figsize=(10, 4.8))
        desenhar(ax, p, cfg)
        f.suptitle(titulo, x=0.01, ha="left", fontsize=11, color=TXT)
        f.text(0.01, 0.915, texto_cobertura(cob) + (f"\n{nota}" if nota else ""), fontsize=8, color=TXT2, va="top")
        f.tight_layout(rect=(0, 0, 1, 0.88 if nota else 0.93))
        f.savefig(pasta / f"{slug(turma)}_{medida}_{i}.png", facecolor="white"); plt.close(f)
    f, (ax, axt) = plt.subplots(2, 1, figsize=(10, 6), height_ratios=[4, 1])
    grafico_distribuicao(ax, p, cfg, est); tabela_estatisticas(axt, est)
    f.suptitle(titulo, x=0.01, ha="left", fontsize=11, color=TXT)
    f.text(0.01, 0.93, texto_cobertura(cob) + (f"\n{nota}" if nota else ""), fontsize=8, color=TXT2, va="top")
    f.tight_layout(rect=(0, 0, 1, 0.9 if nota else 0.945))
    f.savefig(pasta / f"{slug(turma)}_{medida}_3.png", facecolor="white"); plt.close(f)

    fig = plt.figure(figsize=A4)
    gs = fig.add_gridspec(3, 1, height_ratios=[3.2, 3.4, 3.0], hspace=0.85,
                          left=0.09, right=0.97, top=0.87, bottom=0.135)
    fig.text(0.09, 0.965, f"{escola} · Turma {turma}", fontsize=14, weight="bold", color=TXT)
    fig.text(0.09, 0.945, f"{cfg['titulo']} — {cfg['eixo'].lower()}", fontsize=10, color=TXT2)
    fig.text(0.09, 0.928, texto_cobertura(cob), fontsize=8.5, color=TXT2)
    if nota:
        fig.text(0.09, 0.912, nota, fontsize=8.5, color=TXT2)
    grafico_perfil(fig.add_subplot(gs[0]), p, cfg)
    grafico_dispersao(fig.add_subplot(gs[1]), p, cfg)
    grafico_distribuicao(fig.add_subplot(gs[2]), p, cfg, est)
    tabela_estatisticas(fig.add_axes([0.2, 0.025, 0.66, 0.06]), est)
    return fig


def capa_escola(escola, estat, medidas, titulo_relatorio):
    fig = plt.figure(figsize=A4)
    fig.text(0.08, 0.93, titulo_relatorio, fontsize=11, color=TXT2)
    fig.text(0.08, 0.895, escola, fontsize=20, weight="bold", color=TXT)
    fig.text(0.08, 0.865, "Crianças identificadas apenas por aluno_id. Turma = turma final (pós). "
             "Estatísticas só com crianças com par.", fontsize=8.5, color=TXT2)
    y = 0.82
    for medida, cfg in medidas.items():
        e = estat[(estat["escola"] == escola) & (estat["medida"] == medida)]
        e = pd.concat([e[e["turma"] != TOTAL].sort_values("turma"), e[e["turma"] == TOTAL]])
        fig.text(0.08, y, f"{cfg['titulo']} ({cfg['eixo'].lower()})", fontsize=11, weight="bold", color=TXT)
        linhas = [["Total escola" if r["turma"] == TOTAL else r["turma"],
                   f"{int(r['com par'])}", f"{int(r['sem par'])}", f"{int(r['sem escore nas duas fases'])}",
                   f"{int(r['total crianças'])}",
                   fmt(r.get("média pré")), fmt(r.get("média pós")), fmt_delta(r.get("Δ média")),
                   fmt(r.get("mediana pré")), fmt(r.get("mediana pós")), fmt_delta(r.get("Δ mediana"))]
                  for r in e.to_dict("records")]
        altura = 0.026 * (len(linhas) + 2.2)
        ax = fig.add_axes([0.08, y - 0.015 - altura, 0.86, altura]); ax.axis("off")
        t = ax.table(cellText=linhas,
                     colLabels=["Turma", "Com\npar", "Sem\npar", "Sem escore\nnas 2 fases", "Total",
                                "Média\npré", "Média\npós", "Δ\nmédia", "Mediana\npré", "Mediana\npós", "Δ\nmediana"],
                     loc="upper center", cellLoc="center", bbox=[0, 0, 1, 1])
        t.auto_set_font_size(False); t.set_fontsize(7.5)
        for (r, c), cel in t.get_celld().items():
            cel.set_edgecolor(GRADE)
            if r == 0:
                cel.set_text_props(weight="bold"); cel.set_facecolor("#f4f4f4")
            if r == len(linhas):
                cel.set_text_props(weight="bold")
        y = y - altura - 0.07
    fig.text(0.08, max(y, 0.06),
             "Com par = escore válido na pré e na pós · Sem par = escore válido em só uma fase · "
             "Sem escore nas 2 fases = nenhum escore válido.\n"
             "Zero conta como escore válido. Com par + sem par + sem escore = total de crianças da base tratada na turma.\n"
             "Médias, medianas e Δ (pós − pré) usam só as crianças com par. Os gráficos mostram também os escores "
             "das crianças sem par.", fontsize=7.5, color=TXT2, va="top", linespacing=1.5)
    return fig


def gerar_relatorios(dados, estat, medidas, dir_rel, prefixo, titulo_relatorio, versoes=None, erros=None,
                     medida_versao=None, pareado=True):
    """Um PDF por escola e os PNGs em dir_rel/graficos/<escola>/. Ordem do PDF: capa, qualidade dos dados,
    gráfico pareado da escola inteira e, por turma, 1 página por medida + o gráfico pareado da turma."""
    dir_graf = dir_rel / "graficos"
    pdfs = {}
    escolas = sorted(set().union(*(t["escola"].dropna() for t in dados.values())))
    for escola in escolas:
        turmas = sorted(set().union(*(t.loc[t["escola"] == escola, "turma_final"] for t in dados.values())))
        caminho = dir_rel / f"{prefixo}_{slug(escola)}.pdf"
        with PdfPages(caminho) as pdf:
            f = capa_escola(escola, estat, medidas, titulo_relatorio)
            pdf.savefig(f, facecolor="white"); plt.close(f)
            if versoes is not None or erros is not None:
                f = pagina_qualidade(escola, versoes, erros, prefixo, medida_versao)
                pdf.savefig(f, facecolor="white"); plt.close(f)

            def pag_pareada(turma):
                if pareado:
                    f = pagina_pareada(dados, medidas, escola, turma, dir_graf, estat)
                    if f is not None:
                        pdf.savefig(f, facecolor="white"); plt.close(f)
            pag_pareada(TOTAL)
            for turma in turmas:
                for medida, cfg in medidas.items():
                    nota = None
                    if versoes is not None and medida == medida_versao:
                        nota = texto_versao(versoes, escola, turma)
                    f = pagina_turma(dados[medida], escola, turma, medida, cfg, dir_graf, nota)
                    if f is not None:
                        pdf.savefig(f, facecolor="white"); plt.close(f)
                pag_pareada(turma)
            pdf.infodict()["Title"] = f"{titulo_relatorio} — {escola}"
        pdfs[escola] = (caminho, len(turmas))
    return pdfs


# ---------------------------------------------------------------- versão da cartela e qualidade dos dados
def rotulos_versao(versoes):
    """Rótulos de versão presentes na tabela de versões, com 'não informada' por último."""
    rot = []
    for c in versoes.columns:
        if c.startswith(f"{FASES[0]}: "):
            rot.append(c.split(": ", 1)[1])
    return [v for v in rot if v != NAO_INFORMADA] + [NAO_INFORMADA]


def _abrev(v):
    return "não inf." if v == NAO_INFORMADA else (v[:6] + "." if len(v) > 8 else v)


def tabela_versoes(base, t_medida, medida):
    """Por escola/turma final: versão da cartela da medida entre as crianças com escore válido
    em cada fase e, entre as com par, quantas mantiveram ou trocaram a versão."""
    v = base.pivot(index="aluno_id", columns="fase", values=f"versao_{medida}").reindex(columns=FASES)
    t = t_medida.join(v.add_prefix("versão "))
    rotulos = sorted(set(v.stack().dropna()) - {NAO_INFORMADA}) + [NAO_INFORMADA]
    linhas = []
    grupos = [((e, tu), g) for (e, tu), g in t.groupby(["escola", "turma_final"])] + \
             [((e, TOTAL), g) for e, g in t.groupby("escola")]
    for (esc, tur), g in grupos:
        r = {"escola": esc, "turma": tur}
        for f in FASES:
            vf = g.loc[g[f].notna(), f"versão {f}"].fillna(NAO_INFORMADA)
            for ver in rotulos:
                r[f"{f}: {ver}"] = int((vf == ver).sum())
        p = g[g["pareado"]]
        informada = (p["versão pré"] != NAO_INFORMADA) & (p["versão pós"] != NAO_INFORMADA)
        r["com par: mesma versão"] = int((informada & (p["versão pré"] == p["versão pós"])).sum())
        r["com par: trocou de versão"] = int((informada & (p["versão pré"] != p["versão pós"])).sum())
        r["com par: versão não informada"] = int((~informada).sum())
        linhas.append(r)
    return pd.DataFrame(linhas)


def texto_versao(versoes, escola, turma):
    r = versoes[(versoes["escola"] == escola) & (versoes["turma"] == turma)]
    if r.empty:
        return None
    r = r.iloc[0]
    vs = rotulos_versao(versoes)
    partes = [f"{f}: " + ", ".join(f"{r[f'{f}: {v}']} {_abrev(v)}" for v in vs if r[f"{f}: {v}"]) for f in FASES]
    return ("Versão da cartela — " + " · ".join(p for p in partes if not p.endswith(": ")) +
            f" · com par que trocaram: {r['com par: trocou de versão']}")


def erros_por_turma(ocorr, gab):
    """Ocorrências do tratamento por escola e turma final (casos sem criança identificada, como
    cópias e testes do tablet, ficam na turma da aplicação)."""
    g = gab.set_index("aluno_id")
    final = g["turma_pos"].fillna(g["turma_pre"])
    o = ocorr.copy()
    o["turma_final"] = o["aluno_id"].map(final).fillna(o["turma"])
    o["escola_final"] = o["aluno_id"].map(g["escola"]).fillna(o["escola"])
    o["medida"] = o["medida"].fillna("")
    cont = (o.groupby(["escola_final", "turma_final", "codigo", "medida", "fase"]).size()
            .unstack("fase").reindex(columns=FASES).fillna(0).astype(int).reset_index()
            .rename(columns={"escola_final": "escola", "turma_final": "turma"}))
    cont["erro"] = cont["codigo"].map(lambda c: CATALOGO[c][0])
    cont["unidade"] = cont["codigo"].map(lambda c: CATALOGO[c][3])
    cont["tratamento"] = cont["codigo"].map(lambda c: CATALOGO[c][2])
    cont["total"] = cont["pré"] + cont["pós"]
    return cont[["escola", "turma", "codigo", "erro", "medida", "unidade", "pré", "pós", "total", "tratamento"]]


def _tabela(fig, ret, linhas, cab, larguras, fonte=7.2):
    ax = fig.add_axes(ret); ax.axis("off")
    t = ax.table(cellText=linhas, colLabels=cab, colWidths=larguras, loc="upper center", cellLoc="center",
                 bbox=[0, 0, 1, 1])
    t.auto_set_font_size(False); t.set_fontsize(fonte)
    for (r, c), cel in t.get_celld().items():
        cel.set_edgecolor(GRADE)
        if r == 0:
            cel.set_text_props(weight="bold"); cel.set_facecolor("#f4f4f4")
    return t


def pagina_qualidade(escola, versoes, erros, prefixo, medida_versao=None):
    fig = plt.figure(figsize=A4)
    fig.text(0.06, 0.955, escola, fontsize=14, weight="bold", color=TXT)
    fig.text(0.06, 0.935, "Qualidade dos dados" + (" e versão da cartela" if versoes is not None else "") +
             ", por turma", fontsize=10, color=TXT2)
    y = 0.9
    if versoes is not None:
        v = versoes[versoes["escola"] == escola]
        v = pd.concat([v[v["turma"] != TOTAL].sort_values("turma"), v[v["turma"] == TOTAL]])
        fig.text(0.06, y, f"Versão da cartela de {medida_versao} (crianças com escore válido em cada fase)",
                 fontsize=10, weight="bold", color=TXT)
        vs = rotulos_versao(versoes)
        cols = [f"{f}: {ver}" for f in FASES for ver in vs] + \
               ["com par: mesma versão", "com par: trocou de versão", "com par: versão não informada"]
        linhas = [["Total escola" if r["turma"] == TOTAL else r["turma"]] + [str(int(r[c])) for c in cols]
                  for r in v.to_dict("records")]
        cab = (["Turma"] + [f"{f.capitalize()}\n{_abrev(ver)}" for f in FASES for ver in vs] +
               ["Com par\nmesma", "Com par\ntrocou", "Com par\nnão inf."])
        altura = 0.021 * (len(linhas) + 2)
        t = _tabela(fig, [0.06, y - 0.012 - altura, 0.88, altura], linhas, cab,
                    [0.13] + [0.87 / (len(cab) - 1)] * (len(cab) - 1))
        for c in range(len(cab)):
            t[len(linhas), c].set_text_props(weight="bold")
        y = y - altura - 0.05
    if erros is not None:
        e = erros[erros["escola"] == escola]
        turmas = sorted(e["turma"].unique())
        ordem = {c: i for i, c in enumerate(CATALOGO)}
        chaves = sorted(e.groupby(["codigo", "medida"]).groups, key=lambda k: (ordem[k[0]], k[1]))
        fig.text(0.06, y, "Erros encontrados e tratamentos (casos na pré / na pós)", fontsize=10, weight="bold", color=TXT)
        linhas = []
        for cod, med in chaves:
            x = e[(e["codigo"] == cod) & (e["medida"] == med)].set_index("turma")
            cel = lambda pre, pos: "–" if pre == 0 and pos == 0 else f"{pre}/{pos}"
            linhas.append([ROTULO_CURTO[cod] + (f" · {med}" if med else ""), CATALOGO[cod][3]] +
                          [cel(int(x.at[tu, "pré"]), int(x.at[tu, "pós"])) if tu in x.index else "–" for tu in turmas] +
                          [cel(int(x["pré"].sum()), int(x["pós"].sum()))])
        cab = ["Erro / tratamento", "Unidade"] + list(turmas) + ["Total\nescola"]
        n_num = len(turmas) + 1
        larg_num = (1 - 0.34 - 0.16) / n_num
        altura = min(0.0185 * (len(linhas) + 1.6), y - 0.12)
        t = _tabela(fig, [0.06, y - 0.012 - altura, 0.88, altura], linhas, cab, [0.34, 0.16] + [larg_num] * n_num, 6.6)
        for r in range(1, len(linhas) + 1):
            t[r, 0].set_text_props(ha="left"); t[r, 0]._loc = "left"
        y = y - altura - 0.03
    fig.text(0.06, max(y, 0.04),
             "'pré/pós' = nº de casos em cada fase; '–' = nenhum. Turma = turma final da criança; casos sem criança\n"
             "identificada (cópias, testes do tablet) ficam na turma da aplicação. Unidade: aplicações (cada vez que o\n"
             "teste foi aplicado), medidas (um teste de uma aplicação) ou crianças.\n"
             f"O tratamento de cada erro e os casos removidos estão em {prefixo}_resumo_erros_tratamentos.xlsx e "
             f"{prefixo}_casos_removidos.xlsx.",
             fontsize=7, color=TXT2, va="top", linespacing=1.5)
    return fig



# ---------------------------------------------------------------- gráfico pareado (pré × pós por criança)
X_FASE = {"pré": 0.0, "pós": 1.0}
X_CAIXA = {"pré": 1.75, "pós": 2.05}
X_DENS, LARG_DENS = 2.4, 0.75


def _desloc(aluno_id):
    """Deslocamento horizontal fixo por criança (não aleatório): o gráfico sai igual a cada execução."""
    h = int(hashlib.md5(str(aluno_id).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return (h - 0.5) * 0.3


def grafico_pareado(ax, g, cfg):
    """Escore de cada criança na pré e na pós ligado por uma linha; caixas e densidades das crianças com par."""
    dx = g.index.to_series().map(_desloc)
    par = g[g["pareado"]]
    for a, r in par.iterrows():
        ax.plot([X_FASE["pré"] + dx[a], X_FASE["pós"] + dx[a]], [r["pré"], r["pós"]], color="#b5b5b5",
                linewidth=0.8, alpha=0.7 if len(par) < 40 else 0.4, zorder=1)
    tam = 26 if len(g) < 40 else 14
    for f in FASES:
        for pareado in (True, False):
            s = g[(g["pareado"] == pareado) & g[f].notna()]
            ax.scatter(X_FASE[f] + dx[s.index], s[f], s=tam, marker=MARCADOR[f], zorder=3 if pareado else 4,
                       color=COR[f] if pareado else "white", edgecolors="white" if pareado else COR[f],
                       linewidths=0.6 if pareado else 1.1, clip_on=False)
    if len(par):
        bp = ax.boxplot([par[f] for f in FASES], positions=[X_CAIXA[f] for f in FASES], widths=0.22,
                        patch_artist=True, showfliers=False, manage_ticks=False,
                        medianprops={"color": TXT, "linewidth": 1.6}, whiskerprops={"color": TXT2},
                        capprops={"color": TXT2}, boxprops={"edgecolor": TXT2})
        for caixa, f in zip(bp["boxes"], FASES):
            caixa.set_facecolor(COR[f])
        grade = np.linspace(0, cfg["lim"], 400)
        dens = {f: kde_contagem(par[f], grade, cfg["bin"]) for f in FASES}
        topo = max(d.max() for d in dens.values()) or 1
        for f in FASES:
            x = X_DENS + LARG_DENS * dens[f] / topo
            ax.fill_betweenx(grade, X_DENS, x, color=COR[f], alpha=0.35, linewidth=0)
            ax.plot(x, grade, color=COR[f], linewidth=1)
        ax.axvline(X_DENS, color="#bdbdbd", linewidth=0.8)
    _eixo_y(ax, cfg)
    ax.set_xlim(-0.4, X_DENS + LARG_DENS + 0.1)
    ax.set_xticks([0, 1, sum(X_CAIXA.values()) / 2], ["Pré-intervenção", "Pós-intervenção", "Com par"])
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel(cfg["eixo"].replace(" lidas", "\nlidas", 1).replace(" (", "\n(", 1))


def texto_pareado(g, cfg, testes=None):
    e, c = estatisticas(g), cobertura(g)
    partes = [f"Com par: {c['com par']}"]
    if e["n pareado"]:
        partes.append(f"mediana pré {fmt(e['mediana pré'])} → pós {fmt(e['mediana pós'])} "
                      f"(Δ {fmt_delta(e['Δ mediana'])})")
        partes.append(f"média pré {fmt(e['média pré'])} → pós {fmt(e['média pós'])} (Δ {fmt_delta(e['Δ média'])})")
    linha2 = []
    if e["n pareado"]:
        linha2.append(f"Com par que melhoraram: {e['melhoraram']} · iguais: {e['iguais']} · pioraram: {e['pioraram']}")
    linha2.append(f"sem par (vazados): {c['sem par']} · sem escore nas duas fases: {c['sem escore nas duas fases']}")
    linhas = [" · ".join(partes), " · ".join(linha2)]
    if testes is not None:
        linhas.append(texto_testes(testes))
    return "\n".join(linhas)


def fmt_p(p):
    if p is None or pd.isna(p):
        return "—"
    return "< 0,001" if p < 0.001 else f"= {p:.3f}".replace(".", ",")


def texto_testes(e):
    if pd.isna(e.get("p teste t")) and pd.isna(e.get("p Wilcoxon")):
        return "Testes pareados: não calculados (menos de 2 crianças com par ou nenhuma mudança)"
    return (f"Teste t pareado: p {fmt_p(e['p teste t (Holm)'])} · Wilcoxon: p {fmt_p(e['p Wilcoxon (Holm)'])} "
            f"(p ajustados por Holm) · Δ média IC 95% {fmt_delta(e['Δ média IC95 inf'])} a "
            f"{fmt_delta(e['Δ média IC95 sup'])} · d = {fmt(e['d pareado'])}")


def legenda_pareado(fig, y):
    h = [Line2D([], [], color=COR[f], marker=MARCADOR[f], linestyle="none", markersize=6,
                markeredgecolor="white", label=f"{f.capitalize()}-intervenção") for f in FASES]
    h += [Line2D([], [], color=TXT2, marker="o", markerfacecolor="white", linestyle="none", markersize=6,
                 label="sem par (só uma fase)"),
          Line2D([], [], color="#b5b5b5", linewidth=1, label="mesma criança")]
    fig.legend(handles=h, loc="center left", bbox_to_anchor=(0.085, y), ncols=4, fontsize=8)


def pagina_pareada(dados, medidas, escola, turma, dir_graf, estat=None):
    """Página A4 com um gráfico pareado por medida (escola inteira se turma == TOTAL). Salva também o PNG."""
    grupos = {m: t[t["escola"] == escola] if turma == TOTAL else t[(t["escola"] == escola) & (t["turma_final"] == turma)]
              for m, t in dados.items()}
    if not any(g[FASES].notna().any(axis=None) for g in grupos.values()):
        return None
    fig = plt.figure(figsize=A4)
    rotulo = "Escola — todas as turmas" if turma == TOTAL else f"Turma {turma}"
    fig.text(0.09, 0.965, f"{escola} · {rotulo}", fontsize=14, weight="bold", color=TXT)
    fig.text(0.09, 0.945, "Cada criança na pré e na pós: itens lidos corretamente", fontsize=10, color=TXT2)
    fig.text(0.09, 0.929, "Cada ponto é uma criança; a linha liga a mesma criança na pré e na pós. "
             "Caixas, densidades, médias,\nmedianas e Δ (pós − pré) usam só as crianças com par. "
             "Zero é escore válido.", fontsize=8, color=TXT2, va="top", linespacing=1.4)
    legenda_pareado(fig, 0.893)
    altura, topo = 0.80 / len(medidas), 0.865
    for i, (m, cfg) in enumerate(medidas.items()):
        y1 = topo - i * altura
        fig.text(0.09, y1, cfg["titulo"], fontsize=10.5, weight="bold", color=TXT, va="top")
        testes = None
        if estat is not None:
            e = estat[(estat["medida"] == m) & (estat["escola"] == escola) & (estat["turma"] == turma)]
            testes = e.iloc[0].to_dict() if len(e) else None
        fig.text(0.09, y1 - 0.016, texto_pareado(grupos[m], cfg, testes), fontsize=7.6, color=TXT2, va="top",
                 linespacing=1.4)
        ax = fig.add_axes([0.14, y1 - altura + 0.03, 0.83, altura - 0.098])
        grafico_pareado(ax, grupos[m], cfg)
    pasta = dir_graf / slug(escola)
    pasta.mkdir(parents=True, exist_ok=True)
    fig.savefig(pasta / f"pareado_{'escola' if turma == TOTAL else slug(turma)}.png", facecolor="white")
    return fig


COLUNAS_TESTES = ["t", "gl", "p teste t", "p teste t (Holm)", "Δ média IC95 inf", "Δ média IC95 sup", "d pareado",
                  "Wilcoxon W", "n Wilcoxon (dif ≠ 0)", "p Wilcoxon", "p Wilcoxon (Holm)"]
