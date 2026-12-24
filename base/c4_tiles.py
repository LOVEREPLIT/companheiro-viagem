# -*- coding: utf-8 -*-
"""C4: gera os tiles da base geo (esquema 2). Sem efeitos ao importar.

Uso:
  python -X utf8 base/c4_tiles.py --modo dev   --versao AAAA-MM-DD --saida PASTA [--raiz PASTA]
  python -X utf8 base/c4_tiles.py --modo final --versao AAAA-MM-DD [--saida PASTA] [--raiz PASTA]

dev:   inclui quarentena + publicada, marca estado "dev", recusa escrever dentro de docs/ (exige --saida).
final: inclui so publicada, marca estado "auditado", escreve em docs/base/ por defeito (apaga t/*.json antes).

Entradas (sob --raiz, por defeito a raiz do projecto):
  base/factos/entidades.jsonl, base/factos/factos.jsonl

Saidas: indice.json e t/<gh6>.json (uma linha JSON por tile, UTF-8, LF).
"""
import argparse
import gzip
import hashlib
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c1_geo  # noqa: E402  (so funcoes puras; sem efeitos ao importar)

RAIZ_PADRAO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"
R = 6371000.0
TOL_VIA = 5.0          # metros
TOL_FREG = 20.0        # metros
MAX_PTS_VIA = 150
PASSO_AMOSTRA = 100.0  # metros
CASAS = 5

CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
ATRIBUICAO_FIXA = [
    {"fonte": "Câmara Municipal de Lisboa, Toponímia", "licenca": "CC0", "url": CC0_URL},
    {"fonte": "Colaboradores do OpenStreetMap", "licenca": "ODbL", "url": "https://www.openstreetmap.org/copyright"},
    {"fonte": "Wikipédia", "licenca": "CC BY-SA 4.0", "url": "https://creativecommons.org/licenses/by-sa/4.0/"},
    {"fonte": "Wikidata", "licenca": "CC0", "url": CC0_URL},
]


def gh(lat, lon, n=6):
    """Geohash padrão (base32, bits alternados lon/lat a começar por lon)."""
    lat_i = [-90.0, 90.0]
    lon_i = [-180.0, 180.0]
    out = []
    bits = 0
    ch = 0
    par = True
    while len(out) < n:
        if par:
            mid = (lon_i[0] + lon_i[1]) / 2.0
            if lon > mid:
                ch = (ch << 1) | 1
                lon_i[0] = mid
            else:
                ch <<= 1
                lon_i[1] = mid
        else:
            mid = (lat_i[0] + lat_i[1]) / 2.0
            if lat > mid:
                ch = (ch << 1) | 1
                lat_i[0] = mid
            else:
                ch <<= 1
                lat_i[1] = mid
        par = not par
        bits += 1
        if bits == 5:
            out.append(BASE32[ch])
            bits = 0
            ch = 0
    return "".join(out)


def _proj(lat0, lon0):
    kx = math.radians(1.0) * R * math.cos(math.radians(lat0))
    ky = math.radians(1.0) * R

    def f(p):
        return ((p[1] - lon0) * kx, (p[0] - lat0) * ky)
    return f


def _dist_seg_xy(p, a, b):
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    den = dx * dx + dy * dy
    if den == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / den
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def dp_indices(xy, tol):
    """Douglas-Peucker sobre uma polilinha em metros. Devolve os indices a manter."""
    n = len(xy)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    pilha = [(0, n - 1)]
    while pilha:
        a, b = pilha.pop()
        melhor, bd = -1, -1.0
        for i in range(a + 1, b):
            d = _dist_seg_xy(xy[i], xy[a], xy[b])
            if d > bd:
                bd, melhor = d, i
        if melhor >= 0 and bd > tol:
            keep[melhor] = True
            pilha.append((a, melhor))
            pilha.append((melhor, b))
    return [i for i in range(n) if keep[i]]


def simplifica_via(partes):
    """DP por parte, distancia ao segmento. Sobe 5 m ate caber em 150 pontos.

    Devolve (partes simplificadas, tolerancia usada).
    """
    lats = [p[0] for parte in partes for p in parte]
    lons = [p[1] for parte in partes for p in parte]
    f = _proj(sum(lats) / len(lats), sum(lons) / len(lons))
    xy = [[f(p) for p in parte] for parte in partes]
    tol = TOL_VIA
    while True:
        idx = [dp_indices(x, tol) for x in xy]
        if sum(len(i) for i in idx) <= MAX_PTS_VIA:
            break
        tol += 5.0
        if tol > 100000:
            raise RuntimeError("via sem solucao abaixo de 150 pontos")
    simp = [[partes[k][i] for i in idx[k]] for k in range(len(partes))]
    return simp, tol


def amostra(parte):
    """Vertices + pontos a cada 100 m em cada segmento (dentro da parte)."""
    pts = []
    for i, p in enumerate(parte):
        pts.append(p)
        if i + 1 < len(parte):
            a, b = p, parte[i + 1]
            L = c1_geo.dist_m(a[0], a[1], b[0], b[1])
            if L <= 0:
                continue
            k = int(L // PASSO_AMOSTRA)
            for j in range(1, k + 1):
                t = j * PASSO_AMOSTRA / L
                pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return pts


def arredonda(parte):
    return [[round(p[0], CASAS), round(p[1], CASAS)] for p in parte]


def ler_jsonl(caminho):
    with open(caminho, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def escreve(caminho, texto):
    ultimo = None
    for _ in range(5):
        try:
            os.makedirs(os.path.dirname(caminho), exist_ok=True)
            with open(caminho, "w", encoding="utf-8", newline="\n") as f:
                f.write(texto)
            return
        except OSError as e:  # OneDrive pode bloquear o ficheiro por instantes
            ultimo = e
            time.sleep(0.5)
    raise ultimo


def apaga_tiles(pasta):
    tdir = os.path.join(pasta, "t")
    if not os.path.isdir(tdir):
        return
    for nome in os.listdir(tdir):
        if nome.endswith(".json"):
            for _ in range(5):
                try:
                    os.remove(os.path.join(tdir, nome))
                    break
                except OSError:
                    time.sleep(0.5)


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def sha1(txt):
    return hashlib.sha1(txt.encode("utf-8")).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--modo", required=True, choices=["dev", "final"])
    ap.add_argument("--versao", required=True)
    ap.add_argument("--saida", default=None)
    ap.add_argument("--raiz", default=RAIZ_PADRAO)
    a = ap.parse_args(argv)

    raiz = os.path.abspath(a.raiz)
    docs = os.path.join(raiz, "docs")
    if a.modo == "dev":
        if not a.saida:
            print("ERRO: modo dev exige --saida")
            return 2
        saida = os.path.abspath(a.saida)
        if os.path.commonpath([saida, docs]) == docs:
            print("ERRO: modo dev recusa escrever dentro de docs/")
            return 2
    else:
        saida = os.path.abspath(a.saida) if a.saida else os.path.join(docs, "base")

    ent_path = os.path.join(raiz, "base", "factos", "entidades.jsonl")
    fac_path = os.path.join(raiz, "base", "factos", "factos.jsonl")
    if not os.path.exists(fac_path):
        print("ERRO: não existe %s" % fac_path)
        return 2
    entidades = sorted(ler_jsonl(ent_path), key=lambda e: e["id"])
    ent_por_id = {e["id"]: e for e in entidades}
    estados = {"quarentena", "publicada"} if a.modo == "dev" else {"publicada"}
    facts = sorted([f for f in ler_jsonl(fac_path) if f.get("estado") in estados],
                   key=lambda f: f["id"])

    # Validacoes
    erros = []
    for f in facts:
        if f["entidade"] not in ent_por_id:
            erros.append("facto %s sem entidade %s" % (f["id"], f["entidade"]))
        if a.modo == "final" and f["licenca"] == "CML-?":
            erros.append("facto publicado com licença CML-?: %s" % f["id"])
        if a.modo == "final" and "OBJECTID" in f["fonte"]["url"] and (f.get("verif") or {}).get("veredicto") != "ok":
            erros.append("património publicado sem conferência: %s" % f["id"])
    if erros:
        for e in erros[:20]:
            print("ERRO:", e)
        return 1

    # Geometria e casa de cada entidade
    info = {}
    tiles_set = set()
    desvio_max = 0.0
    max_pts = 0
    for e in entidades:
        p = e["geo"]["p"]
        casa = gh(p[0], p[1], 6)
        d = {"casa": casa, "toca": {casa}}
        tiles_set.add(casa)
        if e["tipo"] == "via":
            orig = [part for part in e["geo"]["partes"] if part]
            simp, tol = simplifica_via(orig)
            if tol == TOL_VIA:
                for k, parte in enumerate(orig):
                    for pt in parte:
                        dv = c1_geo.dist_partes_m(pt[0], pt[1], [simp[k]])
                        desvio_max = max(desvio_max, dv)
            n_pts = sum(len(x) for x in simp)
            max_pts = max(max_pts, n_pts)
            por_parte = []
            for k in range(len(orig)):
                ts = set()
                for pt in amostra(orig[k]) + amostra(simp[k]):
                    ts.add(gh(pt[0], pt[1], 6))
                por_parte.append(ts)
            toca = set()
            for ts in por_parte:
                toca |= ts
            toca.add(casa)
            d.update({"simp": [arredonda(x) for x in simp], "por_parte": por_parte, "toca": toca})
            tiles_set |= toca
        info[e["id"]] = d

    # Factos por entidade (incluidos)
    facts_por_ent = {}
    for f in facts:
        facts_por_ent.setdefault(f["entidade"], []).append(f)

    # Tiles
    tiles = {}
    for t in sorted(tiles_set):
        tiles[t] = {"entidades": [], "factos": [], "stubs": []}
    for e in entidades:
        d = info[e["id"]]
        ent = {"id": e["id"], "nome": e["nome"], "tipo": e["tipo"],
               "p": [round(e["geo"]["p"][0], CASAS), round(e["geo"]["p"][1], CASAS)],
               "freguesia": e["freguesia"]}
        if e.get("outros"):
            ent["outros"] = e["outros"]
        if e["tipo"] == "via":
            ent["partes"] = d["simp"]
            for t in sorted(d["toca"]):
                if t == d["casa"]:
                    continue
                partes_t = [d["simp"][k] for k in range(len(d["simp"]))
                            if t in d["por_parte"][k]]
                if partes_t:
                    tiles[t]["stubs"].append({"id": e["id"], "nome": e["nome"], "tipo": "via",
                                              "freguesia": e["freguesia"], "partes": partes_t,
                                              "tile_casa": d["casa"]})
        tiles[d["casa"]]["entidades"].append(ent)
    for f in facts:
        casa = info[f["entidade"]]["casa"]
        tiles[casa]["factos"].append({
            "id": f["id"], "entidade": f["entidade"], "faceta": f["faceta"], "gancho": f["gancho"],
            "texto": f["texto"], "fonte": {"url": f["fonte"]["url"], "titulo": f["fonte"]["titulo"]},
            "licenca": f["licenca"], "confianca": f["confianca"], "chave_dito": f["chave_dito"]})

    # completo: via e poi com texto, nao excluidos por pessoa viva, que tocam/casam no tile
    def tem_facto(eid):
        return len(facts_por_ent.get(eid, [])) >= 1

    def exigido(e):
        return bool(e.get("textos")) and not e.get("pessoa_viva_possivel")

    atrib = list(ATRIBUICAO_FIXA)
    if any(f["fonte"]["titulo"].startswith("Património (CML)") for f in facts):
        atrib.insert(1, {"fonte": "Câmara Municipal de Lisboa, Património", "licenca": "CC0", "url": CC0_URL})

    estado = "dev" if a.modo == "dev" else "auditado"

    indice_tiles = {}
    total_bytes = 0
    total_gz = 0
    max_gz = 0
    n_stubs = 0
    n_factos_tiles = 0
    n_completo_via = 0
    resultado_textos = []
    for t in sorted(tiles):
        tl = tiles[t]
        tl["entidades"].sort(key=lambda x: x["id"])
        tl["factos"].sort(key=lambda x: x["id"])
        tl["stubs"].sort(key=lambda x: x["id"])
        n_stubs += len(tl["stubs"])
        completo = {"via": True, "poi": True}
        for e in entidades:
            if not exigido(e):
                continue
            d = info[e["id"]]
            if e["tipo"] == "via":
                if t in d["toca"] and not tem_facto(e["id"]):
                    completo["via"] = False
            elif d["casa"] == t and not tem_facto(e["id"]):
                completo["poi"] = False
        if completo["via"]:
            n_completo_via += 1
        obj = {"esquema": 2, "tile": t, "entidades": tl["entidades"],
               "factos": tl["factos"], "stubs": tl["stubs"]}
        txt = dumps(obj)
        resultado_textos.append((t, txt))
        b = txt.encode("utf-8")
        gz = len(gzip.compress(b, 9))
        total_bytes += len(b)
        total_gz += gz
        max_gz = max(max_gz, gz)
        n_factos_tiles += len(tl["factos"])
        indice_tiles[t] = {"hash": sha1(txt)[:10], "n_factos": len(tl["factos"]), "completo": completo}

    # Freguesias (DP 20 m)
    freg = {}
    for nome, slug in [("Lumiar", "lumiar"), ("Benfica", "benfica")]:
        aneis = c1_geo.poligono(slug)
        saida_aneis = []
        for anel in aneis:
            pts = [(p[0], p[1]) for p in anel]
            lat0 = sum(p[0] for p in pts) / len(pts)
            lon0 = sum(p[1] for p in pts) / len(pts)
            f = _proj(lat0, lon0)
            xy = [f(p) for p in pts + [pts[0]]]
            idx = dp_indices(xy, TOL_FREG)
            seq = [pts[i % len(pts)] for i in idx if i < len(pts)]
            saida_aneis.append(arredonda(seq))
        freg[nome] = saida_aneis

    indice = {"esquema": 2, "versao": a.versao, "estado": estado, "atribuicao": atrib,
              "tiles": indice_tiles, "freguesias": freg}
    txt_indice = dumps(indice)

    # Verificacoes do que se publica
    if a.modo == "final":
        for t, txt in resultado_textos + [("indice", txt_indice)]:
            for mau in ('"pontos"', "CML-?", "quarentena"):
                if mau in txt:
                    print("ERRO: %s contém %s" % (t, mau))
                    return 1

    if a.modo == "final":
        apaga_tiles(saida)
    for t, txt in resultado_textos:
        escreve(os.path.join(saida, "t", t + ".json"), txt)
    escreve(os.path.join(saida, "indice.json"), txt_indice)

    soma_facts = sum(v["n_factos"] for v in indice_tiles.values())
    print("modo=%s versao=%s estado=%s saida=%s" % (a.modo, a.versao, estado, saida))
    print("facts incluídos=%d  soma n_factos=%d  %s" % (
        len(facts), soma_facts, "OK" if soma_facts == len(facts) else "ERRO"))
    print("tiles=%d  stubs=%d  completo.via=%d/%d" % (
        len(tiles), n_stubs, n_completo_via, len(tiles)))
    print("desvio máximo vértices (vias tolerância 5 m) = %.3f m" % desvio_max)
    print("máximo de pontos numa via = %d (limite %d)" % (max_pts, MAX_PTS_VIA))
    print("tamanho total = %d bytes (gzip %d); maior tile gzip = %d bytes (limite 60 KB)" % (
        total_bytes, total_gz, max_gz))
    return 0


if __name__ == "__main__":
    sys.exit(main())
