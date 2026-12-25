// Testes F1 da base geo (PLANO-MARCO1-GEO.md, T12): baseAqui, detalheRua, canalHistoria, narrar, iniciaPreViagem.
// Uso (a partir da raiz do projecto, com o servidor em docs/ a correr na 8124):
//   node base/testes/f1.mjs "C:/Users/joaop/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright"
// Imprime 12 linhas "F1-x | PASSOU/FALHOU | números". Sai com código 1 se houver FALHOU.
// Todo o tráfego que não seja 127.0.0.1:8124 é abortado e contado por host.

import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';

const require = createRequire(import.meta.url);
const PW = process.argv[2];
if (!PW) {
  console.error('Uso: node base/testes/f1.mjs "<PW>"');
  process.exit(2);
}
const {chromium} = require(PW);

const BASE = 'http://127.0.0.1:8124/';
const LIMITE_PADRAO = 30000;
const LIMITE = {'F1-c': 90000, 'F1-e': 120000};

const PAT = JSON.parse(readFileSync(new URL('../c3/auditoria-patrimonio.json', import.meta.url), 'utf8')).itens;
const curto = s => String(s).replace(/\s+/g, ' ').slice(0, 700);

function comLimite(p, ms, id) {
  return Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error('TIMEOUT ' + ms + ' ms em ' + id)), ms))]);
}

// ---- Ajudas da página (definidas uma vez por contexto; só usam globais da app) ----
function ajudas() {
  const byId = (a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  const comp = p => {
    let s = 0;
    for (let i = 1; i < p.length; i++) s += distM(p[i - 1][0], p[i - 1][1], p[i][0], p[i][1]);
    return s;
  };
  // um ponto a cada `passo` metros, dentro de cada parte (nunca liga partes)
  const pontosCada = (partes, passo) => {
    const out = [];
    for (const parte of partes) {
      for (let i = 1; i < parte.length; i++) {
        const a = parte[i - 1], b = parte[i];
        const L = distM(a[0], a[1], b[0], b[1]);
        const n = Math.max(1, Math.round(L / passo));
        for (let j = 0; j < n; j++) {
          const t = j / n;
          out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
        }
      }
      if (parte.length) out.push(parte[parte.length - 1]);
    }
    return out;
  };
  // lê todos os tiles (pelo próprio baseTile da app) e lista vias e POI com o nº de factos do tile casa
  const tiles = async () => {
    const idx = await baseIndice();
    if (!idx) throw new Error('índice da base indisponível');
    const vias = [], pois = [];
    for (const gh of Object.keys(idx.tiles)) {
      const t = await baseTile(gh);
      if (!t) continue;
      const c = idx.tiles[gh].completo || {};
      for (const e of t.entidades) {
        const nF = t.factos.filter(f => f.entidade === e.id).length;
        const reg = {id: e.id, nome: e.nome, tipo: e.tipo, freguesia: e.freguesia, p: e.p,
          partes: e.partes || null, tile: gh, completoVia: !!c.via, nFactos: nF, outros: e.outros || []};
        if (e.tipo === 'via' && e.partes) {
          reg.comp = e.partes.reduce((s, p) => s + comp(p), 0);
          vias.push(reg);
        } else pois.push(reg);
      }
    }
    vias.sort(byId);
    pois.sort(byId);
    return {vias, pois, idx};
  };
  const viaMais = b => (b && b.entidades.find(e => e.tipo === 'via')) || null;
  const contaTilesIdb = () => new Promise(res => {
    try {
      const r = indexedDB.open('cv-base');
      r.onsuccess = () => {
        const db = r.result;
        try {
          const q = db.transaction('tiles').objectStore('tiles').count();
          q.onsuccess = () => { db.close(); res(q.result); };
          q.onerror = () => { db.close(); res(-1); };
        } catch (e) { db.close(); res(-1); }
      };
      r.onerror = () => res(-1);
    } catch (e) { res(-1); }
  });
  // uma via com factos, com um vértice a >1200 m do p da entidade (vértice de um stub)
  const stubLonge = async () => {
    const idx = await baseIndice();
    for (const gh of Object.keys(idx.tiles)) {
      const t = await baseTile(gh);
      if (!t) continue;
      for (const s of (t.stubs || [])) {
        const casa = await baseTile(s.tile_casa);
        if (!casa) continue;
        const e = casa.entidades.find(x => x.id === s.id);
        if (!e || !casa.factos.some(f => f.entidade === s.id)) continue;
        for (const parte of s.partes) for (const v of parte)
          if (distM(v[0], v[1], e.p[0], e.p[1]) > 1200) return {s, e, v};
      }
    }
    return null;
  };
  window.F1 = {comp, pontosCada, tiles, viaMais, contaTilesIdb, stubLonge};
}

// ---- Testes (cada um corre numa página nova; devolvem {estado, ev}) ----

// F1-a: 5 vias com factos; baseAqui(p,60) contém o id; 2.ª chamada < 50 ms
const F1a = async () => {
  const F = window.F1;
  const {vias} = await F.tiles();
  const eleg = vias.filter(v => v.nFactos > 0).slice(0, 5);
  let ok = eleg.length === 5;
  const linhas = [];
  for (const v of eleg) {
    const r1 = await baseAqui(v.p[0], v.p[1], 60);
    const a1 = !!(r1 && r1.entidades.some(e => e.id === v.id));
    const t0 = performance.now();
    const r2 = await baseAqui(v.p[0], v.p[1], 60);
    const ms = performance.now() - t0;
    const a2 = !!(r2 && r2.entidades.some(e => e.id === v.id));
    linhas.push(`${v.nome}: 1.ª ${a1 ? 'sim' : 'NÃO'}, 2.ª ${a2 ? 'sim' : 'NÃO'}, ${ms.toFixed(1)} ms`);
    ok = ok && a1 && a2 && ms < 50;
  }
  return {estado: ok ? 'PASSOU' : 'FALHOU',
    ev: `${eleg.length} vias com factos (de ${vias.length} vias na base); ${linhas.join('; ')}`};
};

// F1-b: 10 vias com factos em tiles completo.via; detalheRua no 1.º vértice (ou no seguinte, em cruzamento)
const F1b = async () => {
  const F = window.F1;
  const {vias} = await F.tiles();
  const eleg = vias.filter(v => v.completoVia && v.nFactos > 0).slice(0, 10);
  S.extra.rua = true;
  let ok = eleg.length === 10;
  const linhas = [];
  for (const v of eleg) {
    const verts = v.partes.flat();
    let pt = null;
    for (const q of verts.slice(0, 15)) {
      const b = await baseAqui(q[0], q[1], 60);
      const m = F.viaMais(b);
      if (m && m.id === v.id && m.dist <= 25) { pt = q; break; }
    }
    if (!pt) { ok = false; linhas.push(`${v.nome}: sem vértice em que a via seja a mais próxima`); continue; }
    S.ultimaRua = null;
    S.ditos = new Set();
    const r = await detalheRua(pt[0], pt[1], {concelho: 'Lisboa', freguesia: v.freguesia});
    const okv = !!(r && r.fonte === 'base' && typeof r.texto === 'string' && /^Estás (no|na|nas) /.test(r.texto));
    linhas.push(`${v.nome}: ${okv ? 'ok' : 'NÃO'} (${r ? 'fonte ' + r.fonte + ', «' + String(r.texto).slice(0, 40) + '…»' : 'null'})`);
    ok = ok && okv;
  }
  return {estado: ok ? 'PASSOU' : 'FALHOU', ev: `${eleg.length} vias testadas; ${linhas.join('; ')}`};
};

// F1-c: regra de ouro: pré-viagem Benfica→Lumiar não escreve em M nem em cv-mem; cv-base com tiles
const F1c = async () => {
  const F = window.F1;
  const pBen = {lat: 38.7481712, lon: -9.1994775}, pLum = {lat: 38.7751509, lon: -9.1648109};
  const og = window.geocodifica;
  window.geocodifica = async t => (/benfica/i.test(t) ? pBen : (/lumiar/i.test(t) ? pLum : null));
  try {
    await new Promise(r => setTimeout(r, 800));
    const antesM = JSON.stringify(M), antesC = localStorage.getItem('cv-mem');
    await iniciaPreViagem('Benfica', 'Lumiar', 200);
    let viuSim = false, fim = false;
    const t0 = Date.now();
    while (Date.now() - t0 < 80000) {
      if (S.fonte === 'sim') viuSim = true;
      if (viuSim && S.fonte === 'gps') { fim = true; break; }
      await new Promise(r => setTimeout(r, 250));
    }
    await new Promise(r => setTimeout(r, 1200));
    const depoisM = JSON.stringify(M), depoisC = localStorage.getItem('cv-mem');
    const tiles = await F.contaTilesIdb();
    const iguaisM = antesM === depoisM, iguaisC = antesC === depoisC;
    const ok = fim && iguaisM && iguaisC && tiles >= 1;
    return {estado: ok ? 'PASSOU' : 'FALHOU',
      ev: `viu sim=${viuSim}, terminou=${fim}; M igual=${iguaisM} (${antesM.length} e ${depoisM.length} car.); ` +
          `cv-mem igual=${iguaisC}; tiles em cv-base=${tiles}; estado final=${S.fonte}`};
  } finally {
    window.geocodifica = og;
  }
};

// F1-d: sem rede (fetch rejeita, memória limpa, _baseIdx=null) baseAqui ainda devolve factos
const F1d = async () => {
  const F = window.F1;
  const {vias} = await F.tiles();
  const v = vias.find(x => x.nFactos > 0);
  if (!v) return {estado: 'FALHOU', ev: '0 vias com factos'};
  const p = v.p;
  const r0 = await baseAqui(p[0], p[1], 60);
  await new Promise(r => setTimeout(r, 800));
  const og = window.fetch;
  let r1 = null, err = '';
  try {
    window.fetch = () => Promise.reject(new TypeError('sem rede (teste F1-d)'));
    _baseTiles.clear();
    _baseIdx = null;
    r1 = await baseAqui(p[0], p[1], 60);
  } catch (e) {
    err = String(e);
  } finally {
    window.fetch = og;
  }
  const n0 = r0 ? r0.factos.length : -1, n1 = r1 ? r1.factos.length : -1;
  const ok = n0 > 0 && n1 > 0;
  return {estado: ok ? 'PASSOU' : 'FALHOU',
    ev: `via ${v.nome}: com rede ${n0} factos; sem rede ${n1} factos${err ? '; excepção ' + err : ''}`};
};

// F1-e: 2 vias mais compridas com factos por freguesia (Lumiar, Benfica); um ponto a cada 50 m
const F1e = async () => {
  const F = window.F1;
  const {vias} = await F.tiles();
  const elig = vias.filter(v => v.nFactos > 0);
  const escolhidas = [];
  for (const fr of ['Lumiar', 'Benfica'])
    escolhidas.push(...elig.filter(v => v.freguesia === fr)
      .sort((a, b) => (b.comp - a.comp) || (a.id < b.id ? -1 : 1)).slice(0, 2));
  const antesM = JSON.stringify(M);
  const ogFonte = S.fonte;
  let total = 0, own = 0, nonNull = 0, baseN = 0;
  const linhas = [];
  const t0 = performance.now();
  try {
    for (const v of escolhidas) {
      const pts = F.pontosCada(v.partes, 50);
      let o = 0, n = 0, b2 = 0;
      for (const pt of pts) {
        S.fonte = 'sim';
        S.ditos = new Set();
        S.ultimaRua = null;
        const b = await baseAqui(pt[0], pt[1], 60);
        const m = F.viaMais(b);
        if (m && m.id === v.id && m.dist <= 25) o++;
        const r = await detalheRua(pt[0], pt[1], {concelho: 'Lisboa', freguesia: v.freguesia});
        if (r) { n++; if (r.fonte === 'base') b2++; }
      }
      total += pts.length; own += o; nonNull += n; baseN += b2;
      linhas.push(`${v.nome} (${v.freguesia}, ${Math.round(v.comp)} m): ${pts.length} pontos, própria via ${o}, não nulas ${n}, base ${b2}`);
    }
  } finally {
    S.fonte = ogFonte;
  }
  const ms = performance.now() - t0;
  const depoisM = JSON.stringify(M);
  const pOwn = total ? own / total : 0, pBase = nonNull ? baseN / nonNull : 0;
  const iguais = antesM === depoisM;
  const ok = escolhidas.length === 4 && total > 0 && pOwn >= 0.9 && nonNull > 0 && pBase >= 0.9 && iguais;
  return {estado: ok ? 'PASSOU' : 'FALHOU',
    ev: `${escolhidas.length} vias; ${total} pontos; própria via ≤25 m em ${(pOwn * 100).toFixed(1)} % (≥90 %); ` +
        `não nulas ${nonNull}, base ${(pBase * 100).toFixed(1)} % (≥90 %); M igual=${iguais}; ` +
        `tempo ${(ms / 1000).toFixed(1)} s (só reporta); ${linhas.join(' | ')}`};
};

// F1-f: _distPartes (partes separadas, segmento com limite 0..1) e stub com vértice a >1200 m
const F1f = async () => {
  const F = window.F1;
  const A = [[38.75, -9.172], [38.75, -9.170]], B = [[38.75, -9.1683], [38.75, -9.1663]];
  const d1 = _distPartes(38.75, -9.16915, [A, B]);
  const d2 = _distPartes(38.75, -9.171, [A, B]);
  const c1 = d1 > 60, c2 = d2 < 1;
  const x = await F.stubLonge();
  let c3 = false, ev3 = 'nenhum stub com factos e vértice a >1200 m do p';
  if (x) {
    const r = await baseAqui(x.v[0], x.v[1], 25);
    const en = r && r.entidades.find(e => e.id === x.s.id);
    const nF = r ? r.factos.filter(f => f.entidade === x.s.id).length : 0;
    c3 = !!(en && en.dist <= 25 && nF >= 1);
    ev3 = `stub ${x.s.nome} (${x.s.id}), vértice a ${Math.round(distM(x.v[0], x.v[1], x.e.p[0], x.e.p[1]))} m do p; ` +
          `baseAqui(vértice,25): dist=${en ? en.dist.toFixed(1) : '—'}, factos=${nF}`;
  }
  const ok = c1 && c2 && c3;
  return {estado: ok ? 'PASSOU' : 'FALHOU',
    ev: `_distPartes perto da junção = ${d1.toFixed(1)} m (>60: ${c1}); no segmento = ${d2.toFixed(3)} m (<1: ${c2}); ${ev3}`};
};

// F1-g: hash velho em memória → baseTile traz o novo; esquema 1 sem rede → ignorado
const F1g = async () => {
  const idx = await baseIndice();
  const ghs = Object.keys(idx.tiles);
  const g1 = ghs.find(g => idx.tiles[g].n_factos > 0), g2 = ghs.find(g => g !== g1);
  const og = window.fetch;
  let c1 = false, c2 = false, rebenta = false;
  let ev = '';
  try {
    const falso = {esquema: 2, tile: g1, entidades: [], factos: [], stubs: []};
    _baseTiles.set(g1, {gh: g1, hash: 'velho', tile: falso});
    const t1 = await baseTile(g1);
    c1 = !!(t1 && t1 !== falso && t1.esquema === 2 && t1.entidades.length > 0 &&
            _baseTiles.get(g1).hash === idx.tiles[g1].hash);
    const pCaso = t1 && t1.entidades.length ? t1.entidades[0].p : [38.75, -9.17];
    _baseTiles.set(g2, {gh: g2, hash: 'velho', tile: {esquema: 1, tile: g2, entidades: [], factos: [], stubs: []}});
    window.fetch = () => Promise.reject(new TypeError('sem rede (teste F1-g)'));
    const t2 = await baseTile(g2);
    try {
      await baseAqui(pCaso[0], pCaso[1], 60);
    } catch (e) {
      rebenta = true;
    }
    c2 = t2 === null && !rebenta;
    ev = `hash velho → tile novo=${c1} (${t1 ? t1.entidades.length : 'null'} entidades); ` +
         `esquema 1 sem rede → baseTile=${t2 === null ? 'null (ignorado)' : 'NÃO ignorado'}, baseAqui rebentou=${rebenta}`;
  } finally {
    window.fetch = og;
  }
  return {estado: c1 && c2 ? 'PASSOU' : 'FALHOU', ev};
};

// F1-h: canalHistoria com pontos de interesse da base, sem repetições; 10 narrar seguidos sem texto repetido
const F1h = async () => {
  const F = window.F1;
  const {pois} = await F.tiles();
  const cand = pois.filter(p => p.nFactos > 0 && p.nome && p.nome.length >= 5 && p.p);
  if (!cand.length) return {estado: 'FALHOU', ev: '0 pontos de interesse com factos'};
  const poi = cand[0];
  const vivas = ['patrimonioCML', 'patrimonioPorto', 'patrimonioCascais', 'olharEmVolta', 'filhosDaTerra'];
  const og = {};
  vivas.forEach(n => { og[n] = window[n]; window[n] = async () => []; });
  const extra = {...S.extra}, ativos = {...S.ativos}, ogFonte = S.fonte, ogCanal = S.canal;
  S.extra.gente = false; S.extra.leitura = false; S.extra.sipa = false;
  const lista = escolhidos => ({local: {concelho: 'Lisboa', freguesia: poi.freguesia, distrito: 'Lisboa', linha: poi.nome},
    modo: 'pe', lat: poi.p[0], lon: poi.p[1], latAtual: poi.p[0], lonAtual: poi.p[1], rumo: null, escolhidos, base: []});
  const doPoi = items => items.filter(i => (i.marca || []).includes('base-ent:' + poi.id));
  const doPoiOuVivo = items => items.filter(i => (i.marca || []).includes('base-ent:' + poi.id) || norm(i.chave) === norm(poi.nome));
  const artigo = () => ({titulo: poi.nome, texto: 'Texto de teste sobre o ponto.', qid: undefined});
  const partes = [];
  let ok = true;
  try {
    S.fonte = 'gps'; S.canal = 'HISTORIA';
    Object.keys(S.ativos).forEach(k => { S.ativos[k] = (k === 'HISTORIA'); });
    // (a) sem fontes vivas, o POI aparece como item da base, uma vez
    S.ditos = new Set();
    const a = await canalHistoria(lista([]));
    const ba = doPoi(a);
    const okA = ba.length === 1 && ba[0].chave.startsWith('base:');
    partes.push(`(a) itens do POI: ${ba.length}`); ok = ok && okA;
    // (b) artigo vivo com o nome do POI: um só item dessa entidade (a base substitui o vivo)
    S.ditos = new Set();
    const b = await canalHistoria(lista([artigo()]));
    const nb = doPoiOuVivo(b).length;
    partes.push(`(b) itens do POI com artigo vivo: ${nb}`); ok = ok && nb === 1;
    // (c) a base já foi dita: a 2.ª chamada, com o artigo vivo, não traz nem um nem outro
    S.ditos = new Set();
    const c1 = await canalHistoria(lista([]));
    const it = doPoi(c1)[0];
    if (it) { marcaDito(it.chave); (it.marca || []).forEach(marcaDito); }
    const c2 = await canalHistoria(lista([artigo()]));
    // pode vir o facto seguinte do mesmo POI; não pode vir o já dito nem o artigo vivo
    const nc = doPoiOuVivo(c2).filter(i => !it || i.chave === it.chave || !i.chave.startsWith('base:')).length;
    const okC = !!it && nc === 0;
    partes.push(`(c) depois de dito o da base: ${nc} repetidos`); ok = ok && okC;
    // (d) noutro contexto: o artigo vivo foi dito primeiro; a base não o repete
    S.ditos = new Set();
    marcaDito(poi.nome);
    const d = await canalHistoria(lista([artigo()]));
    const nbD = doPoi(d).length, vivoD = d.filter(i => i.chave === poi.nome).length;
    const okD = nbD === 0 && vivoD === 1;
    partes.push(`(d) base repetida: ${nbD}, artigo vivo: ${vivoD}`); ok = ok && okD;
    // (e) 10 narrar seguidos (ponto com mais POI com factos num raio de 300 m): nenhum texto repetido
    let melhor = cand[0], melhorN = -1;
    for (const c of cand.slice(0, 40)) {
      const n = cand.filter(q => distM(q.p[0], q.p[1], c.p[0], c.p[1]) <= 300).length;
      if (n > melhorN) { melhorN = n; melhor = c; }
    }
    S.ditos = new Set();
    const textos = [];
    for (let i = 0; i < 10; i++) {
      const r = await narrar({local: {concelho: 'Lisboa', freguesia: melhor.freguesia, distrito: 'Lisboa', linha: melhor.nome},
        modo: 'pe', lat: melhor.p[0], lon: melhor.p[1], latAtual: melhor.p[0], lonAtual: melhor.p[1], rumo: null,
        escolhidos: [], base: []}, melhor.p[0], melhor.p[1], 'pe');
      if (r && r.texto) textos.push(r.texto);
    }
    const distintos = new Set(textos).size;
    const okE = textos.length >= 1 && distintos === textos.length;
    partes.push(`(e) ${textos.length} textos não nulos, ${distintos} distintos`); ok = ok && okE;
  } finally {
    vivas.forEach(n => { window[n] = og[n]; });
    Object.assign(S.extra, extra);
    Object.assign(S.ativos, ativos);
    S.fonte = ogFonte; S.canal = ogCanal;
  }
  return {estado: ok ? 'PASSOU' : 'FALHOU', ev: `POI «${poi.nome}» (${poi.id}); ${partes.join('; ')}`};
};

// F1-i: com S.fonte="gps", narrar diz um item da base: M.ditos tem «base:…», M.entidades tem o nome, nenhuma chave «base…»
const F1i = async () => {
  const F = window.F1;
  const {pois} = await F.tiles();
  const cand = pois.filter(p => p.nFactos > 0 && p.nome && p.nome.length >= 5 && p.p);
  if (!cand.length) return {estado: 'FALHOU', ev: '0 pontos de interesse com factos'};
  const poi = cand[0];
  const vivas = ['patrimonioCML', 'patrimonioPorto', 'patrimonioCascais', 'olharEmVolta', 'filhosDaTerra'];
  const og = {};
  vivas.forEach(n => { og[n] = window[n]; window[n] = async () => []; });
  const extra = {...S.extra}, ativos = {...S.ativos}, ogFonte = S.fonte, ogCanal = S.canal;
  S.extra.gente = false; S.extra.leitura = false; S.extra.sipa = false;
  let r = null;
  try {
    S.fonte = 'gps'; S.canal = 'HISTORIA';
    Object.keys(S.ativos).forEach(k => { S.ativos[k] = (k === 'HISTORIA'); });
    S.ditos = new Set();
    r = await narrar({local: {concelho: 'Lisboa', freguesia: poi.freguesia, distrito: 'Lisboa', linha: poi.nome},
      modo: 'pe', lat: poi.p[0], lon: poi.p[1], latAtual: poi.p[0], lonAtual: poi.p[1], rumo: null,
      escolhidos: [], base: []}, poi.p[0], poi.p[1], 'pe');
  } finally {
    vivas.forEach(n => { window[n] = og[n]; });
    Object.assign(S.extra, extra);
    Object.assign(S.ativos, ativos);
    S.fonte = ogFonte; S.canal = ogCanal;
  }
  const kb = Object.keys(M.ditos).filter(k => k.startsWith('base:'));
  const ent = !!M.entidades[poi.nome];
  const kbEnt = Object.keys(M.entidades).filter(k => k.startsWith('base'));
  const disse = !!(r && r.texto && r.texto.includes(poi.nome));
  const ok = !!r && r.canal === 'HISTORIA' && disse && kb.length >= 1 && ent && kbEnt.length === 0;
  return {estado: ok ? 'PASSOU' : 'FALHOU',
    ev: `POI «${poi.nome}»; narrar: canal=${r ? r.canal : 'null'}, disse o POI=${disse}; M.ditos com base:=${kb.length}; ` +
        `M.entidades com o nome=${ent}; chaves «base» em M.entidades=${kbEnt.length}`};
};

// F1-j: ecrã «Fontes e licenças» (arranque e rodapé), com rede e sem índice nenhum; não toca em M
const F1j = async () => {
  const antes = JSON.stringify(M);
  const q = s => document.querySelector(s);
  const links = [...document.querySelectorAll('.lnkFontes')];
  const visivel = () => getComputedStyle(q('#fontes')).display !== 'none';
  const abre = async l => { l.click(); await new Promise(r => setTimeout(r, 1800)); };
  const li = () => q('#listaFontes').children.length;
  const noTopo = () => { const b = q('#bFechaFontes').getBoundingClientRect();
    return document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2) === q('#bFechaFontes'); };
  await abre(links.find(l => l.closest('#arranque')));
  const n1 = li(), t = q('#fontes').textContent, hrefs = q('#listaFontes').querySelectorAll('a[href^="https://"]').length;
  const ok1 = visivel() && noTopo() && n1 === 43 && /património/.test(t) && /OpenStreetMap/.test(t) &&
    t.includes('CC BY-SA 4.0') && t.includes('inteligência artificial') && hrefs === 43;
  q('#bFechaFontes').click(); const fechou = !visivel();
  await abre(links.find(l => l.closest('nav'))); const ok2 = visivel(); q('#bFechaFontes').click();
  const ogF = window.fetch; window.fetch = () => Promise.reject(new Error('sem rede'));
  _baseIdx = null;
  await new Promise(r => { const d = indexedDB.open('cv-base'); d.onsuccess = () => {
    const x = d.result.transaction('meta', 'readwrite'); x.objectStore('meta').clear(); x.oncomplete = () => { d.result.close(); r(); }; }; });
  await abre(links[0]); const n3 = li(); window.fetch = ogF;
  const mIgual = antes === JSON.stringify(M);
  const ok = links.length === 2 && ok1 && fechou && ok2 && n3 === 9 && mIgual;
  return {estado: ok ? 'PASSOU' : 'FALHOU',
    ev: `links=${links.length}; itens=${n1}, com ligação=${hrefs}; arranque ok=${ok1}; fecha=${fechou}; rodapé ok=${ok2}; sem rede itens=${n3}; M igual=${mIgual}`};
};

// F1-k: linha «Base: N de M zonas prontas» na pré-viagem (uma no Lumiar/Benfica, nenhuma em Faro, que não tem base)
const F1k = async () => {
  const antes = JSON.stringify(M), linhas = [], og = window.regista;
  window.regista = (tag, texto) => { if (/zonas prontas/.test(texto)) linhas.push(texto); };
  let lx = [], faro = 0;
  try {
    await basePreCarrega([[38.7481712, -9.1994775], [38.7751509, -9.1648109]], 1.4);
    lx = linhas.splice(0);
    await basePreCarrega([[37.0176, -7.9308], [37.0194, -7.9304]], 1.4);
    faro = linhas.length;
  } finally { window.regista = og; }
  const m = /^Base: (\d+) de (\d+) zonas prontas\.$/.exec(lx[0] || '');
  const ok = lx.length === 1 && !!m && m[1] === m[2] && +m[2] > 0 && faro === 0 && antes === JSON.stringify(M);
  return {estado: ok ? 'PASSOU' : 'FALHOU', ev: `Lisboa: ${lx.length} linha(s) «${lx[0] || ''}»; Faro: ${faro}; M igual=${antes === JSON.stringify(M)}`};
};

// F1-l: nos tiles há só o património conferido (todo CC0); o distorcido fica de fora
const F1l = async () => {
  const idx = await baseIndice(), vistos = new Map();
  for (const gh of Object.keys(idx.tiles)) {
    const t = await baseTile(gh);
    for (const f of (t && t.factos) || []) if (f.fonte.titulo.startsWith('Património (CML)')) vistos.set(f.id, f.licenca);
  }
  const bons = window.PAT.filter(i => i.veredicto === 'ok').map(i => i.id);
  const maus = window.PAT.filter(i => i.veredicto !== 'ok').map(i => i.id);
  const faltam = bons.filter(i => !vistos.has(i)).length, saiu = maus.filter(i => vistos.has(i)).length;
  const lic = [...new Set(vistos.values())];
  const ok = bons.length > 0 && vistos.size === bons.length && !faltam && !saiu && lic.join() === 'CC0';
  return {estado: ok ? 'PASSOU' : 'FALHOU',
    ev: `património nos tiles=${vistos.size} (conferidos ok=${bons.length}); em falta=${faltam}; distorcidos presentes=${saiu}; licenças=${lic.join()}`};
};

const TESTES = [['F1-a', F1a], ['F1-b', F1b], ['F1-c', F1c], ['F1-d', F1d], ['F1-e', F1e],
  ['F1-f', F1f], ['F1-g', F1g], ['F1-h', F1h], ['F1-i', F1i],
  ['F1-j', F1j], ['F1-k', F1k], ['F1-l', F1l]];

// ---- Execução: contexto novo para cada teste; limite por teste ----
async function correr(browser, id, fn) {
  const limite = LIMITE[id] || LIMITE_PADRAO;
  const bloq = {};
  let ctx = null;
  try {
    ctx = await browser.newContext();
    const page = await ctx.newPage();
    const erros = [];
    page.on('pageerror', e => erros.push(String((e && e.message) || e)));
    await page.route('**/*', route => {
      const u = route.request().url();
      if (u.startsWith(BASE)) return route.continue();
      let host;
      try { host = new URL(u).host; } catch (e) { host = '?'; }
      bloq[host] = (bloq[host] || 0) + 1;
      if (u.includes('Cultura_Toponimia')) bloq.__toponimia = (bloq.__toponimia || 0) + 1;
      return route.abort();
    });
    await page.addInitScript(() => { try { speechSynthesis.speak = () => {}; } catch (e) {} });
    await page.goto(BASE + '?v=' + Date.now(), {waitUntil: 'load', timeout: 30000});
    await page.evaluate(() => { window.diz = () => {}; window.dizJa = () => {}; });
    await page.evaluate(ajudas);
    await page.evaluate(d => { window.PAT = d; }, PAT);
    const r = await comLimite(page.evaluate(fn), limite, id);
    let estado = r.estado, ev = r.ev;
    if (id === 'F1-b' && bloq.__toponimia) {
      estado = 'FALHOU';
      ev += `; pedidos a Cultura_Toponimia: ${bloq.__toponimia}`;
    }
    const externos = Object.fromEntries(Object.entries(bloq).filter(([k]) => !k.startsWith('__')));
    const pe = erros.length ? `; erros de página: ${erros.length} (1.º: ${curto(erros[0])})` : '';
    return {estado, ev: ev + pe + `; pedidos externos bloqueados: ${JSON.stringify(externos)}`};
  } catch (e) {
    return {estado: 'FALHOU', ev: 'excepção: ' + curto((e && e.message) || e)};
  } finally {
    if (ctx) await ctx.close().catch(() => {});
  }
}

const browser = await chromium.launch({channel: 'chrome', headless: true});
let algumFalhou = false;
try {
  for (const [id, fn] of TESTES) {
    const r = await correr(browser, id, fn);
    if (r.estado !== 'PASSOU') algumFalhou = true;
    console.log(`${id} | ${r.estado} | ${curto(r.ev)}`);
  }
} finally {
  await browser.close();
}
process.exit(algumFalhou ? 1 : 0);
