"""Roda os dois notebooks sem abrir o Jupyter e compara as saídas com uma referência.

Uso (a partir da raiz da pasta):
    python ferramentas/verificar.py --referencia     # gera .verificacao/referencia (faça antes de mudar o código)
    python ferramentas/verificar.py                  # gera .verificacao/atual e compara com a referência
    python ferramentas/verificar.py --sem-opcionais  # roda com as regras opcionais desligadas (.verificacao/sem_opcionais)
    python ferramentas/verificar.py --limpar         # apaga as saídas das células dos notebooks (antes do commit)

Os notebooks originais não são alterados (exceto com --limpar). As saídas vão para .verificacao/, que
está no .gitignore porque contém dados das crianças. Requer dados reais em data/raw/.
"""
import argparse
import sys
from pathlib import Path

import nbformat
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
NB = RAIZ / "notebooks"
DIR_VERIF = RAIZ / ".verificacao"
NOTEBOOKS = ("tratamento_tangerine.ipynb", "analise_tangerine.ipynb")
DESLIGAR_OPCIONAIS = {
    "tratamento_tangerine.ipynb": ["RETESTE_PARCIAL = None", "VERSOES_CARTELA = None"],
    "analise_tangerine.ipynb": ["MEDIDA_COM_VERSAO = None"],
}


def celula_parametros(nb):
    try:
        return next(c for c in nb.cells if "parameters" in c.metadata.get("tags", []))
    except StopIteration:
        sys.exit("célula com a tag 'parameters' não encontrada: ela precisa existir em cada notebook")


def executar(destino, sem_opcionais=False):
    from nbclient import NotebookClient

    destino.mkdir(parents=True, exist_ok=True)
    pasta = destino.as_posix()
    extra = {
        "tratamento_tangerine.ipynb": [f'DIR_SAIDA = r"{pasta}"'],
        "analise_tangerine.ipynb": [f'DIR_DADOS = r"{pasta}"', f'DIR_RELATORIOS = r"{pasta}"'],
    }
    for nome in NOTEBOOKS:
        nb = nbformat.read(NB / nome, as_version=4)
        linhas = extra[nome] + (DESLIGAR_OPCIONAIS[nome] if sem_opcionais else [])
        cel = celula_parametros(nb)
        cel.source += "\n\n# ---- sobrescrito por ferramentas/verificar.py\n" + "\n".join(linhas)
        print(f"executando {nome} -> {destino.relative_to(RAIZ)} ...", flush=True)
        try:
            NotebookClient(nb, timeout=1800, kernel_name="python3",
                           resources={"metadata": {"path": str(NB)}}).execute()
        finally:
            nbformat.write(nb, destino / f"executado_{nome}")   # para inspecionar erros
    print("ok")


def ler_tabelas(arquivo):
    if arquivo.suffix == ".csv":
        return {"": pd.read_csv(arquivo)}
    return pd.read_excel(arquivo, sheet_name=None)


def comparar(ref, atual):
    if not ref.is_dir():
        sys.exit(f"sem referência em {ref}: rode antes `python ferramentas/verificar.py --referencia`")
    arquivos = lambda d: {p.relative_to(d) for p in d.rglob("*") if p.suffix in (".csv", ".xlsx")}
    a_ref, a_atual = arquivos(ref), arquivos(atual)
    difs = 0
    for rel in sorted(a_ref | a_atual):
        if rel not in a_atual or rel not in a_ref:
            print(f"  {'SUMIU' if rel in a_ref else 'NOVO '}      {rel}")
            difs += 1
            continue
        t_ref, t_atual = ler_tabelas(ref / rel), ler_tabelas(atual / rel)
        for aba in sorted(set(t_ref) | set(t_atual)):
            nome = f"{rel}" + (f" [{aba}]" if aba else "")
            if aba not in t_ref or aba not in t_atual:
                print(f"  ABA {'SUMIU' if aba in t_ref else 'NOVA'}  {nome}")
                difs += 1
            elif t_ref[aba].equals(t_atual[aba]):
                print(f"  idêntico   {nome}")
            else:
                r, a = t_ref[aba], t_atual[aba]
                print(f"  DIFERENTE  {nome}: forma {r.shape} -> {a.shape}")
                if list(r.columns) != list(a.columns):
                    print(f"             colunas: -{[c for c in r.columns if c not in a.columns]} "
                          f"+{[c for c in a.columns if c not in r.columns]} (ou ordem mudou)")
                elif r.shape == a.shape:
                    mudou = [c for c in r.columns if not r[c].equals(a[c])]
                    print(f"             colunas com valores diferentes: {mudou}")
                difs += 1
    print(f"\n{difs} diferença(s)." if difs else "\nTudo idêntico à referência.")
    return difs


def limpar():
    for nome in NOTEBOOKS:
        nb = nbformat.read(NB / nome, as_version=4)
        for c in nb.cells:
            if c.cell_type == "code":
                c.outputs, c.execution_count = [], None
        nb.metadata.pop("widgets", None)
        nbformat.write(nb, NB / nome)
        print("saídas limpas:", nome)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--referencia", action="store_true", help="gera a referência")
    g.add_argument("--sem-opcionais", action="store_true", help="roda com as regras opcionais desligadas")
    g.add_argument("--limpar", action="store_true", help="limpa as saídas dos notebooks")
    g.add_argument("--so-comparar", action="store_true", help="compara .verificacao/atual sem rodar de novo")
    args = p.parse_args()

    if args.limpar:
        limpar()
    elif args.referencia:
        executar(DIR_VERIF / "referencia")
    elif args.sem_opcionais:
        executar(DIR_VERIF / "sem_opcionais", sem_opcionais=True)
    else:
        if not args.so_comparar:
            executar(DIR_VERIF / "atual")
        sys.exit(1 if comparar(DIR_VERIF / "referencia", DIR_VERIF / "atual") else 0)
