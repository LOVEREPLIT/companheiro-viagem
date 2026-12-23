# -*- coding: utf-8 -*-
"""C1: funde as fontes brutas em entidades (esquema 2).

Uso: python -X utf8 base/c1_funde.py
Escreve base/factos/entidades.jsonl, conflitos.jsonl, c1_relatorio.json.
Determinista: duas corridas dão os mesmos bytes.
"""
import collections
import json
import os
import re
import sys
import unicodedata
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c1_geo as G  # noqa: E402

DATA = G.DATA
SAIDA = os.path.join(HERE, "factos")
EPOCH = date(1970, 1, 1)
TOURISM_POI = {"museum", "attraction", "artwork", "viewpoint", "gallery"}
LETRA = {"node": "n", "way": "w", "relation": "r"}
SUBST = {
    "dom": "d", "dona": "d", "doutor": "dr", "doutora": "dra",
    "professor": "prof", "professora": "profa", "santo": "sto", "santa": "sta",
    "sao": "s", "general": "gen", "engenheiro": "eng", "coronel": "cor",
    "capitao": "cap", "padre": "pe", "avenida": "av", "rua": "r",
    "travessa": "tv", "trav": "tv", "largo": "lg", "lgo": "lg",
    "praca": "pc", "calcada": "cc", "estrada": "estr", "azinhaga": "az",
    "alameda": "al", "beco": "bc", "escadinhas": "esc", "impasse": "imp",
    "pateo": "pt", "patio": "pt", "vila": "vl", "quinta": "qta", "bairro": "brr",
}
PALAVRAS_LIGACAO = {"de", "da", "do", "dos", "das", "e"}


def nn(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(SUBST.get(t, t) for t in s.split())


def nn2(s):
    return " ".join(t for t in nn(s).split() if t not in PALAVRAS_LIGACAO)


def data_edital(ms):
    if ms is None:
        return None
    return (EPOCH + timedelta(milliseconds=ms)).isoformat()


def ponto_central(partes):
    """Vértice len//2 do troço com mais comprimento (metros)."""
    melhor, melhor_len = None, -1.0
    for parte in partes:
        comp = sum(G.dist_m(parte[i][0], parte[i][1], parte[i + 1][0], parte[i + 1][1])
                   for i in range(len(parte) - 1))
        if comp > melhor_len:
            melhor_len, melhor = comp, parte
    if melhor is None:
        return None
    return list(melhor[len(melhor) // 2])


def ponto_osm(e):
    if "center" in e:
        return e["center"]["lat"], e["center"]["lon"]
    if "lat" in e and "lon" in e:
        return e["lat"], e["lon"]
    return None


def alias_osm(e):
    return "osm:%s%s" % (LETRA[e["type"]], e["id"])


def tipo_poi(t):
    if t.get("tourism") == "museum":
        return "museu"
    if "historic" in t or "memorial" in t:
        return "monumento"
    if t.get("amenity") == "place_of_worship" or "building" in t:
        return "edificio"
    return "lugar"


def ler(rel):
    return G.ler_bruto(rel)


def novo(ents, eid, ent):
    assert eid not in ents, "id repetido: " + eid
    ents[eid] = ent


def liga_via(via, alias, info, d, conflitos_extra):
    """Liga um elemento OSM a uma via CML (alias, nome OSM em outros, homenageado)."""
    if alias not in via["aliases"]:
        via["aliases"].append(alias)
    if info["nome"] != via["nome"] and info["nome"] not in via["outros"]:
        via["outros"].append(info["nome"])
    et = info["etym"]
    if et and et.startswith("Q"):
        if via["homenageia"] is None:
            via["homenageia"] = et
        elif via["homenageia"] != et:
            conflitos_extra.append({
                "id": alias + "|via", "tipo": "via", "motivo": "homenageia_divergente",
                "osm": {"id": alias, "nome": info["nome"], "lat": info["lat"], "lon": info["lon"]},
                "candidatas": [{"id": via["id"], "d": round(d, 1)}],
            })


def mais_perto(ents, lat, lon, ids, filtro, raio):
    melhor = None
    for i in ids:
        if not filtro(ents[i]):
            continue
        p = ents[i]["geo"]["p"]
        d = G.dist_m(lat, lon, p[0], p[1])
        if d <= raio and (melhor is None or d < melhor[0]):
            melhor = (d, i)
    return melhor[1] if melhor else None


def finaliza(ents, wikid, extr):
    """Deriva wd, textos wikipedia e pessoa_viva_possivel. Idempotente."""
    for e in ents.values():
        if e["tipo"] == "via":
            q = e["homenageia"]
        elif e["id"].startswith("wd:"):
            q = e["id"][3:]
        else:
            q = None
        w = wikid.get(q) if q else None
        e["wd"] = None
        textos = [t for t in e["textos"] if t["fonte"] != "wikipedia"]
        if w is not None:
            e["wd"] = {"nasc": list(w.get("nasc", [])), "morte": list(w.get("morte", [])),
                       "ptwiki": w.get("ptwiki")}
            ti = w.get("ptwiki")
            if ti and len((extr.get(ti) or "").strip()) >= 40:
                if e["tipo"] != "via" or w.get("morte"):
                    textos.append({"fonte": "wikipedia", "ref": ti})
                    if e["tipo"] != "via" and ti != e["nome"] and ti not in e["outros"]:
                        e["outros"].append(ti)
        e["textos"] = sorted(textos, key=lambda t: (t["fonte"], t["ref"]))
        r1 = False
        if e["tipo"] == "via" and e["wd"] is not None:
            r1 = bool(e["wd"]["nasc"]) and not e["wd"]["morte"]
        anos = re.findall(r"(?<!\d)\d{4}(?!\d)", e.get("legenda") or "")
        r2 = len(anos) == 1 and int(anos[0]) >= 1900
        e["pessoa_viva_possivel"] = bool(r1 or r2)


def main():
    ents = {}
    conflitos = []
    conflitos_extra = []
    osm_info = {}
    registos = 0
    registos_hist = 0
    duplicados = []
    vias_top = {}

    # 1. Vias (toponímia CML)
    for slug, nome_ficheiro in (("lumiar", "lumiar"), ("benfica", "benfica")):
        d = ler("cml/toponimia-%s-%s.json.gz" % (nome_ficheiro, DATA))
        for f in d["features"]:
            a = f["attributes"]
            registos += 1
            top = a["TOP_ID"]
            hist = a.get("HISTORIAL") or ""
            if len(hist.strip()) >= 40:
                registos_hist += 1
            if top in vias_top:
                duplicados.append(top)
                continue
            eid = "cml:top:%s" % top
            vias_top[top] = eid
            paths = ((f.get("geometry") or {}).get("paths")) or []
            partes = [[[v[1], v[0]] for v in p] for p in paths if p]
            textos = [{"fonte": "cml-top", "ref": str(top)}] if len(hist.strip()) >= 40 else []
            leg = (a.get("LEGENDA") or "").strip() or None
            novo(ents, eid, {
                "id": eid, "aliases": [], "tipo": "via", "nome": a.get("DESIGNACAO") or "",
                "outros": [], "geo": {"p": ponto_central(partes), "partes": partes},
                "freguesia": d["freguesia"], "homenageia": None, "legenda": leg,
                "nomes_anteriores": [x.strip() for x in (a.get("DENOMINACOES_ANTERIORES") or "").split(";") if x.strip()],
                "data_edital": data_edital(a.get("DATA_EDITAL")), "textos": textos,
                "wd": None, "pessoa_viva_possivel": False, "esquema": 2,
            })

    poli = {"lumiar": G.poligono("lumiar"), "benfica": G.poligono("benfica")}
    frg_nome = {"lumiar": "Lumiar", "benfica": "Benfica"}
    wikid = G.ler_bruto("wikidata-%s.json.gz" % DATA)["entidades"]
    extr = G.ler_bruto("wikipedia-pt-%s.json.gz" % DATA)["extractos"]

    idx1, idx2 = collections.defaultdict(list), collections.defaultdict(list)
    for eid, e in ents.items():
        idx1[nn(e["nome"])].append(eid)
        idx2[nn2(e["nome"])].append(eid)

    # 2. OSM -> via
    osm = {s: ler("osm/%s-%s.json.gz" % (s, DATA)) for s in ("lumiar", "benfica")}
    unicos, vistos = [], set()
    for s in ("lumiar", "benfica"):
        for e in osm[s]["elementos"]:
            k = (e["type"], e["id"])
            if k in vistos:
                continue
            vistos.add(k)
            unicos.append((s, e))

    sem_cml = 0
    for s, e in unicos:
        t = e.get("tags", {})
        if "highway" not in t or "name" not in t or "center" not in e:
            continue
        lat, lon = ponto_osm(e)
        alias = alias_osm(e)
        nome_osm = t["name"]
        info = {"nome": nome_osm, "etym": t.get("name:etymology:wikidata"),
                "lat": lat, "lon": lon}
        osm_info[alias] = info
        cands = idx1.get(nn(nome_osm)) or idx2.get(nn2(nome_osm)) or []
        if not cands:
            sem_cml += 1
            continue
        dists = sorted((G.dist_partes_m(lat, lon, ents[v]["geo"]["partes"]), v) for v in cands)
        perto = [(dd, v) for dd, v in dists if dd <= 150]
        if len(perto) == 1:
            dd, v = perto[0]
            liga_via(ents[v], alias, info, dd, conflitos_extra)
            info["ligado"] = v
        else:
            motivo = "ambiguo" if len(perto) >= 2 else "longe"
            conflitos.append({
                "id": alias + "|via", "tipo": "via", "motivo": motivo,
                "osm": {"id": alias, "nome": nome_osm, "lat": lat, "lon": lon},
                "candidatas": [{"id": v, "d": round(dd, 1)} for dd, v in dists],
            })

    # 3. POI OSM
    grupos, ordem = collections.OrderedDict(), []
    for s, e in unicos:
        t = e.get("tags", {})
        if "highway" in t or "name" not in t:
            continue
        p = ponto_osm(e)
        if p is None or not G.dentro_buffer(p[0], p[1], poli[s], 50):
            continue
        eh_poi = ("historic" in t or "memorial" in t or "heritage" in t
                  or t.get("amenity") == "place_of_worship"
                  or t.get("tourism") in TOURISM_POI
                  or ("building" in t and "wikidata" in t))
        if not eh_poi:
            continue
        qid = t.get("wikidata") if str(t.get("wikidata", "")).startswith("Q") else None
        chave = "wd:" + qid if qid else alias_osm(e)
        if chave not in grupos:
            grupos[chave] = []
            ordem.append(chave)
        grupos[chave].append({"alias": alias_osm(e), "nome": t["name"], "tags": t,
                              "lat": p[0], "lon": p[1], "freg": frg_nome[s]})
    culto = set()
    for chave in ordem:
        mem = grupos[chave]
        m0 = mem[0]
        nome = m0["nome"]
        novo(ents, chave, {
            "id": chave, "aliases": sorted({m["alias"] for m in mem if m["alias"] != chave}),
            "tipo": tipo_poi(m0["tags"]), "nome": nome,
            "outros": sorted({m["nome"] for m in mem if m["nome"] != nome}),
            "geo": {"p": [m0["lat"], m0["lon"]]}, "freguesia": m0["freg"],
            "homenageia": None, "legenda": None, "nomes_anteriores": [],
            "data_edital": None, "textos": [], "wd": None,
            "pessoa_viva_possivel": False, "esquema": 2,
        })
        if any(m["tags"].get("amenity") == "place_of_worship" for m in mem):
            culto.add(chave)
    poi_ids = list(ordem)

    def nomes_de(i):
        return {nn(ents[i]["nome"])} | {nn(x) for x in ents[i]["outros"]}

    # 4. Património 11/12 e casas religiosas
    pat_na = pat_cas = 0
    for camada in ("11", "12"):
        d = ler("cml/patrimonio%s-%s.json.gz" % (camada, DATA))
        for f in d["features"]:
            a = f["attributes"]
            g = f.get("geometry") or {}
            if g.get("x") is None or g.get("y") is None:
                continue
            lat, lon = g["y"], g["x"]
            dist = {s: G.dist_poligono(lat, lon, poli[s]) for s in ("lumiar", "benfica")}
            if min(dist.values()) > 50:
                continue
            pat_na += 1
            frg = "Lumiar" if dist["lumiar"] <= dist["benfica"] else "Benfica"
            ref = "%s:%s" % (camada, a["OBJECTID"])
            nome = a.get("INF_NOME") or ""
            desc = (a.get("INF_DESCRICAO") or "").strip()
            texto = [{"fonte": "cml-pat", "ref": ref}] if len(desc) >= 40 else []
            k = nn(nome)
            alvo = mais_perto(ents, lat, lon, poi_ids,
                              lambda e, k=k: bool(k) and k in nomes_de(e["id"]), 100) if k else None
            if alvo is not None:
                pat_cas += 1
                e = ents[alvo]
                e["aliases"].append("cml:pat:%s" % ref)
                if nome and nome != e["nome"] and nome not in e["outros"]:
                    e["outros"].append(nome)
                e["textos"].extend(texto)
            else:
                novo(ents, "cml:pat:%s" % ref, {
                    "id": "cml:pat:%s" % ref, "aliases": [], "tipo": "monumento", "nome": nome,
                    "outros": [], "geo": {"p": [lat, lon]}, "freguesia": frg, "homenageia": None,
                    "legenda": None, "nomes_anteriores": [], "data_edital": None,
                    "textos": texto, "wd": None, "pessoa_viva_possivel": False, "esquema": 2,
                })

    d = ler("cml/casas_religiosas-%s.json.gz" % DATA)
    casas_cas = casas_na = 0
    for f in d["features"]:
        a = f["attributes"]
        g = f.get("geometry") or {}
        if g.get("x") is None or g.get("y") is None:
            continue
        lat, lon = g["y"], g["x"]
        dist = {s: G.dist_poligono(lat, lon, poli[s]) for s in ("lumiar", "benfica")}
        if min(dist.values()) > 50:
            continue
        casas_na += 1
        frg = "Lumiar" if dist["lumiar"] <= dist["benfica"] else "Benfica"
        nome = a.get("DESIGNACAO") or ""
        alvo = mais_perto(ents, lat, lon, poi_ids, lambda e: e["id"] in culto, 100)
        if alvo is not None:
            casas_cas += 1
            e = ents[alvo]
            e["aliases"].append("cml:rel:%s" % a["OBJECTID"])
            if nome and nome != e["nome"] and nome not in e["outros"]:
                e["outros"].append(nome)
        else:
            novo(ents, "cml:rel:%s" % a["OBJECTID"], {
                "id": "cml:rel:%s" % a["OBJECTID"], "aliases": [], "tipo": "edificio",
                "nome": nome, "outros": [], "geo": {"p": [lat, lon]}, "freguesia": frg,
                "homenageia": None, "legenda": None, "nomes_anteriores": [],
                "data_edital": None, "textos": [], "wd": None,
                "pessoa_viva_possivel": False, "esquema": 2,
            })

    # 5. Decisões de conflitos (no fim da ligação OSM)
    dec_path = os.path.join(SAIDA, "conflitos_decididos.jsonl")
    desvios = []
    if os.path.exists(dec_path):
        with open(dec_path, encoding="utf-8") as fh:
            decisoes = [json.loads(x) for x in fh if x.strip()]
        por_id = {c["id"]: c for c in conflitos}
        for dec in sorted(decisoes, key=lambda x: x["id"]):
            c = por_id.get(dec["id"])
            if c is None:
                desvios.append("decisão sem conflito: " + dec["id"])
                continue
            c["decisao"] = dec["decisao"]
            c["razao"] = dec.get("razao")
            if dec["decisao"] == "casar":
                alvo = dec.get("alvo")
                if alvo not in ents or ents[alvo]["tipo"] != "via":
                    desvios.append("alvo inválido para " + dec["id"])
                    continue
                alias = c["osm"]["id"]
                liga_via(ents[alvo], alias, osm_info[alias], 0.0, [])
                c["alvo"] = alvo

    # 6. Derivados (wd, textos wikipedia, pessoa viva)
    finaliza(ents, wikid, extr)

    # 7. Saídas
    os.makedirs(SAIDA, exist_ok=True)
    ordenadas = [ents[k] for k in sorted(ents)]
    for e in ordenadas:
        e["aliases"] = sorted(set(e["aliases"]))
        e["outros"] = sorted(set(e["outros"]))
    with open(os.path.join(SAIDA, "entidades.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
        for e in ordenadas:
            fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")
    conf_all = sorted(conflitos + conflitos_extra, key=lambda c: c["id"])
    ids_c = [c["id"] for c in conf_all]
    assert len(ids_c) == len(set(ids_c)), "ids de conflito repetidos"
    with open(os.path.join(SAIDA, "conflitos.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
        for c in conf_all:
            fh.write(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n")

    vias = [e for e in ordenadas if e["tipo"] == "via"]
    ids_ent = [e["id"] for e in ordenadas]
    assert len(ids_ent) == len(set(ids_ent)), "ids de entidade repetidos"
    fora = []
    for e in ordenadas:
        p = e["geo"]["p"]
        if p is None or e["freguesia"].lower() not in poli:
            continue
        # vias de fronteira: conta qualquer vértice, não só o central
        pontos = [v for parte in e["geo"].get("partes", []) for v in parte] or [p]
        if all(G.dist_poligono(a, b, poli[e["freguesia"].lower()]) > 50 for a, b in pontos):
            fora.append(e["id"])
    rel = {
        "toponimos_registos": registos,
        "toponimos_unicos": len(vias_top),
        "com_historial": sum(1 for v in vias if any(t["fonte"] == "cml-top" for t in v["textos"])),
        "com_historial_registos": registos_hist,
        "com_historial_casados_osm": sum(1 for v in vias if any(t["fonte"] == "cml-top" for t in v["textos"]) and any(a.startswith("osm:") for a in v["aliases"])),
        "vias_multi": sum(1 for v in vias if len(v["geo"]["partes"]) > 1),
        "partes": sum(len(v["geo"]["partes"]) for v in vias),
        "poi_osm": len(poi_ids),
        "patrimonio_na_freguesia": pat_na,
        "patrimonio_casado": pat_cas,
        "casas_rel": casas_cas,
        "casas_rel_na_freguesia": casas_na,
        "entidades_total": len(ordenadas),
        "entidades_por_tipo": dict(sorted(collections.Counter(e["tipo"] for e in ordenadas).items())),
        "entidades_com_texto": sum(1 for e in ordenadas if e["textos"]),
        "pessoa_viva_possivel": [e["id"] for e in ordenadas if e["pessoa_viva_possivel"]],
        "fora_poligono": fora,
        "conflitos_por_tipo": dict(sorted(collections.Counter("%s:%s" % (c["tipo"], c["motivo"]) for c in conf_all).items())),
        "osm_vias_sem_cml": sem_cml,
        "duplicados_top": sorted(duplicados),
        "desvios_decisoes": desvios,
    }
    with open(os.path.join(SAIDA, "c1_relatorio.json"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rel, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
    print(json.dumps(rel, ensure_ascii=False, sort_keys=True, indent=1))


if __name__ == "__main__":
    main()
