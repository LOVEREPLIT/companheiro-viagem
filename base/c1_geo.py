# -*- coding: utf-8 -*-
"""Geometria do C1 (Marco 1 geo). Sem efeitos ao importar.

Uso dos testes: python -X utf8 base/c1_geo.py
Coordenadas: (lat, lon) em todas as funções, excepto onde se diz o contrário.
"""
import gzip
import json
import math
import os

R = 6371000.0
BRUTO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bruto")
DATA = "2026-10-24"


def ler_bruto(rel):
    """Lê um ficheiro de base/bruto (gzip, UTF-8) e devolve o JSON."""
    with gzip.open(os.path.join(BRUTO, rel), "rt", encoding="utf-8") as f:
        return json.load(f)


def _chave(p):
    return (round(p[0], 7), round(p[1], 7))


def encadeia(segmentos):
    """Encadeia troços (listas de (lat,lon)) em anéis fechados.

    Inverte um troço quando preciso. Devolve uma lista de anéis (sem repetir o
    primeiro ponto no fim). ValueError se algum anel não fechar.
    """
    livres = list(range(len(segmentos)))
    aneis = []
    while livres:
        i = livres.pop(0)
        cadeia = list(segmentos[i])
        while _chave(cadeia[0]) != _chave(cadeia[-1]):
            fim = _chave(cadeia[-1])
            escolhido = None
            for j in livres:
                seg = segmentos[j]
                if _chave(seg[0]) == fim:
                    escolhido = (j, seg[1:])
                    break
                if _chave(seg[-1]) == fim:
                    escolhido = (j, list(reversed(seg))[1:])
                    break
            if escolhido is None:
                raise ValueError("anel não fecha: sobram troços sem ligação")
            livres.remove(escolhido[0])
            cadeia.extend(escolhido[1])
        aneis.append(cadeia[:-1])
    return aneis


def poligono(slug):
    """Anéis (lat,lon) do contorno da freguesia, a partir do OSM (relação, membros way/outer)."""
    d = ler_bruto(os.path.join("osm", "%s-%s.json.gz" % (slug, DATA)))
    rel = d["poligono"]["elements"][0]
    segs = []
    for m in rel["members"]:
        if m.get("type") == "way" and m.get("role") == "outer":
            pts = [(g["lat"], g["lon"]) for g in m.get("geometry", [])]
            if pts:
                segs.append(pts)
    return encadeia(segs)


def dentro(lat, lon, aneis):
    """Ponto dentro dos anéis (regra par/ímpar sobre todas as arestas)."""
    dentro_ = False
    for anel in aneis:
        n = len(anel)
        for i in range(n):
            y1, x1 = anel[i]
            y2, x2 = anel[(i + 1) % n]
            if (y1 > lat) != (y2 > lat):
                xint = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
                if lon < xint:
                    dentro_ = not dentro_
    return dentro_


def dist_m(lat1, lon1, lat2, lon2):
    """Distância em metros, equirectangular (R = 6371000)."""
    lat0 = math.radians((lat1 + lat2) / 2.0)
    x = math.radians(lon2 - lon1) * math.cos(lat0) * R
    y = math.radians(lat2 - lat1) * R
    return math.hypot(x, y)


def dist_seg_m(lat, lon, a, b):
    """Distância em metros do ponto ao segmento a-b (projecção com limite 0..1)."""
    lat0 = math.radians(lat)

    def xy(p):
        return (math.radians(p[1] - lon) * math.cos(lat0) * R,
                math.radians(p[0] - lat) * R)

    ax, ay = xy(a)
    bx, by = xy(b)
    dx, dy = bx - ax, by - ay
    den = dx * dx + dy * dy
    if den == 0:
        t = 0.0
    else:
        t = -(ax * dx + ay * dy) / den
        t = max(0.0, min(1.0, t))
    return math.hypot(ax + t * dx, ay + t * dy)


def dist_partes_m(lat, lon, partes):
    """Mínimo, por parte, da distância ao segmento. Nunca liga partes entre si."""
    melhor = float("inf")
    for parte in partes:
        if not parte:
            continue
        if len(parte) == 1:
            melhor = min(melhor, dist_m(lat, lon, parte[0][0], parte[0][1]))
        for i in range(len(parte) - 1):
            melhor = min(melhor, dist_seg_m(lat, lon, parte[i], parte[i + 1]))
    return melhor


def dist_poligono(lat, lon, aneis):
    """0 se está dentro; senão distância à fronteira dos anéis."""
    if dentro(lat, lon, aneis):
        return 0.0
    melhor = float("inf")
    for anel in aneis:
        n = len(anel)
        for i in range(n):
            melhor = min(melhor, dist_seg_m(lat, lon, anel[i], anel[(i + 1) % n]))
    return melhor


def dentro_buffer(lat, lon, aneis, m=50):
    """Verdadeiro se o ponto está dentro ou a até m metros da fronteira."""
    return dist_poligono(lat, lon, aneis) <= m


def _testes():
    lum = poligono("lumiar")
    ben = poligono("benfica")
    assert dentro(38.7751509, -9.1648109, lum), "Lumiar: ponto deveria estar dentro do Lumiar"
    assert not dentro(38.7751509, -9.1648109, ben), "Lumiar: ponto não deveria estar em Benfica"
    assert dentro(38.7481712, -9.1994775, ben), "Benfica: ponto deveria estar dentro de Benfica"
    assert not dentro(38.7481712, -9.1994775, lum), "Benfica: ponto não deveria estar no Lumiar"
    d = dist_m(38.7, -9.1, 38.709, -9.1)
    assert 995 <= d <= 1005, "dist_m fora de 995..1005: %r" % d
    partes = [[[38.75, -9.172], [38.75, -9.170]], [[38.75, -9.1683], [38.75, -9.1663]]]
    dp = dist_partes_m(38.75, -9.16915, partes)
    assert dp > 60, "dist_partes_m deveria ser > 60: %r" % dp
    print("c1_geo OK | Lumiar/Benfica dentro-fora certos | dist_m=%.1f m | "
          "dist_partes_m=%.1f m (nao liga partes)" % (d, dp))
    print("  aneis: Lumiar=%d, Benfica=%d" % (len(lum), len(ben)))


if __name__ == "__main__":
    _testes()
