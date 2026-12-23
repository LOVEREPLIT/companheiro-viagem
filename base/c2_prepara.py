"""C2 (T5): prepara os lotes de edição a partir das entidades (esquema 2).

Entram as entidades com `textos` e `pessoa_viva_possivel` falso, ordenadas por id, 10 por lote;
lote acima de 60 000 caracteres (JSON) parte-se em dois. Texto da fonte: cml-top -> HISTORIAL;
cml-pat -> INF_DESCRICAO; wikipedia -> extractos[título]. Aplica limpa e corta_frases de c2_checks;
máximo 40 frases por fonte.

Uso: python -X utf8 base/c2_prepara.py [--refazer]
Saídas: base/c2/lotes/lote-NNN.json e base/c2/lotes/indice.json.
Códigos de saída: 0 ok; 1 verificação falhou; 2 saída já existe (sem --refazer).
Só biblioteca padrão. Sem rede. Sem efeitos ao importar.
"""
import glob
import gzip
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c2_checks import corta_frases, limpa  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(RAIZ, "base")
ENTIDADES = os.path.join(BASE, "factos", "entidades.jsonl")
LOTES = os.path.join(BASE, "c2", "lotes")
SAIDA = os.path.join(BASE, "c2", "saida")
BRUTO = os.path.join(BASE, "bruto")

ENT_POR_LOTE = 10
LIMITE_CARACTERES = 60000
MAX_FRASES = 40


def le_json_gz(caminho):
    with gzip.open(caminho, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def carrega_fontes():
    """Devolve (topo, pat, extr): topo[TOP_ID]=HISTORIAL; pat[camada][OBJECTID]=INF_DESCRICAO; extr[título]."""
    topo = {}
    for nome in ("toponimia-lumiar", "toponimia-benfica"):
        ficheiro = os.path.join(BRUTO, "cml", nome + "-2026-10-24.json.gz")
        for f in le_json_gz(ficheiro)["features"]:
            a = f["attributes"]
            # Igual ao C1: em TOP_ID repetido (701) fica a primeira ocorrência.
            topo.setdefault(str(a["TOP_ID"]), a.get("HISTORIAL") or "")
    pat = {}
    for camada in ("11", "12"):
        ficheiro = os.path.join(BRUTO, "cml", "patrimonio%s-2026-10-24.json.gz" % camada)
        pat[camada] = {}
        for f in le_json_gz(ficheiro)["features"]:
            a = f["attributes"]
            pat[camada][str(a["OBJECTID"])] = a.get("INF_DESCRICAO") or ""
    extr = le_json_gz(os.path.join(BRUTO, "wikipedia-pt-2026-10-24.json.gz"))["extractos"]
    return topo, pat, extr


def texto_da_fonte(fonte, ref, topo, pat, extr):
    if fonte == "cml-top":
        return topo.get(ref, "")
    if fonte == "cml-pat":
        camada, oid = ref.split(":", 1)
        return pat[camada].get(oid, "")
    if fonte == "wikipedia":
        return extr.get(ref) or ""
    raise ValueError("fonte desconhecida: %s" % fonte)


def fontes_da_entidade(e, topo, pat, extr):
    """Devolve (fontes, cortou): fontes com frases numeradas, só as que têm texto."""
    fontes = []
    cortou = False
    for t in sorted(e["textos"], key=lambda x: (x["fonte"], x["ref"])):
        bruto = texto_da_fonte(t["fonte"], t["ref"], topo, pat, extr)
        frases = corta_frases(limpa(bruto)) if bruto else []
        if len(frases) > MAX_FRASES:
            frases = frases[:MAX_FRASES]
            cortou = True
        if not frases:
            continue
        fontes.append({
            "fid": "S%d" % (len(fontes) + 1),
            "fonte": t["fonte"],
            "ref": t["ref"],
            "frases": {str(i + 1): f for i, f in enumerate(frases)},
        })
    return fontes, cortou


def monta_lote_entrada(e, fontes):
    legenda = limpa(e["legenda"]) if e.get("legenda") else None
    return {
        "entidade": e["id"],
        "nome": e["nome"],
        "tipo": e["tipo"],
        "legenda": legenda or None,
        "fontes": fontes,
    }


def parte(itens):
    """Parte uma lista de entradas em lotes de até 10; lote acima de 60 000 caracteres parte-se em dois."""
    saida = []
    for i in range(0, len(itens), ENT_POR_LOTE):
        bloco = itens[i:i + ENT_POR_LOTE]
        pilha = [bloco]
        while pilha:
            b = pilha.pop()
            if len(json.dumps(b, ensure_ascii=False, sort_keys=True)) > LIMITE_CARACTERES and len(b) > 1:
                meio = len(b) // 2
                pilha.append(b[meio:])
                pilha.append(b[:meio])
            else:
                saida.append(b)
    return saida


def escreve(caminho, texto):
    ultimo = None
    for _ in range(5):
        try:
            with open(caminho, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(texto)
            return
        except OSError as ex:
            ultimo = ex
            time.sleep(0.5)
    raise ultimo


def apaga(caminho):
    ultimo = None
    for _ in range(5):
        try:
            os.remove(caminho)
            return
        except FileNotFoundError:
            return
        except OSError as ex:
            ultimo = ex
            time.sleep(0.5)
    raise ultimo


def main():
    refazer = "--refazer" in sys.argv[1:]
    if os.path.isdir(SAIDA) and any(os.scandir(SAIDA)) and not refazer:
        print("recusado: %s já tem ficheiros (usar --refazer)" % SAIDA)
        return 2

    entidades = []
    with open(ENTIDADES, encoding="utf-8") as fh:
        for linha in fh:
            if linha.strip():
                entidades.append(json.loads(linha))
    entidades.sort(key=lambda e: e["id"])
    topo, pat, extr = carrega_fontes()

    excluidas_viva, sem_texto, frases_cortadas, entradas = [], [], [], []
    for e in entidades:
        if e.get("pessoa_viva_possivel") is True:
            excluidas_viva.append(e["id"])
            continue
        if not e.get("textos"):
            sem_texto.append(e["id"])
            continue
        fontes, cortou = fontes_da_entidade(e, topo, pat, extr)
        if cortou:
            frases_cortadas.append(e["id"])
        if not fontes:
            sem_texto.append(e["id"])
            continue
        entradas.append(monta_lote_entrada(e, fontes))

    lotes = parte(entradas)

    if os.path.isdir(LOTES):
        for antigo in glob.glob(os.path.join(LOTES, "lote-*.json")) + [os.path.join(LOTES, "indice.json")]:
            apaga(antigo)
    os.makedirs(LOTES, exist_ok=True)

    textos_lotes = []
    for n, lote in enumerate(lotes, 1):
        nome = "lote-%03d.json" % n
        texto = json.dumps(lote, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        escreve(os.path.join(LOTES, nome), texto)
        textos_lotes.append((nome, texto))

    indice = {
        "lotes": len(lotes),
        "entidades": len(entradas),
        "excluidas_viva": sorted(excluidas_viva),
        "sem_texto": sorted(sem_texto),
        "frases_cortadas": sorted(frases_cortadas),
    }
    escreve(os.path.join(LOTES, "indice.json"),
            json.dumps(indice, ensure_ascii=False, sort_keys=True, indent=2) + "\n")

    # Verificações
    erros = []
    soma = len(entradas) + len(excluidas_viva) + len(sem_texto)
    if soma != len(entidades):
        erros.append("soma %d != %d entidades" % (soma, len(entidades)))
    if any(len(l) > ENT_POR_LOTE for l in lotes):
        erros.append("lote com mais de 10 entidades")
    ids_lotes = [x["entidade"] for l in lotes for x in l]
    if len(ids_lotes) != len(set(ids_lotes)) or sorted(ids_lotes) != sorted(x["entidade"] for x in entradas):
        erros.append("entidades repetidas ou em falta nos lotes")
    for nome, texto in textos_lotes:
        if "&#" in texto or "<p" in texto:
            erros.append("%s contém &# ou <p" % nome)
    if not 40 <= len(lotes) <= 50:
        erros.append("nº de lotes %d fora de 40-50 (explicar)" % len(lotes))

    print("entidades_total:", len(entidades))
    print("lotes:", len(lotes))
    print("entidades (nos lotes):", len(entradas))
    print("excluidas_viva:", len(excluidas_viva), sorted(excluidas_viva))
    print("sem_texto:", len(sem_texto))
    print("frases_cortadas (>40):", len(frases_cortadas))
    print("soma entidades+excluidas_viva+sem_texto:", soma)
    if erros:
        for x in erros:
            print("ERRO:", x)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
