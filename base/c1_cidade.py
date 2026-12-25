"""C0/C1 das cinco cidades: recolhe (Wikidata, Wikipédia, património CC0 do Porto), funde e prepara lotes.

Uso: python -X utf8 base/c1_cidade.py [--cidade SLUG]
Escreve em base/cidades/<slug>/base/{bruto,factos,c2/lotes}. Pedidos guardados em base/cidades/cache/
(fora do git), por isso repetir é barato. Só biblioteca padrão.
"""
import argparse, datetime, gzip, hashlib, json, math, os, re, sqlite3, struct, sys, time
import unicodedata, urllib.parse, urllib.request
from difflib import SequenceMatcher

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from c2_checks import corta_frases, limpa  # noqa: E402
from c2_prepara import parte, escreve  # noqa: E402

CIDADES = os.path.join(AQUI, "cidades")
CACHE = os.path.join(CIDADES, "cache")
HOJE = datetime.date.today().isoformat()
UA = {"User-Agent": "companheiro-viagem/1.0 (base geo)"}

# QIDs confirmados por wbsearchentities a 24/12/2026 (sondagem); tecto = entidades por cidade
CONF = {
    "porto": {"nome": "Porto", "rel": 3372453, "tecto": 340},
    "coimbra": {"nome": "Coimbra", "rel": 5379538, "tecto": 300},
    "gaia": {"nome": "Vila Nova de Gaia", "rel": 3382115, "tecto": 200},
    "aveiro": {"nome": "Aveiro", "rel": 5325138, "tecto": 170},
    "leiria": {"nome": "Leiria", "rel": 5399202, "tecto": 180},
}
MAX_FRASES = 30
# tipos do Wikidata que não são sítios que se contem a quem passa
FORA_TIPO = re.compile(r"freguesia|esta[çc][ãa]o|apeadeiro|paragem|escola|agrupamento|empresa|clube|equipa|jornal|"
                       r"r[áa]dio|evento|festival|organiza[çc][ãa]o|associa[çc][ãa]o|distrito|concelho|munic[íi]pio|"
                       r"linha |partido|banda|editora|temporada|edi[çc][ãa]o|elei[çc]|competi|torneio|hospital privado|"
                       r"antiga freguesia|cidade|vila|localidade|diocese|arquidiocese|col[ée]gio privado|ser humano|"
                       r"crime|incidente|acidente|programa|s[ée]rie|filme|livro|[áa]lbum|can[çc][ãa]o|bacia|regi[ãa]o|acontecimento|batalha|cerco|massacre|unidade|ag[êe]ncia|governo|tribunal")
FORA_SECCAO = re.compile(r"^==+\s*(Ver tamb[ée]m|Refer[êe]ncias|Liga[çc][õo]es externas|Bibliografia|Notas|Galeria|"
                         r"Fontes|Leitura adicional)\b", re.I | re.M)


def pede(url, dados=None, pausa=1.0, acc="application/json"):
    """GET/POST com cache em disco e repetição em 429/5xx."""
    os.makedirs(CACHE, exist_ok=True)
    f = os.path.join(CACHE, hashlib.sha1((url + str(dados)).encode()).hexdigest()[:20] + ".bin")
    if os.path.exists(f):
        with open(f, "rb") as fh:
            return fh.read()
    for t in range(12):
        try:
            req = urllib.request.Request(url, dados, dict(UA, Accept=acc))
            with urllib.request.urlopen(req, timeout=180) as r:
                b = r.read()
            if b.startswith(b'{"error'):   # erro dentro de um 200: não guardar em cache
                raise OSError("429 " + b[:80].decode("utf8", "replace"))
            with open(f, "wb") as fh:
                fh.write(b)
            time.sleep(pausa)
            return b
        except Exception as e:  # noqa: BLE001
            espera = min(30 * (t + 1), 150) if "429" in str(e) else 8 * (t + 1)
            print("  repete em %ss: %s %s" % (espera, urllib.parse.urlsplit(url).netloc, str(e)[:60]))
            time.sleep(espera)
    raise SystemExit("falhou: " + url[:120])


def norm(s):
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s).split())


def dist_m(a, b):
    k = math.cos(math.radians(a[0]))
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * k)


# ---------- Wikidata ----------
def qid_de(nome):
    u = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "wbsearchentities", "search": nome, "language": "pt", "format": "json", "limit": 8})
    for x in json.loads(pede(u))["search"]:
        d = (x.get("description") or "").lower()
        if re.search(r"munic[íi]pio|concelho|municipality|cidade|city", d) and "portugal" in d:
            return x["id"]
    raise SystemExit("sem QID para " + nome)


def concelho_qid(nome):
    """QID do concelho: a entidade cujo P31 é 'município de Portugal' (Q13217644)."""
    q = ('SELECT ?i WHERE { ?i wdt:P31 wd:Q13217644; rdfs:label "%s"@pt }' % nome)
    r = sparql(q)
    if len(r) != 1:
        raise SystemExit("QID ambíguo para %s: %s" % (nome, r))
    return r[0]["i"].rsplit("/", 1)[1]


def sparql(q):
    b = pede("https://query.wikidata.org/sparql", urllib.parse.urlencode({"query": q, "format": "json"}).encode(),
             pausa=5, acc="application/sparql-results+json")
    return [{k: v["value"] for k, v in x.items()} for x in json.loads(b)["results"]["bindings"]]


def sitios_wikidata(qid):
    q = """SELECT ?i ?iLabel ?c ?art (GROUP_CONCAT(DISTINCT ?tl; separator="|") AS ?tipos) (SAMPLE(?herit) AS ?h) WHERE {
      ?i wdt:P131* wd:%s; wdt:P625 ?c .
      ?art schema:about ?i; schema:isPartOf <https://pt.wikipedia.org/> .
      FILTER NOT EXISTS { ?i wdt:P31 wd:Q5 }
      OPTIONAL { ?i wdt:P31 ?t . ?t rdfs:label ?tl FILTER(lang(?tl)="pt") }
      OPTIONAL { ?i wdt:P1435 ?herit }
      SERVICE wikibase:label { bd:serviceParam wikibase:language "pt". }
    } GROUP BY ?i ?iLabel ?c ?art""" % qid
    out = {}
    for x in sparql(q):
        i = x["i"].rsplit("/", 1)[1]
        m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", x["c"])
        if i == qid or not m or i in out:
            continue
        out[i] = {"wd": i, "nome": x["iLabel"], "p": [float(m.group(2)), float(m.group(1))],
                  "tipos": [t for t in x.get("tipos", "").split("|") if t], "classificado": "h" in x,
                  "titulo": urllib.parse.unquote(x["art"].rsplit("/wiki/", 1)[1]).replace("_", " ")}
    return out


# ---------- Wikipédia ----------
def artigo(titulo):
    u = "https://pt.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "query", "prop": "extracts|revisions", "rvprop": "ids", "explaintext": 1, "redirects": 1,
         "titles": titulo, "format": "json", "formatversion": 2})
    p = json.loads(pede(u, pausa=1.2))["query"]["pages"][0]
    if p.get("missing"):
        return None
    t = p.get("extract") or ""
    m = FORA_SECCAO.search(t)
    if m:
        t = t[:m.start()]
    t = re.sub(r"^==+[^=\n]+==+\s*$", " ", t, flags=re.M)
    rev = p["revisions"][0]["revid"]
    url = "https://pt.wikipedia.org/w/index.php?" + urllib.parse.urlencode(
        {"title": p["title"].replace(" ", "_"), "oldid": rev})
    return {"titulo": "Wikipédia: " + p["title"], "url": url, "texto": t.strip()}


def seccoes_concelho(titulo):
    """Secções de História e de Economia do artigo do concelho, com título, URL e revisão."""
    r = api("https://pt.wikipedia.org/w/api.php", action="query", prop="extracts|revisions", rvprop="ids",
            explaintext=1, redirects=1, titles=titulo)
    pg = r["query"]["pages"][0]
    url = "https://pt.wikipedia.org/w/index.php?" + urllib.parse.urlencode(
        {"title": pg["title"].replace(" ", "_"), "oldid": pg["revisions"][0]["revid"]})
    partes = re.split(r"^== *([^=].*?) *== *$", pg["extract"], flags=re.M)
    out = {}
    for tit, corpo in zip(partes[1::2], partes[2::2]):
        for chave, padrao in (("historia", r"(?i)^hist[óo]ria"), ("economia", r"(?i)^(economia|ind[úu]stria|turismo)")):
            if re.match(padrao, tit):
                out[chave] = out.get(chave, "") + " " + re.sub(r"^==+[^=\n]+==+\s*$", " ", corpo, flags=re.M)
    return pg["title"], url, {k: v.strip() for k, v in out.items() if len(v.strip()) > 200}


# ---------- contorno e pesquisa por coordenadas ----------
def contorno(rel):
    """Anéis exteriores [(lat, lon)] do concelho (OSM, ODbL), via Nominatim."""
    u = "https://nominatim.openstreetmap.org/lookup?osm_ids=R%d&polygon_geojson=1&format=json" % rel
    g = json.loads(pede(u, pausa=2))[0]["geojson"]
    polis = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    return [[(y, x) for x, y in p[0]] for p in polis]


def dentro(p, aneis):
    lat, lon = p
    for an in aneis:
        c = False
        for i in range(len(an)):
            (a1, o1), (a2, o2) = an[i - 1], an[i]
            if (a1 > lat) != (a2 > lat) and lon < (o2 - o1) * (lat - a1) / (a2 - a1) + o1:
                c = not c
        if c:
            return True
    return False


def api(base, **k):
    k.update(format="json", formatversion=2)
    return json.loads(pede(base + "?" + urllib.parse.urlencode(k), pausa=1.2))


def sitios_geo(aneis, ja):
    """Artigos da Wikipédia com coordenadas dentro do concelho que o Wikidata não ligou a ele."""
    lats = [p[0] for a in aneis for p in a]
    lons = [p[1] for a in aneis for p in a]
    achados = {}
    passo = 0.027  # ~3 km
    lat = min(lats)
    while lat <= max(lats) + passo / 2:
        lon = min(lons)
        while lon <= max(lons) + passo / 2:
            if any(dentro((lat + dy, lon + dx), aneis) for dy in (-.012, 0, .012) for dx in (-.016, 0, .016)):
                r = api("https://pt.wikipedia.org/w/api.php", action="query", list="geosearch",
                        gscoord="%.4f|%.4f" % (lat, lon), gsradius=2300, gslimit=500, gsnamespace=0)
                for x in r["query"]["geosearch"]:
                    if dentro((x["lat"], x["lon"]), aneis):
                        achados[x["title"]] = [x["lat"], x["lon"]]
            lon += passo * 1.3
        lat += passo
    titulos = sorted(t for t in achados if t not in ja)
    qids = {}
    for i in range(0, len(titulos), 50):
        r = api("https://pt.wikipedia.org/w/api.php", action="query", prop="pageprops", ppprop="wikibase_item",
                titles="|".join(titulos[i:i + 50]))
        for pg in r["query"]["pages"]:
            q = (pg.get("pageprops") or {}).get("wikibase_item")
            if q:
                qids[q] = pg["title"]
    ids = sorted(qids)
    tipos, classif = {}, {}
    for i in range(0, len(ids), 50):
        r = api("https://www.wikidata.org/w/api.php", action="wbgetentities", ids="|".join(ids[i:i + 50]),
                props="claims")
        for q, e in r["entities"].items():
            cl = e.get("claims") or {}
            tipos[q] = [c["mainsnak"]["datavalue"]["value"]["id"] for c in cl.get("P31", [])
                        if "datavalue" in c["mainsnak"]]
            classif[q] = "P1435" in cl
    tids = sorted({t for v in tipos.values() for t in v})
    nomes = {}
    for i in range(0, len(tids), 50):
        r = api("https://www.wikidata.org/w/api.php", action="wbgetentities", ids="|".join(tids[i:i + 50]),
                props="labels", languages="pt|pt-br")
        for q, e in r["entities"].items():
            lab = e.get("labels") or {}
            nomes[q] = (lab.get("pt") or lab.get("pt-br") or {}).get("value", "")
    out = {}
    for q, t in qids.items():
        if "Q5" in tipos.get(q, []):
            continue
        out[q] = {"wd": q, "nome": re.sub(r" \([^)]*\)$", "", t), "p": achados[t], "titulo": t,
                  "tipos": [nomes.get(x, "") for x in tipos.get(q, [])], "classificado": classif.get(q, False)}
    return out


VIAS = {"R.": "Rua", "Av.": "Avenida", "Pr.": "Praça", "Lg.": "Largo", "L.": "Largo", "Tv.": "Travessa",
        "Cç.": "Calçada", "Al.": "Alameda", "Cpo.": "Campo", "Esc.": "Escadas", "Pç.": "Praça"}


def morada(toponimo, numero):
    """«Professor José Valente (R. do)» -> «Rua do Professor José Valente, 4»."""
    t = limpa(str(toponimo or "")).strip()
    m = re.match(r"^(.*?)\s*\(([^\s)]+)\s*([^)]*)\)$", t)
    if m:
        t = " ".join(x for x in (VIAS.get(m.group(2), m.group(2)), m.group(3), m.group(1)) if x)
    n_ = str(numero or "").strip()
    return t + (", " + n_ if t and re.match(r"^\d+[\w -]{0,8}$", n_) else "")


# ---------- Porto: carta de património do PDM 2021 (CC0) ----------
GPKG = ("https://dadosabertos.cm-porto.pt/dataset/6ad12c0d-9e19-11f1-84ed-6abdb6d5cf34/resource/"
        "04be4759-e9b3-44ec-a09d-61e2b51240af/download/po_cpi.gpkg")
PAGINA = ("https://opendata.porto.digital/dataset/carta-de-patrimonio-i-patrimonio-urbanistico-e-"
          "arquitetonico-e-patrimonio-natural-pdm-2021")


def tm06_para_wgs84(x, y):
    """Inversa da Transversa de Mercator de EPSG:3763 (GRS80)."""
    a, f = 6378137.0, 1 / 298.257222101
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    lat0, lon0 = math.radians(39.66825833333333), math.radians(-8.133108333333333)

    def arco(p):
        return a * ((1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * p
                    - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * math.sin(2 * p)
                    + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * math.sin(4 * p)
                    - (35 * e2**3 / 3072) * math.sin(6 * p))
    mu = (arco(lat0) + y) / (a * (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu) + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
          + (151 * e1**3 / 96) * math.sin(6 * mu) + (1097 * e1**4 / 512) * math.sin(8 * mu))
    s, c, t = math.sin(p1), math.cos(p1), math.tan(p1)
    C1, T1 = ep2 * c * c, t * t
    N1 = a / math.sqrt(1 - e2 * s * s)
    R1 = a * (1 - e2) / (1 - e2 * s * s) ** 1.5
    D = x / N1
    lat = p1 - (N1 * t / R1) * (D**2 / 2 - (5 + 3 * T1 + 10 * C1 - 4 * C1**2 - 9 * ep2) * D**4 / 24
                                + (61 + 90 * T1 + 298 * C1 + 45 * T1**2 - 252 * ep2 - 3 * C1**2) * D**6 / 720)
    lon = lon0 + (D - (1 + 2 * T1 + C1) * D**3 / 6
                  + (5 - 2 * C1 + 28 * T1 - 3 * C1**2 + 8 * ep2 + 24 * T1**2) * D**5 / 120) / c
    return math.degrees(lat), math.degrees(lon)


def centro_gpb(blob):
    """Centro do envelope de uma geometria GeoPackage (polígono), em EPSG:3763."""
    flags = blob[3]
    env = (flags >> 1) & 7
    ordem = "<" if flags & 1 else ">"
    if env:
        minx, maxx, miny, maxy = struct.unpack(ordem + "4d", blob[8:40])
        return (minx + maxx) / 2, (miny + maxy) / 2
    # sem envelope: ler os vértices do WKB
    xs, ys = [], []

    def le(o):
        e = "<" if blob[o] == 1 else ">"
        tipo = struct.unpack(e + "I", blob[o + 1:o + 5])[0]
        dim = 3 if tipo // 1000 in (1, 2) else 4 if tipo // 1000 == 3 else 2
        base = tipo % 1000
        o += 5

        def pontos(o, n):
            for k in range(n):
                x, y = struct.unpack(e + "2d", blob[o + 8 * dim * k:o + 8 * dim * k + 16])
                xs.append(x)
                ys.append(y)
            return o + 8 * dim * n
        if base == 1:
            return pontos(o, 1)
        n = struct.unpack(e + "I", blob[o:o + 4])[0]
        o += 4
        for _ in range(n):
            if base == 2:
                raise ValueError("linha")
            if base == 3:
                m = struct.unpack(e + "I", blob[o:o + 4])[0]
                o = pontos(o + 4, m)
            else:
                o = le(o)
        return o
    le(8)
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def porto_patrimonio():
    f = os.path.join(CACHE, "po_cpi.gpkg")
    if not os.path.exists(f):
        os.makedirs(CACHE, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(GPKG, headers=UA), timeout=600) as r, open(f, "wb") as fh:
            fh.write(r.read())
    c = sqlite3.connect(f)
    c.row_factory = sqlite3.Row
    out = []

    def junta(tabela, linha, partes, nome, classif, religioso):
        texto = " ".join(limpa(str(x)) for x in partes if x and len(str(x)) > 30)
        nome = limpa(str(nome or "")).strip()
        geom = linha["geom"] if "geom" in linha.keys() else linha["Shape"]
        if len(texto) < 200 or not nome or not geom:
            return
        x, y = centro_gpb(geom)
        lat, lon = tm06_para_wgs84(x, y)
        if not (41.1 < lat < 41.2 and -8.72 < lon < -8.54):
            raise SystemExit("coordenada fora do Porto: %s %s %s" % (nome, lat, lon))
        out.append({"ref": "porto-pdm:%s:%s" % (tabela, linha["OBJECTID"]), "nome": nome, "p": [lat, lon],
                    "texto": texto, "classificado": bool(classif), "religioso": religioso})
    for r in c.execute("select * from PO_CIVPATRIMONIAL_PL order by OBJECTID"):
        nome = r["designacao"]
        if re.match(r"(?i)^(edif[íi]cio|habita|casa$|moradia|conjunto|pr[ée]dio|im[óo]ve)", str(nome or "").strip()):
            onde = morada(r["toponimo"], r["numero_de_edificio"])
            if onde and norm(onde.split(",")[0]) not in norm(nome):
                nome = "%s, %s" % (nome.strip().rstrip("."), onde)
        junta("civ", r, [r["descricao_vp%d" % i] for i in range(1, 7)], nome,
              r["tipo_de_classificacao"], r["funcao_original"] == "Culto")
    for tabela, curto in (("PO_NLUGARES_PL", "lugares"), ("PO_AIUARQUITETONICO_PL", "areas")):
        for r in c.execute("select * from %s order by OBJECTID" % tabela):
            junta(curto, r, [r["caracterizacao"]], r["designacao"], True, False)
    # conjuntos: vários edifícios com o mesmo texto contam uma vez
    por_texto = {}
    for x in out:
        por_texto.setdefault(norm(x["texto"])[:400], []).append(x)
    unicos = []
    for grupo in por_texto.values():
        x = grupo[len(grupo) // 2]
        x["classificado"] = any(g["classificado"] for g in grupo)
        unicos.append(x)
    return sorted(unicos, key=lambda x: x["ref"])


# ---------- fusão ----------
def tipo_de(nome, tipos):
    s = norm(nome + " " + " ".join(tipos))
    for chave, tipo in (("museu", "museu"), ("igreja|capela|catedral| se |convento|mosteiro|santuario", "culto"),
                        ("ponte", "ponte"), ("jardim|parque|quinta", "jardim"), ("teatro|cinema", "cultura")):
        if re.search(chave, " " + s + " "):
            return tipo
    return "monumento"


def cidade(slug):
    c = CONF[slug]
    raiz = os.path.join(CIDADES, slug, "base")
    for d in ("bruto", "factos", os.path.join("c2", "lotes"), os.path.join("c2", "saida")):
        os.makedirs(os.path.join(raiz, d), exist_ok=True)
    qid = concelho_qid(c["nome"])
    wd = sitios_wikidata(qid)
    textos, ents, fora_tipo = [], [], []

    def regista(fonte, ref, titulo, url, licenca, confianca, texto):
        textos.append({"fonte": fonte, "ref": ref, "titulo": titulo, "url": url, "licenca": licenca,
                       "confianca": confianca, "recolhido": HOJE, "texto": texto})
        return {"fonte": fonte, "ref": ref}

    aneis = contorno(c["rel"])
    geo = sitios_geo(aneis, {x["titulo"] for x in wd.values()})
    n_wd = len(wd)
    for q, x in geo.items():
        wd.setdefault(q, x)
    for x in sorted(wd.values(), key=lambda x: x["wd"]):
        if not dentro(x["p"], aneis):
            fora_tipo.append(x["nome"] + " [fora do contorno]")
            continue
        if any(FORA_TIPO.search(t.lower()) for t in x["tipos"]) or x["nome"] == c["nome"]:
            fora_tipo.append(x["nome"] + " [" + ",".join(x["tipos"]) + "]")
            continue
        a = artigo(x["titulo"])
        if not a or len(a["texto"]) < 200:
            continue
        t = regista("wikipedia", x["wd"], a["titulo"], a["url"], "CC-BY-SA-4.0", "B", a["texto"])
        ents.append({"id": "wd:" + x["wd"], "wd": x["wd"], "nome": x["nome"], "p": x["p"], "textos": [t],
                     "tipo": tipo_de(x["nome"], x["tipos"]),
                     "prio": 2 * x["classificado"] + 2 + (len(a["texto"]) >= 1500)})

    conflitos = []
    if slug == "porto":
        for x in porto_patrimonio():
            alvo = None
            for e in ents:
                d = dist_m(e["p"], x["p"])
                if d > 150:
                    continue
                r = SequenceMatcher(None, norm(e["nome"]), norm(x["nome"])).ratio()
                if (norm(e["nome"]) == norm(x["nome"]) and d <= 150) or (r >= 0.9 and d <= 100):
                    alvo = e
                    break
                if r >= 0.75:
                    conflitos.append({"a": e["nome"], "b": x["nome"], "m": round(d)})
            ref = x["ref"]
            t = regista("porto-pdm", ref, "Câmara Municipal do Porto, Carta de Património (PDM 2021): " + x["nome"],
                        PAGINA, "CC0", "A", x["texto"])
            if alvo:
                alvo["textos"].insert(0, t)
                alvo["prio"] += 3
            else:
                ents.append({"id": ref, "wd": None, "nome": x["nome"], "p": x["p"], "textos": [t],
                             "tipo": tipo_de(x["nome"], ["igreja"] if x["religioso"] else []),
                             "prio": 3 + 2 * x["classificado"] + x["religioso"] + (len(x["texto"]) >= 1500)})

    ents.sort(key=lambda e: (-e["prio"], e["id"]))
    ficam, resto = ents[:c["tecto"]], ents[c["tecto"]:]
    usados = {(t["fonte"], t["ref"]) for e in ficam for t in e["textos"]}
    textos = [t for t in textos if (t["fonte"], t["ref"]) in usados]
    por_ref = {(t["fonte"], t["ref"]): t["texto"] for t in textos}

    entidades, entradas = [], []
    for e in sorted(ficam, key=lambda e: e["id"]):
        fontes = []
        for t in e["textos"][:2]:
            frases = corta_frases(limpa(por_ref[(t["fonte"], t["ref"])]))[:MAX_FRASES]
            if frases:
                fontes.append({"fid": "S%d" % (len(fontes) + 1), "fonte": t["fonte"], "ref": t["ref"],
                               "frases": {str(i + 1): f for i, f in enumerate(frases)}})
        entidades.append({"esquema": 2, "id": e["id"], "nome": e["nome"], "tipo": e["tipo"], "wd": e["wd"],
                          "geo": {"p": [round(v, 6) for v in e["p"]]}, "freguesia": c["nome"], "concelho": c["nome"],
                          "textos": e["textos"], "outros": [], "pessoa_viva_possivel": False, "prio": e["prio"]})
        if fontes:
            entradas.append({"entidade": e["id"], "nome": e["nome"], "tipo": e["tipo"], "legenda": None,
                             "fontes": fontes})

    lotes = parte(entradas)
    titulo, url, secs = seccoes_concelho(c["nome"])
    fontes = []
    for chave, texto in sorted(secs.items(), key=lambda x: x[0], reverse=True):
        ref = "concelho-" + chave
        textos.append({"fonte": "wikipedia", "ref": ref, "titulo": "Wikipédia: " + titulo, "url": url,
                       "licenca": "CC-BY-SA-4.0", "confianca": "B", "recolhido": HOJE, "texto": texto})
        frases = corta_frases(limpa(texto))[:120 if chave == "historia" else 60]
        fontes.append({"fid": "S%d" % (len(fontes) + 1), "fonte": "wikipedia", "ref": ref,
                       "frases": {str(i + 1): f for i, f in enumerate(frases)}})
    if fontes:
        eid = "concelho:" + slug
        lotes.append([{"entidade": eid, "nome": c["nome"], "tipo": "concelho", "legenda": None, "fontes": fontes}])
        lat = sum(p[0] for p in aneis[0]) / len(aneis[0])
        lon = sum(p[1] for p in aneis[0]) / len(aneis[0])
        entidades.append({"esquema": 2, "id": eid, "nome": c["nome"], "tipo": "concelho", "wd": qid,
                          "geo": {"p": [round(lat, 6), round(lon, 6)]}, "freguesia": c["nome"], "concelho": c["nome"],
                          "textos": [{"fonte": f["fonte"], "ref": f["ref"]} for f in fontes], "outros": [],
                          "pessoa_viva_possivel": False})
    pl = os.path.join(raiz, "c2", "lotes")
    for f in os.listdir(pl):
        os.remove(os.path.join(pl, f))
    for n, lote in enumerate(lotes, 1):
        escreve(os.path.join(pl, "lote-%03d.json" % n),
                json.dumps(lote, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
    with gzip.GzipFile(os.path.join(raiz, "bruto", "textos.jsonl.gz"), "wb", mtime=0) as g:
        g.write("".join(json.dumps(t, ensure_ascii=False, sort_keys=True) + "\n" for t in textos).encode())
    escreve(os.path.join(raiz, "factos", "entidades.jsonl"),
            "".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in entidades))
    rel = {"concelho": c["nome"], "qid": qid, "recolhido": HOJE, "wikidata_com_artigo": n_wd, "so_por_coordenadas": len(wd) - n_wd, "contorno": "OSM/Nominatim",
           "fora_por_tipo": fora_tipo, "entidades": len(entidades), "ficaram_de_fora_pelo_tecto": len(resto),
           "lotes": len(lotes), "conflitos_nome": conflitos,
           "por_fonte": {f: sum(t["fonte"] == f for t in textos) for f in {t["fonte"] for t in textos}}}
    escreve(os.path.join(raiz, "factos", "c1_relatorio.json"),
            json.dumps(rel, ensure_ascii=False, indent=1) + "\n")
    print(slug, qid, "geo_extra=%d fora_tipo=%d entidades=%d resto=%d lotes=%d" % (
        len(wd) - n_wd, len(fora_tipo), len(entidades), len(resto), len(lotes)), rel["por_fonte"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cidade", choices=list(CONF), action="append")
    for s in ap.parse_args().cidade or CONF:
        cidade(s)
