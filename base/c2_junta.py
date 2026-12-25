"""C2 · T7 — Junção: saídas do editor -> base/factos (tudo em quarentena).

Uso:  python -X utf8 base/c2_junta.py [--raiz PASTA] [--refazer]

Lê base/c2/lotes/lote-NNN.json (entidades e fontes), base/c2/saida/lote-NNN.json (factos do editor),
base/c2/metodo.json (opcional, lote -> método) e os brutos base/bruto/{cml,wikipedia-pt-*}.
Escreve base/factos/{factos,rejeitados,avisos}.jsonl e c2_relatorio.json.

Código de saída: 0 ok; 2 se base/factos/factos.jsonl já tiver factos 'publicada' e não houver --refazer
(nesse caso não escreve nada). --refazer repõe tudo em quarentena: a amostra e a auditoria têm de ser refeitas.
"""
import argparse
import glob
import gzip
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter
from difflib import SequenceMatcher
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c2_checks import verifica, avisos, limpa, corta_frases, n as sem_acentos  # noqa: E402

# textos que começam a meio de uma ideia: ouvidos sozinhos não se percebem ou enganam
SEM_CONTEXTO = re.compile(r"^(Mais tarde|Também|Mas|Até se|Dirigiu também|No entanto|Contudo|Porém|Assim|"
                          r"Por sua vez|Paralelamente|Nesse|Nessa|Ainda)\b")


# só nas cidades (fontes do registo): tempo que envelhece e ortografia do Brasil
ENVELHECE = re.compile(r"\b(actualmente|atualmente|hoje|recentemente|em breve|está previsto|neste momento)\b", re.I)
BRASIL = re.compile(r"\b(trem|ônibus|gênero|arquitetônic\w*|econômic\w*|fato|prêmio|patrimônio|século XX1|"
                    r"convênio|acadêmic\w*|gótico\u0302)\b", re.I)


def gancho_de(texto):
    """Gancho determinista: a 1.ª frase do texto (auditoria de 23/12: o gancho do modelo distorcia)."""
    g = (corta_frases(texto) or [""])[0]
    return g if len(g) <= 140 else g[:139].rsplit(" ", 1)[0].rstrip(",;:") + "…"

RAIZ_PADRAO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
METODO_PADRAO = "llm:haiku-5.5"
# fonte -> (licença, confiança)
LICENCAS = {"cml-top": ("CC0", "A"), "cml-pat": ("CC0", "A"), "wikipedia": ("CC-BY-SA-4.0", "B")}
LIMITE_LOTE = 0.20


def ler_json(caminho):
    with open(caminho, encoding="utf-8") as fh:
        return json.load(fh)


def ler_jsonl(caminho):
    with open(caminho, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def ler_gz(caminho):
    with gzip.open(caminho, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def escreve(caminho, texto):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    for tentativa in range(5):  # OneDrive pode bloquear o ficheiro por instantes
        try:
            with open(caminho, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(texto)
            return
        except OSError:
            if tentativa == 4:
                raise
            time.sleep(0.5)


def dump_jsonl(linhas):
    return "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in linhas)


def dump_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def colapsa(t):
    return " ".join(t.split())


def contem_literal(texto_bruto_limpo, frase):
    """A frase existe no bruto depois de limpa, sem acentos nem maiúsculas."""
    return colapsa(sem_acentos(frase)) in colapsa(sem_acentos(texto_bruto_limpo))


def ultimo(padrao):
    ficheiros = sorted(glob.glob(padrao))
    if not ficheiros:
        raise FileNotFoundError(padrao)
    return ficheiros[-1]


class Bruto:
    """Textos e URLs de origem, lidos dos brutos da raiz indicada."""

    def __init__(self, raiz):
        # raízes das cidades: um só registo de textos, com título, URL e licença próprios
        self.registo = None
        reg = os.path.join(raiz, "base", "bruto", "textos.jsonl.gz")
        if os.path.exists(reg):
            with gzip.open(reg, "rt", encoding="utf-8") as fh:
                self.registo = {(r["fonte"], r["ref"]): r for r in map(json.loads, fh)}
            return
        cml = os.path.join(raiz, "base", "bruto", "cml")
        self.top = {}
        for lugar in ("toponimia-lumiar", "toponimia-benfica"):
            d = ler_gz(ultimo(os.path.join(cml, lugar + "-*.json.gz")))
            for f in d["features"]:
                a = f["attributes"]
                tid = a.get("TOP_ID")
                if tid is not None and str(int(tid)) not in self.top:
                    self.top[str(int(tid))] = {"texto": a.get("HISTORIAL") or "", "fonte": d["fonte"],
                                               "recolhido": d["recolhido"]}
        self.pat = {}
        for camada in ("11", "12"):
            d = ler_gz(ultimo(os.path.join(cml, "patrimonio" + camada + "-*.json.gz")))
            for f in d["features"]:
                a = f["attributes"]
                if a.get("OBJECTID") is not None:
                    self.pat[(camada, str(int(a["OBJECTID"])))] = {
                        "texto": a.get("INF_DESCRICAO") or "", "fonte": d["fonte"], "recolhido": d["recolhido"]}
        w = ler_gz(ultimo(os.path.join(raiz, "base", "bruto", "wikipedia-pt-*.json.gz")))
        self.wiki = {t: {"texto": x, "recolhido": w["recolhido"]} for t, x in w["extractos"].items()}


def resolve_fonte(bruto, tipo, ref, nome):
    """Devolve (dict com texto limpo, url, titulo, recolhido) ou (None, motivo)."""
    ref = str(ref)
    if bruto.registo is not None:
        r = bruto.registo.get((tipo, ref))
        if r is None:
            return None, "fonte_bruto_inexistente"
        return dict(r, texto=limpa(r["texto"])), None
    if tipo == "cml-top":
        m = re.search(r"\d+", ref)
        if not m:
            return None, "ref_invalida"
        chave = str(int(m.group(0)))
        r = bruto.top.get(chave)
        if r is None:
            return None, "fonte_bruto_inexistente"
        url = r["fonte"] + "?where=TOP_ID%3D" + chave + "&outFields=*&f=json"
        titulo = "Toponímia de Lisboa (CML): " + nome
    elif tipo == "cml-pat":
        m = re.search(r"(11|12)\D+(\d+)\s*$", ref)
        if m:
            camada, oid = m.group(1), str(int(m.group(2)))
        else:
            m2 = re.search(r"(\d+)\s*$", ref)
            if not m2:
                return None, "ref_invalida"
            oid = str(int(m2.group(1)))
            achados = [c for c in ("11", "12") if (c, oid) in bruto.pat]
            if len(achados) != 1:
                return None, "fonte_bruto_inexistente" if not achados else "ref_ambigua"
            camada = achados[0]
        r = bruto.pat.get((camada, oid))
        if r is None:
            return None, "fonte_bruto_inexistente"
        url = r["fonte"] + "/query?where=OBJECTID%3D" + oid + "&outFields=*&f=json"
        titulo = "Património (CML): " + nome
    elif tipo == "wikipedia":
        r = bruto.wiki.get(ref)
        if r is None:
            return None, "fonte_bruto_inexistente"
        url = "https://pt.wikipedia.org/wiki/" + quote(ref.replace(" ", "_"), safe="_(),.-'!*~:")
        titulo = "Wikipédia: " + ref
    else:
        return None, "fonte_tipo_invalido"
    return {"texto": limpa(r["texto"]), "url": url, "titulo": titulo, "recolhido": r["recolhido"]}, None


CHAVES_FACTO = ("entidade", "fonte", "faceta", "gancho", "texto", "ancoras")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raiz", default=RAIZ_PADRAO)
    ap.add_argument("--refazer", action="store_true")
    args = ap.parse_args()
    raiz = os.path.abspath(args.raiz)
    c2 = os.path.join(raiz, "base", "c2")
    f_factos = os.path.join(raiz, "base", "factos", "factos.jsonl")

    # 0. Protecção: nunca reescrever factos já publicados sem --refazer.
    if os.path.exists(f_factos):
        publicados = sum(1 for x in ler_jsonl(f_factos) if x.get("estado") == "publicada")
        if publicados and not args.refazer:
            print("ABORTADO: %s tem %d factos 'publicada'. Nada foi escrito. "
                  "Só com --refazer e ordem do João (obriga a nova amostra e auditoria)." % (f_factos, publicados))
            return 2

    bruto = Bruto(raiz)

    # Lotes (entidades e fontes) e método por lote.
    lotes = {}
    for p in sorted(glob.glob(os.path.join(c2, "lotes", "lote-*.json"))):
        lote = os.path.splitext(os.path.basename(p))[0]
        lotes[lote] = {e["entidade"]: e for e in ler_json(p)}
    metodo = ler_json(os.path.join(c2, "metodo.json")) if os.path.exists(os.path.join(c2, "metodo.json")) else {}

    aceites, rejeitados, avisos_out = [], [], []
    aceites_por_ent = {}
    ids_vistos = set()
    entrada_por_lote, dup_por_lote, rej_por_lote = Counter(), Counter(), Counter()
    saida_invalida, lotes_sem_lote = [], []
    motivos_cont = Counter()

    def rejeita(lote, idx, motivos, item=None, fid_id=None):
        registo = {"id": fid_id, "lote": lote, "indice": idx, "motivos": motivos}
        if isinstance(item, dict):
            registo.update({"entidade": item.get("entidade"), "fonte": item.get("fonte"),
                            "faceta": item.get("faceta"), "gancho": item.get("gancho"),
                            "texto": item.get("texto")})
        rejeitados.append(registo)
        for mot in motivos:
            motivos_cont[mot.split(":")[0]] += 1
        if all(m.startswith("duplicado_de") for m in motivos):
            dup_por_lote[lote] += 1
        else:
            rej_por_lote[lote] += 1

    saidas = sorted(glob.glob(os.path.join(c2, "saida", "lote-*.json")))
    lotes_com_saida = set()
    for p in saidas:
        lote = os.path.splitext(os.path.basename(p))[0]
        lotes_com_saida.add(lote)
        try:
            itens = ler_json(p)
            if not isinstance(itens, list):
                raise ValueError("não é lista")
        except (ValueError, OSError):
            saida_invalida.append(lote)
            continue
        ents = lotes.get(lote)
        if ents is None:
            lotes_sem_lote.append(lote)
        for idx, it in enumerate(itens):
            entrada_por_lote[lote] += 1
            if not isinstance(it, dict) or any(k not in it for k in CHAVES_FACTO):
                rejeita(lote, idx, ["formato"], it if isinstance(it, dict) else None)
                continue
            if ents is None:
                rejeita(lote, idx, ["lote_inexistente"], it)
                continue
            ent = ents.get(it["entidade"])
            if ent is None:
                rejeita(lote, idx, ["entidade_inexistente"], it)
                continue
            fontes = {str(f["fid"]): f for f in ent.get("fontes", [])}
            fl = fontes.get(str(it["fonte"]))
            if fl is None:
                rejeita(lote, idx, ["fonte_inexistente"], it)
                continue
            if not isinstance(it["ancoras"], list):
                rejeita(lote, idx, ["formato"], it)
                continue
            frases = {str(k): v for k, v in (fl.get("frases") or {}).items()}
            fonte_v = {"legenda": ent.get("legenda") or "", "nome": ent.get("nome") or "", "frases": frases}
            it = dict(it, faceta=sem_acentos(str(it["faceta"])))   # «história» → «historia» (só o nome da categoria)
            it = dict(it, gancho=gancho_de(str(it["texto"])))
            if SEM_CONTEXTO.match(str(it["texto"])):
                rejeita(lote, idx, ["comeca_sem_contexto"], it)
                continue
            facto_v = {"faceta": it["faceta"], "gancho": it["gancho"], "texto": it["texto"], "ancoras": it["ancoras"]}
            motivos = verifica(facto_v, fonte_v)
            if bruto.registo is not None:
                if ENVELHECE.search(str(it["texto"])):
                    motivos.append("envelhece")
                if it["faceta"] == "economia" and re.search(r"\d", str(it["texto"])) \
                        and not re.search(r"\b(1[5-9]|20)\d\d\b|século", str(it["texto"])):
                    motivos.append("numero_sem_ano")
                if BRASIL.search(str(it["texto"])):
                    motivos.append("ortografia_br")

            r, erro = resolve_fonte(bruto, fl.get("fonte"), fl.get("ref"), ent.get("nome") or "")
            if erro:
                motivos.append(erro)
            else:
                for a in it["ancoras"]:
                    frase = frases.get(str(a))
                    if frase is not None and not contem_literal(r["texto"], frase):
                        motivos.append("ancora_nao_literal:%s" % a)
            if motivos:
                rejeita(lote, idx, motivos, it)
                continue

            # Facto construído (§4 do plano).
            literais = [frases[str(a)] for a in it["ancoras"]]
            url = r["url"]
            base_id = "%s|%s|%s|%s" % (ent["entidade"], it["faceta"], url, "|".join(literais))
            fid_id = "f:" + hashlib.sha1(base_id.encode("utf-8")).hexdigest()[:12]
            if fid_id in ids_vistos:
                rejeita(lote, idx, ["id_repetido"], it, fid_id)
                continue
            dup = None
            for outro in aceites_por_ent.get(ent["entidade"], []):
                if SequenceMatcher(None, it["texto"], outro["texto"]).ratio() > 0.8:
                    dup = outro["id"]
                    break
            if dup:
                rejeita(lote, idx, ["duplicado_de:" + dup], it, fid_id)
                continue

            licenca, confianca = (r["licenca"], r["confianca"]) if "licenca" in r else LICENCAS[fl["fonte"]]
            facto = {
                "id": fid_id, "entidade": ent["entidade"], "faceta": it["faceta"], "gancho": it["gancho"],
                "texto": it["texto"],
                "fonte": {"url": url, "titulo": r["titulo"], "recolhido": r["recolhido"], "ancoras": literais},
                "licenca": licenca, "confianca": confianca, "metodo": metodo.get(lote, METODO_PADRAO),
                "lote": lote, "chave_dito": "base:" + fid_id, "estado": "quarentena",
                "verif": {"auto": "ok", "auditado": None, "veredicto": None}, "esquema": 2,
                "_fonte_tipo": fl["fonte"], "_entidade_nome": ent.get("nome") or "",
            }
            if ent.get("tipo") == "concelho":   # a ficha lê-se por ordem da fonte
                facto["ordem"] = min(int(x) for x in it["ancoras"])
            ids_vistos.add(fid_id)
            aceites.append(facto)
            aceites_por_ent.setdefault(ent["entidade"], []).append(facto)
            av = avisos(facto_v, fonte_v)
            if av:
                avisos_out.append({"id": fid_id, "avisos": av})

    # Lotes sem saída: as entidades ficam sem factos.
    todos_lotes = set(lotes)
    entidades_todas = {e for ents in lotes.values() for e in ents}
    com_facto = {f["entidade"] for f in aceites}

    # Limpeza dos campos internos antes de gravar.
    tipo_por_id = {f["id"]: f["_fonte_tipo"] for f in aceites}
    for f in aceites:
        del f["_fonte_tipo"]
        del f["_entidade_nome"]

    aceites.sort(key=lambda f: f["id"])
    rejeitados.sort(key=lambda r: (r["id"] or "", r["lote"], r["indice"]))
    avisos_out.sort(key=lambda x: x["id"])

    taxa = {}
    for lote in sorted(lotes_com_saida):
        base = entrada_por_lote[lote] - dup_por_lote[lote]
        taxa[lote] = round(rej_por_lote[lote] / base, 4) if base > 0 else 0.0

    relatorio = {
        "factos_entrada": sum(entrada_por_lote.values()),
        "factos_ok": len(aceites),
        "rejeitados_por_motivo": dict(sorted(motivos_cont.items())),
        "por_faceta": dict(sorted(Counter(f["faceta"] for f in aceites).items())),
        "por_fonte": dict(sorted(Counter(tipo_por_id[f["id"]] for f in aceites).items())),
        "por_metodo": dict(sorted(Counter(f["metodo"] for f in aceites).items())),
        "taxa_por_lote": taxa,
        "lotes_acima_20pc": sorted(l for l, t in taxa.items() if t > LIMITE_LOTE),
        "entidades_com_factos": len(com_facto),
        "entidades_sem_factos": sorted(entidades_todas - com_facto),
        "avisos_total": sum(len(x["avisos"]) for x in avisos_out),
        "lotes_sem_saida": sorted(todos_lotes - lotes_com_saida),
        "saida_invalida": sorted(saida_invalida),
        "lotes_sem_lote": sorted(lotes_sem_lote),
    }

    pasta = os.path.join(raiz, "base", "factos")
    escreve(os.path.join(pasta, "factos.jsonl"), dump_jsonl(aceites))
    escreve(os.path.join(pasta, "rejeitados.jsonl"), dump_jsonl(rejeitados))
    escreve(os.path.join(pasta, "avisos.jsonl"), dump_jsonl(avisos_out))
    escreve(os.path.join(pasta, "c2_relatorio.json"), dump_json(relatorio))

    print("factos_entrada:", relatorio["factos_entrada"])
    print("factos_ok:", relatorio["factos_ok"], "| rejeitados:", len(rejeitados), "| avisos:", len(avisos_out))
    print("rejeitados_por_motivo:", relatorio["rejeitados_por_motivo"])
    print("lotes_acima_20pc:", relatorio["lotes_acima_20pc"])
    print("entidades_com_factos:", relatorio["entidades_com_factos"],
          "| sem factos:", len(relatorio["entidades_sem_factos"]))
    print("lotes_sem_saida:", relatorio["lotes_sem_saida"], "| saida_invalida:", relatorio["saida_invalida"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
