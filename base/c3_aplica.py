#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T8 (C3): aplica a auditoria aos factos (quarentena / publicada).

Uso:  python -X utf8 base/c3_aplica.py --data AAAA-MM-DD [--raiz PASTA]

Antes de escrever, verifica (a) a (e). Se alguma falhar, imprime as diferenças e sai com código 1
sem escrever nada. Se houver algum «inventado» ou mais de 3 «distorcido», também não publica (código 1).
Lê base/c3/ (amostra-100.json, manifesto.json, auditoria.json, excluir.json opcional) e
base/c3/auditoria-patrimonio.json (todos os factos de património, conferidos um a um),
base/factos/factos.jsonl. Só biblioteca padrão. Idempotente: o estado sai só dos factos e da auditoria.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter

VEREDICTOS = {"ok", "distorcido", "inventado"}
MAX_DISTORCIDOS = 3
RAIZ_PADRAO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


def carrega_excluir(raiz):
    caminho = os.path.join(raiz, "base", "c3", "excluir.json")
    if not os.path.exists(caminho):
        return set()
    with open(caminho, encoding="utf-8") as f:
        return set(json.load(f).get("ids", []))


def main():
    ap = argparse.ArgumentParser(description="T8: aplica a auditoria")
    ap.add_argument("--data", required=True, help="AAAA-MM-DD da auditoria")
    ap.add_argument("--raiz", default=RAIZ_PADRAO)
    a = ap.parse_args()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", a.data):
        print("--data tem de ser AAAA-MM-DD", file=sys.stderr)
        return 2

    raiz = a.raiz
    c3 = os.path.join(raiz, "base", "c3")
    caminho_factos = os.path.join(raiz, "base", "factos", "factos.jsonl")

    facts = sorted(le_jsonl(caminho_factos), key=lambda f: f["id"])
    por_id = {f["id"]: f for f in facts}

    with open(os.path.join(c3, "amostra-100.json"), "rb") as fh:
        bytes_amostra = fh.read()
    amostra = json.loads(bytes_amostra.decode("utf-8"))
    with open(os.path.join(c3, "manifesto.json"), encoding="utf-8") as fh:
        manifesto = json.load(fh)
    with open(os.path.join(c3, "auditoria.json"), encoding="utf-8") as fh:
        auditoria = json.load(fh)

    erros = []

    # (a) a auditoria é sobre esta amostra
    if auditoria.get("amostra_sha256") != sha256_bytes(bytes_amostra):
        erros.append("(a) amostra_sha256 não bate: auditoria=%s actual=%s"
                     % (auditoria.get("amostra_sha256"), sha256_bytes(bytes_amostra)))

    # (b) ids da auditoria = ids da amostra, sem faltas nem repetidos, veredictos válidos
    am = {x["id"]: x for x in amostra}
    itens = auditoria.get("itens", [])
    contagem = Counter(i.get("id") for i in itens)
    for id_ in sorted(set(am) - set(contagem)):
        erros.append("(b) falta na auditoria: " + id_)
    for id_ in sorted(set(contagem) - set(am), key=str):
        erros.append("(b) não está na amostra: " + str(id_))
    for id_, c in sorted(contagem.items(), key=lambda t: str(t[0])):
        if c > 1:
            erros.append("(b) repetido na auditoria: %s (%d vezes)" % (id_, c))
    for i in itens:
        if i.get("veredicto") not in VEREDICTOS:
            erros.append("(b) veredicto inválido em %s: %s" % (i.get("id"), i.get("veredicto")))

    # (c) o texto auditado é o que está hoje em factos.jsonl
    for i in itens:
        id_ = i.get("id")
        if id_ not in am:
            continue
        f = por_id.get(id_)
        if f is None:
            erros.append("(c) %s não existe em factos.jsonl" % id_)
            continue
        if sha1_texto(f["gancho"], f["texto"]) != am[id_]["texto_sha1"]:
            erros.append("(c) texto alterado desde a amostra: " + id_)

    # (d) saídas dos lotes = manifesto, sem ficheiros a mais ou a menos
    disco = {}
    for c in sorted(glob.glob(os.path.join(raiz, "base", "c2", "saida", "*.json"))):
        disco[os.path.basename(c)[:-len(".json")]] = sha256_saida(c)
    man_s = manifesto.get("saidas", {})
    for k in sorted(set(man_s) - set(disco)):
        erros.append("(d) saída em falta: " + k)
    for k in sorted(set(disco) - set(man_s)):
        erros.append("(d) saída a mais: " + k)
    for k in sorted(set(man_s) & set(disco)):
        if man_s[k] != disco[k]:
            erros.append("(d) saída alterada: %s (manifesto %s, actual %s)" % (k, man_s[k], disco[k]))

    # (e) factos.jsonl (textos) = manifesto
    texto_factos = "".join("%s %s\n" % (f["id"], sha1_texto(f["gancho"], f["texto"])) for f in facts)
    if sha256_bytes(texto_factos.encode("utf-8")) != manifesto.get("factos_sha256"):
        erros.append("(e) factos_sha256 não bate com o manifesto")

    # (f) o património ficou fora da amostra: é conferido todo, à parte
    pat = {f["id"]: f for f in facts if "OBJECTID" in f["fonte"]["url"]}
    aud_pat, data_pat = [], None
    caminho_pat = os.path.join(c3, "auditoria-patrimonio.json")
    if os.path.exists(caminho_pat):
        with open(caminho_pat, encoding="utf-8") as fh:
            doc = json.load(fh)
        aud_pat, data_pat = doc.get("itens", []), doc.get("data")
    if sorted(str(i.get("id")) for i in aud_pat) != sorted(pat):
        erros.append("(f) auditoria do património não cobre exactamente os %d factos" % len(pat))
    for i in aud_pat:
        f = pat.get(i.get("id"))
        if i.get("veredicto") not in VEREDICTOS:
            erros.append("(f) veredicto inválido em %s" % i.get("id"))
        if f is not None and sha1_texto(f["gancho"], f["texto"]) != i.get("texto_sha1"):
            erros.append("(f) texto alterado desde a conferência: " + i["id"])
        if i.get("veredicto") == "inventado":
            erros.append("(f) inventado no património: %s" % i.get("id"))

    if erros:
        for e in erros:
            print(e, file=sys.stderr)
        print("NÃO PUBLICADO: %d diferença(s)." % len(erros), file=sys.stderr)
        return 1

    inventados = [i for i in itens if i.get("veredicto") == "inventado"]
    distorcidos = [i for i in itens if i.get("veredicto") == "distorcido"]
    if inventados or len(distorcidos) > MAX_DISTORCIDOS:
        for i in inventados + distorcidos:
            print("%s %s: %s" % (i.get("veredicto"), i.get("id"), i.get("problema")), file=sys.stderr)
        print("NÃO PUBLICADO: %d inventado(s), %d distorcido(s) (limite %d)."
              % (len(inventados), len(distorcidos), MAX_DISTORCIDOS), file=sys.stderr)
        return 1

    excl = carrega_excluir(raiz)
    aud = {i["id"]: i for i in itens}
    contagem_estado = Counter()
    for f in facts:
        item, data = aud.get(f["id"]), a.data
        if f["id"] in pat:
            item, data = next(i for i in aud_pat if i["id"] == f["id"]), data_pat
        em_quarentena = (f["licenca"] == "CML-?" or f["id"] in excl
                         or (item is not None and item["veredicto"] == "distorcido"))
        f["estado"] = "quarentena" if em_quarentena else "publicada"
        f["verif"] = {
            "auto": (f.get("verif") or {}).get("auto", "ok"),
            "auditado": data if item is not None else None,
            "veredicto": item["veredicto"] if item is not None else None,
        }
        contagem_estado[f["estado"]] += 1

    escreve(caminho_factos, "".join(json.dumps(f, ensure_ascii=False, sort_keys=True) + "\n" for f in facts))
    print("aplicado (%s): publicada=%d quarentena=%d; auditados=%d (ok=%d, distorcido=%d)"
          % (a.data, contagem_estado["publicada"], contagem_estado["quarentena"], len(itens),
             sum(1 for i in itens if i["veredicto"] == "ok"), len(distorcidos)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
