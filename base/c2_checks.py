"""Checks automáticos do C2 (lógica do piloto p4_checks, §5.3), com códigos novos.

Biblioteca: verifica(facto, fonte), avisos(facto, fonte), limpa(t), corta_frases(t).
fonte = {"legenda": str, "nome": str, "frases": {"1": str, ...}}  (frases de TODA a fonte)
Sem efeitos ao importar. `--piloto` corre o critério T2 sobre base/piloto.
"""
import html
import json
import os
import re
import sys
import unicodedata
from collections import Counter

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FACETAS = {"nome", "historia", "gente", "arquitectura", "economia", "curiosidade", "literatura", "antes"}

RESSALVAS = ["terá", "teriam", "pode ser", "poderá", "provavelmente", "possivelmente", "talvez",
             "julga-se", "supõe-se", "crê-se", "cerca de", "segundo", "alegadamente", "atribuíd",
             "considerad", "baseado", "adaptad"]

ABREV = {"séc", "sec", "n", "nº", "n.º", "art", "s", "sto", "sta", "dr", "dra", "prof", "profª", "profa",
           "sr", "sra", "ex", "av", "r", "etc", "d", "pe", "gen", "eng", "arq", "cap", "ten", "cor", "maj",
           "vol", "pág", "pag", "cf", "p.ex"}


def n(s):
    return unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode()


def tokens(s):
    nums = re.findall(r"\d+", s)
    props = [w for m in re.finditer(r"(?<![.!?]\s)(?<!^)\b([A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]{2,})", s) for w in [m.group(1)]]
    return nums, props


def limpa(t):
    t = html.unescape(html.unescape(t))
    t = re.sub(r"</?[A-Za-z][^>]*>", "", t)
    t = re.sub(r"\s*[\[(][A-ZÀ-Ú]{1,4}[\])]\s*$", "", t)
    t = t.replace("(texto da proposta a Sessão de Câmara)", "")
    return re.sub(r"\s+", " ", t).strip()


def _acaba_em_abreviatura(c):
    m = re.search(r"([^\s(«\"]+)\.$", c)
    if m and m.group(1).lower() in ABREV:
        return True
    return bool(re.search(r"(?:^|\s)[A-ZÀ-Þ]\.$", c))


def corta_frases(t):
    partes = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Þ0-9«\"(])", t.strip())
    out = []
    for p in partes:
        if out and _acaba_em_abreviatura(out[-1]):
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    return [x for x in out if x]


def _citadas(facto, fonte):
    frases = fonte.get("frases", {})
    return [frases.get(str(a), "") for a in facto.get("ancoras", [])]


def verifica(facto, fonte):
    frases_cit = _citadas(facto, fonte)
    base = " ".join([fonte.get("legenda", ""), fonte.get("nome", "")] + frases_cit)
    nb = n(base)
    falhas = []
    texto = facto.get("texto", "")
    gancho = facto.get("gancho", "")
    if not facto.get("ancoras"):
        falhas.append("sem_ancora")
    for a in facto.get("ancoras", []):
        if str(a) not in fonte.get("frases", {}):
            falhas.append("ancora_inexistente:%s" % a)
    nums, props = tokens(texto + " " + gancho)
    for t in nums:
        if t not in base:
            falhas.append("num:" + t)
    for t in props:
        if n(t) not in nb:
            falhas.append("nome:" + t)
    if facto.get("faceta") not in FACETAS:
        falhas.append("faceta_invalida")
    if len(gancho) > 140:
        falhas.append("gancho_longo")
    k = len(corta_frases(texto))
    if not 1 <= k <= 4:
        falhas.append("texto_frases:%d" % k)
    for a in re.findall(r"\b(\d{4})\b", texto + " " + gancho):
        if int(a) > 2026:
            falhas.append("ano_futuro:" + a)
    if "&#" in texto or "&amp;" in texto or "<" in texto:
        falhas.append("html")
    return falhas


def avisos(facto, fonte):
    nc = n(" ".join(_citadas(facto, fonte)))
    nt = n(facto.get("texto", ""))
    return ["ressalva:" + r for r in RESSALVAS if n(r) in nc and n(r) not in nt]


def _piloto():
    base = os.path.join(RAIZ, "base", "piloto")
    with open(os.path.join(base, "fonte_editor.json"), encoding="utf-8") as fh:
        fontes = {o["top_id"]: {"legenda": o["legenda"], "nome": o["rua"], "frases": o["frases"]}
                  for o in json.load(fh)}
    with open(os.path.join(base, "respostas", "editor_haiku.json"), encoding="utf-8") as fh:
        facts = json.load(fh)
    reprov = []
    novos = Counter()
    for f in facts:
        fo = fontes[f["top_id"]]
        cods = verifica(f, fo)
        criterio = [c for c in cods if c.split(":")[0] in ("sem_ancora", "num", "nome")]
        for c in cods:
            if c not in criterio:
                novos[c.split(":")[0]] += 1
        for c in avisos(f, fo):
            novos["aviso:" + c.split(":")[0]] += 1
        if criterio:
            reprov.append((f["top_id"], criterio))
    print("factos:", len(facts))
    print("reprovados (sem_ancora/num/nome):", len(reprov))
    for tid, cs in reprov:
        print("  top_id", tid, cs)
    print("códigos novos (à parte, não rejeitam):", dict(novos))
    exemplo = ("Foi pelo Edital de 11/11/1983 que a Rua 1 de ligação à Rua Prof. José Sebastião e Silva mudou. "
               "O templo do séc. XVI tem azulejos de Sto. António. Fim.")
    partes = corta_frases(exemplo)
    print("corta_frases exemplo:", len(partes), "frases")
    for p in partes:
        print("  -", p)


if __name__ == "__main__":
    if "--piloto" in sys.argv[1:]:
        _piloto()
    else:
        print("uso: python -X utf8 base/c2_checks.py --piloto")
        sys.exit(2)
