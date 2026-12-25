#!/usr/bin/env python3
"""Guarda o texto de uma página pública (só para conferir factos; a cache não vai para o git).
Uso: python -X utf8 base/pesquisa_pagina.py URL [URL...]   -> imprime texto e ligações do mesmo sítio.
Uma recusa (403/CAPTCHA) não se contorna: a fonte fica de fora."""
import hashlib, html, os, re, sys, time, urllib.parse, urllib.request

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cidades", "fontes-cache")


def caminho(url):
    return os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest()[:20] + ".html")


def texto(bruto):
    t = re.sub(r"<(script|style|nav|header|footer).*?</\1>|<!--.*?-->", " ", bruto, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", t)).split())


def le(url):
    f = caminho(url)
    if not os.path.exists(f):
        os.makedirs(CACHE, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "companheiro-viagem/1.0 (base geo)"})
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read()
        with open(f, "wb") as fh:
            fh.write(b)
        time.sleep(1.5)
    with open(f, "rb") as fh:
        if fh.read(5) == b"%PDF-":          # precisa de pypdf; só para conferir, nunca em runtime
            sys.modules.setdefault("fontTools", None)   # o Windows bloqueia um módulo compilado; não o carregar
            import pypdf
            return " ".join((pg.extract_text() or "") for pg in pypdf.PdfReader(f).pages)
        fh.seek(0)
        return fh.read().decode("utf-8", "replace")


if __name__ == "__main__":
    for u in sys.argv[1:]:
        try:
            b = le(u)
        except Exception as e:  # noqa: BLE001
            print("==", u, "RECUSADA/ERRO:", str(e)[:80])
            continue
        print("==", u)
        print(texto(b)[:9000])
        host = urllib.parse.urlsplit(u).netloc
        ligs = sorted({urllib.parse.urljoin(u, h) for h in re.findall(r'href="([^"#?]+)"', b)})
        ligs = [x for x in ligs if urllib.parse.urlsplit(x).netloc == host and
                re.search(r"hist|freguesia|toponim|patrim|museu|monument|ilustres|datas|municipio/|concelho|cidade", x, re.I)]
        print("LIGAÇÕES:", " ".join(ligs[:60]))
