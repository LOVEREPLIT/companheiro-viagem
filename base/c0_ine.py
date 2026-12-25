"""C0: indicadores do INE por concelho (CC BY), com ano. Sem LLM.
Uso: python -X utf8 base/c0_ine.py  ->  base/cidades/<slug>/base/bruto/ine.json
"""
import datetime, json, os, re, time, urllib.error, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
NOMES = {"porto": "Porto", "gaia": "Vila Nova de Gaia", "aveiro": "Aveiro", "coimbra": "Coimbra", "leiria": "Leiria"}
# os mesmos códigos que a app já usa (INE_INDICADORES em docs/index.html)
IND = [("populacao", "População residente", "0008273", "&Dim3=T&Dim4=T"),
       ("envelhecimento", "Índice de envelhecimento", "0008258", ""),
       ("poder_compra", "Poder de compra per capita", "0008614", ""),
       ("ganho_medio", "Ganho médio mensal", "0012653", "&Dim3=T")]


def pede(u):
    for t in range(6):
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "companheiro-viagem/1.0"}),
                                       timeout=90)
            d = json.loads(r.read().decode("utf-8-sig"))[0]
            time.sleep(3)
            return d
        except urllib.error.HTTPError as e:
            if e.code != 429 or t == 5:
                raise
            time.sleep(30 * (t + 1))


def main():
    out = {s: [] for s in NOMES}
    for chave, rotulo, varcd, extra in IND:
        meta = pede("https://www.ine.pt/ine/json_indicador/pindicaMeta.jsp?varcd=%s&lang=PT" % varcd)
        cats = {}
        for bloco in meta["Dimensoes"]["Categoria_Dim"]:
            for chaves in bloco.values():
                for c in chaves:
                    cats.setdefault(str(c["dim_num"]), []).append(c)
        anos = sorted(cats["1"], key=lambda c: c["cat_id"])
        ano = anos[-1]["cat_id"]
        for slug, nome in NOMES.items():
            # concelho = categoria geográfica com o nome exacto e o código mais longo (município)
            ms = [c for c in cats["2"] if c["categ_dsg"] == nome]
            if not ms:
                print("sem concelho", slug, chave)
                continue
            geo = max(ms, key=lambda c: len(c["cat_id"]))["cat_id"]
            url = ("https://www.ine.pt/ine/json_indicador/pindica.jsp?op=2&varcd=%s&Dim1=%s&Dim2=%s%s&lang=PT"
                   % (varcd, ano, geo, extra))
            d = pede(url)
            (periodo, linhas), = d["Dados"].items()
            v = [x for x in linhas if x.get("geocod") == geo and x.get("valor")]
            if len(v) != 1:
                print("sem valor único", slug, chave, len(v), d.get("Sucesso"))
                continue
            out[slug].append({"chave": chave, "rotulo": rotulo, "valor": float(v[0]["valor"]),
                              "unidade": d.get("UnidadeMedida") or meta.get("UnidadeMedida") or "",
                              "ano": int(re.search(r"(19|20)\d\d", periodo).group(0)),
                              "fonte": "INE, Instituto Nacional de Estatística (CC BY)",
                              "url": "https://www.ine.pt/xportal/xmain?xpid=INE&xpgid=ine_indicadores&indOcorrCod=" + varcd})
    for slug, l in out.items():
        p = os.path.join(AQUI, "cidades", slug, "base", "bruto")
        os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, "ine.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"recolhido": datetime.date.today().isoformat(), "indicadores": l}, fh, ensure_ascii=False, indent=1)
        print(slug, [(i["chave"], i["valor"], i["unidade"], i["ano"]) for i in l])


main()
