#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T8 (C3): amostra de auditoria (100 factos) e manifesto de integridade.

Uso:  python -X utf8 base/c3_amostra.py [--raiz PASTA]

Lê base/factos/factos.jsonl, base/c2/lotes/ e base/c2/saida/ (sem os alterar).
Escreve em base/c3/: amostra-100.json, estratos.json, manifesto.json.
Só biblioteca padrão. Determinista (semente 20261223).
"""
import argparse
import glob
import hashlib
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict

SEMENTE = 20261223
N_MAX = 100
MIN_ESTRATO = 2
RAIZ_PADRAO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def escreve(caminho, texto):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    for _ in range(5):
        try:
            with open(caminho, "w", encoding="utf-8", newline="\n") as f:
                f.write(texto)
            return
        except OSError:
            time.sleep(0.5)  # OneDrive pode bloquear o ficheiro por instantes
    raise SystemExit("Não consegui escrever " + caminho)


def sha1_texto(gancho, texto):
    return hashlib.sha1((gancho + "\n" + texto).encode("utf-8")).hexdigest()


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_saida(caminho):
    with open(caminho, "rb") as f:
        return sha256_bytes(f.read().replace(b"\r\n", b"\n"))


def le_jsonl(caminho):
    with open(caminho, encoding="utf-8") as f:
        return [json.loads(linha) for linha in f if linha.strip()]


def fonte_tipo(url):
    if "wikipedia.org" in url:
        return "wikipedia"
    if "TOP_ID" in url:
        return "cml-top"
    if "OBJECTID" in url:
        return "cml-pat"
    return "outra"


def carrega_excluir(raiz):
    caminho = os.path.join(raiz, "base", "c3", "excluir.json")
    if not os.path.exists(caminho):
        return set()
    with open(caminho, encoding="utf-8") as f:
        return set(json.load(f).get("ids", []))


def frases_da_fonte(raiz, facto):
    """Devolve (entrada do lote, frases literais da fonte) onde estão todas as âncoras do facto."""
    ancoras = facto["fonte"].get("ancoras") or []
    if not ancoras:
        raise SystemExit("Facto sem âncoras: " + facto["id"])
    caminho = os.path.join(raiz, "base", "c2", "lotes", facto["lote"] + ".json")
    with open(caminho, encoding="utf-8") as f:
        lote = json.load(f)
    for entrada in lote:
        if entrada["entidade"] != facto["entidade"]:
            continue
        for fonte in entrada["fontes"]:
            frases = [fonte["frases"][k] for k in sorted(fonte["frases"], key=int)]
            if all(any(a in fr for fr in frases) for a in ancoras):
                return entrada, frases
    raise SystemExit("Âncoras do facto %s não encontradas no lote %s" % (facto["id"], facto["lote"]))


def aloca(pop, n):
    """Partilha n lugares pelos estratos: mínimo MIN_ESTRATO por estrato, o resto proporcional (maior resto)."""
    total = sum(pop.values())
    if n >= total:
        return dict(pop)
    alvo = {k: min(MIN_ESTRATO, p) for k, p in pop.items()}
    if sum(alvo.values()) > n:
        raise SystemExit("O mínimo por estrato excede o tamanho da amostra.")
    resto = n - sum(alvo.values())
    while resto > 0:
        antes = resto
        elegiveis = sorted(k for k in pop if alvo[k] < pop[k])
        if not elegiveis:
            break
        soma = sum(pop[k] for k in elegiveis)
        quota = {k: resto * pop[k] / soma for k in elegiveis}
        ganho = {k: min(int(quota[k]), pop[k] - alvo[k]) for k in elegiveis}
        falta = resto - sum(ganho.values())
        ordem = sorted(elegiveis, key=lambda k: (-(quota[k] - int(quota[k])), k))
        while falta > 0:
            avancou = False
            for k in ordem:
                if falta == 0:
                    break
                if alvo[k] + ganho[k] < pop[k]:
                    ganho[k] += 1
                    falta -= 1
                    avancou = True
            if not avancou:
                break
        for k in elegiveis:
            alvo[k] += ganho[k]
        resto = n - sum(alvo.values())
        if resto == antes:
            raise SystemExit("Alocação não converge.")
    return alvo


def main():
    ap = argparse.ArgumentParser(description="T8: amostra de auditoria e manifesto")
    ap.add_argument("--raiz", default=RAIZ_PADRAO)
    ap.add_argument("--n", type=int, default=N_MAX, help="tamanho máximo da amostra")
    a = ap.parse_args()
    raiz = a.raiz
    c3 = os.path.join(raiz, "base", "c3")

    facts = sorted(le_jsonl(os.path.join(raiz, "base", "factos", "factos.jsonl")), key=lambda f: f["id"])
    if len({f["id"] for f in facts}) != len(facts):
        raise SystemExit("ids de factos repetidos")
    excl = carrega_excluir(raiz)

    universo = [f for f in facts if fonte_tipo(f["fonte"]["url"]) != "cml-pat" and f["id"] not in excl]
    n = min(a.n, len(universo))

    estratos = defaultdict(list)
    for f in universo:
        chave = "%s|%s|%s" % (f["faceta"], fonte_tipo(f["fonte"]["url"]), f["metodo"])
        estratos[chave].append(f["id"])
    pop = {k: len(v) for k, v in estratos.items()}
    alvo = aloca(pop, n)

    rng = random.Random(SEMENTE)
    obtidos = Counter()
    escolhidos = []
    for k in sorted(estratos):
        ids = sorted(estratos[k])
        m = alvo[k]
        sel = list(ids) if m >= len(ids) else rng.sample(ids, m)
        obtidos[k] = len(sel)
        escolhidos.extend(sel)
    escolhidos.sort()
    if len(set(escolhidos)) != len(escolhidos):
        raise SystemExit("ids repetidos na amostra")

    por_id = {f["id"]: f for f in facts}
    amostra = []
    for i, id_ in enumerate(escolhidos, 1):
        f = por_id[id_]
        entrada, frases = frases_da_fonte(raiz, f)
        amostra.append({
            "n": i,
            "id": id_,
            "texto_sha1": sha1_texto(f["gancho"], f["texto"]),
            "entidade": f["entidade"],
            "nome": entrada["nome"],
            "faceta": f["faceta"],
            "gancho": f["gancho"],
            "texto": f["texto"],
            "ancoras_literais": f["fonte"]["ancoras"],
            "legenda": entrada.get("legenda"),
            "frases_fonte_completas": frases,
            "url": f["fonte"]["url"],
        })
    escreve(os.path.join(c3, "amostra-100.json"), dump(amostra))

    estratos_info = {
        k: {"populacao": pop[k], "amostra": obtidos[k], "representado": obtidos[k] > 0}
        for k in sorted(pop)
    }
    escreve(os.path.join(c3, "estratos.json"), dump({
        "semente": SEMENTE,
        "N": len(amostra),
        "universo": len(universo),
        "excluidos": len(excl),
        "estratos": estratos_info,
    }))

    saidas = {}
    for c in sorted(glob.glob(os.path.join(raiz, "base", "c2", "saida", "*.json"))):
        saidas[os.path.basename(c)[:-len(".json")]] = sha256_saida(c)
    texto_factos = "".join("%s %s\n" % (f["id"], sha1_texto(f["gancho"], f["texto"])) for f in facts)
    escreve(os.path.join(c3, "manifesto.json"), dump({
        "saidas": saidas,
        "factos_sha256": sha256_bytes(texto_factos.encode("utf-8")),
    }))

    print("amostra: %d de %d factos no universo (%d excluídos, património auditado à parte)" % (len(amostra), len(universo), len(excl)))
    print("estratos: %d, todos representados: %s" % (len(estratos_info), all(v["representado"] for v in estratos_info.values())))
    print("saídas no manifesto: %d" % len(saidas))
    print("amostra_sha256: " + sha256_bytes(open(os.path.join(c3, "amostra-100.json"), "rb").read()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
