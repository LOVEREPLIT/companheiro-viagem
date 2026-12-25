#!/usr/bin/env python3
"""Confere que os factos de base/cidades/pesquisa*.json são por palavras nossas.
Reprova: 7 ou mais palavras seguidas iguais à página, ou mais de 35 % dos grupos de 4 palavras.
Uso: python -X utf8 base/pesquisa_copia.py [ficheiro.json ...]"""
import glob, json, os, re, sys, unicodedata
from pesquisa_pagina import le, texto

AQUI = os.path.dirname(os.path.abspath(__file__))


def palavras(t):
    t = unicodedata.normalize("NFD", t).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", t)


def grupos(p, n):
    return [" ".join(p[i:i + n]) for i in range(len(p) - n + 1)]


def main(ficheiros):
    maus = total = 0
    for fich in ficheiros or sorted(glob.glob(os.path.join(AQUI, "cidades", "pesquisa*.json"))):
        with open(fich, encoding="utf-8") as fh:
            for s in json.load(fh):
                bruto = le(s["url"])
                # o porto.pt guarda o artigo dentro de <script>: compara-se também o bruto
                p = palavras(texto(bruto) + " " + re.sub(r"\\u003c.{0,12}?\\u003e|<[^>]+>", " ", bruto))
                g4, g7 = set(grupos(p, 4)), set(grupos(p, 7))
                for f in s["factos"]:
                    total += 1
                    w = palavras(f["texto"])
                    sete = [x for x in grupos(w, 7) if x in g7]
                    quatro = grupos(w, 4)
                    r = sum(x in g4 for x in quatro) / max(1, len(quatro))
                    if sete or r > 0.35 or len(w) > 90:
                        maus += 1
                        print("CÓPIA", os.path.basename(fich), s["nome"], "| %.0f%% |" % (100 * r), sete[:1], "|", f["texto"][:80])
    print("factos: %d, reprovados: %d" % (total, maus))
    return 1 if maus else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
