// Testes F3: as cinco cidades (fichas de concelho, pontos de interesse, homónimos, sem base, memória).
// Uso (a partir da raiz, com o servidor em docs/ na 8124): node base/testes/f3.mjs "<pasta do playwright>"
// Usa a base real de docs/base; todo o tráfego externo é simulado.
import {createRequire} from 'node:module';
import {readFileSync, readdirSync} from 'node:fs';
const require = createRequire(import.meta.url);
const {chromium} = require(process.argv[2]);
const BASE = 'http://127.0.0.1:8124/';
const OSRM = readFileSync(new URL('./dados/osrm-lisboa-porto.json', import.meta.url), 'utf8');
const PASTA = new URL('../../docs/base/', import.meta.url);
const INDICE = JSON.parse(readFileSync(new URL('indice.json', PASTA), 'utf8'));
const FICHAS = Object.fromEntries(readdirSync(new URL('c/', PASTA)).map(f =>
  [f.replace('.json', ''), JSON.parse(readFileSync(new URL('c/' + f, PASTA), 'utf8'))]));
const CINCO = ['porto', 'coimbra', 'gaia', 'aveiro', 'leiria'];

const TERRAS = ['Lisboa', 'Loures', 'Santarém', 'Leiria', 'Coimbra', 'Aveiro', 'Porto'];
const terra = lat => TERRAS[Math.max(0, Math.min(6, Math.floor((+lat - 38.7) / 0.36)))];
const json = (route, corpo) => route.fulfill({status: 200, contentType: 'application/json',
  headers: {'access-control-allow-origin': '*'}, body: typeof corpo === 'string' ? corpo : JSON.stringify(corpo)});

async function pagina(browser, {semBase = false} = {}) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const erros = [];
  page.on('pageerror', e => erros.push(e.message));
  await page.route('**/*', async route => {
    const url = route.request().url();
    if (url.startsWith(BASE)) return semBase && url.startsWith(BASE + 'base/') ? route.abort() : route.continue();
    const u = new URL(url);
    if (/router\.project-osrm|routing\.openstreetmap/.test(u.host)) return json(route, OSRM);
    if (u.host.startsWith('nominatim')) {
      if (u.pathname.includes('search')) {
        const porto = /porto/i.test(u.searchParams.get('q'));
        return json(route, [{lat: porto ? '41.1579' : '38.7223', lon: porto ? '-8.6291' : '-9.1393', display_name: 'x'}]);
      }
      const c = terra(u.searchParams.get('lat'));
      return json(route, {address: {municipality: c, suburb: c, county: c}});
    }
    if (u.host.endsWith('wikipedia.org')) return json(route, {query: {pages: [], geosearch: []}});
    return route.abort();
  });
  await page.addInitScript(() => { try { speechSynthesis.speak = () => {}; } catch (e) {} });
  await page.goto(BASE + '?v=' + Date.now(), {waitUntil: 'load'});
  await page.evaluate(() => { window.diz = () => {}; window.dizJa = () => {}; });
  return {ctx, page, erros};
}

const T = {};
T['F3-a fichas'] = async () => {
  const faltam = CINCO.filter(s => !INDICE.concelhos?.[s] || !FICHAS[s] || !FICHAS[s].factos.length ||
    !FICHAS[s].indicadores.length || !FICHAS[s].destaques.length);
  return [!faltam.length, CINCO.map(s => `${s}: ${FICHAS[s]?.factos.length || 0} factos, ${FICHAS[s]?.destaques.length || 0} sítios`).join('; ') +
    (faltam.length ? ' FALTAM ' + faltam : '')];
};
T['F3-b fontes, licença e anos'] = async () => {
  const maus = [];
  for (const s of CINCO) {
    for (const f of [...FICHAS[s].factos, ...FICHAS[s].destaques]) {
      if (!/^https:\/\//.test(f.fonte?.url || '') || !f.fonte.titulo || !/^(CC0|CC-BY|CC BY|ODbL|facto citado)/.test(f.licenca))
        maus.push(`${s}: fonte/licença ${f.texto.slice(0, 40)}`);
      if (f.faceta === 'economia' && /\d/.test(f.texto) && !/\b(1[0-9]{3}|20[0-9]{2})\b|século/i.test(f.texto))
        maus.push(`${s}: economia sem ano «${f.texto.slice(0, 60)}»`);
    }
    for (const i of FICHAS[s].indicadores) if (!i.ano || !/^https:\/\/www\.ine\.pt\//.test(i.url)) maus.push(`${s}: indicador ${i.chave}`);
  }
  return [!maus.length && INDICE.atribuicao.some(a => /INE/.test(a.fonte)), maus.slice(0, 5).join(' | ') || 'todos com fonte, licença e ano'];
};
T['F3-c um ponto com facto em cada cidade'] = async b => {
  const {ctx, page, erros} = await pagina(b);
  const out = [];
  for (const s of CINCO) {
    const d = FICHAS[s].destaques[0];
    out.push(await page.evaluate(async ([slug, nome, p, concelho]) => {
      S.ditos = new Set();
      const escolhidos = [], fora = [];
      await _juntaBase({lat: p[0], lon: p[1], modo: 'pe', escolhidos}, fora);
      const h = await factoConcelho(concelho, 'historia');
      return {slug, n: fora.length, achou: fora.some(x => x.nome === nome), hist: !!h && h.texto.startsWith('Sobre ' + concelho)};
    }, [s, d.nome, d.p, FICHAS[s].concelho]));
  }
  const nada = await page.evaluate(async () => { const fora = []; S.ditos = new Set();
    await _juntaBase({lat: 40.0, lon: -10.5, modo: 'pe', escolhidos: []}, fora);
    return {n: fora.length, f: await factoConcelho('Sines', 'historia')}; });
  await ctx.close();
  return [out.every(o => o.achou && o.hist) && !nada.n && !nada.f && !erros.length,
    out.map(o => `${o.slug}: ${o.n} sítios, o pedido ${o.achou}`).join('; ') + `; no mar ${nada.n}, concelho sem ficha ${nada.f}; erros=${erros.join()}`];
};
T['F3-d Porto e Gaia na ponte não repetem'] = async b => {
  const {ctx, page} = await pagina(b);
  const r = await page.evaluate(async () => {
    S.ditos = new Set(); const vistos = [];
    for (let volta = 0; volta < 6; volta++) {
      const fora = [];
      await _juntaBase({lat: 41.1399, lon: -8.6094, modo: 'pe', escolhidos: []}, fora);
      if (!fora.length) break;
      vistos.push(fora[0].texto);
      for (const m of [fora[0].chave, ...(fora[0].marca || [])]) S.ditos.add(m);
    }
    return {n: vistos.length, rep: vistos.length - new Set(vistos).size};
  });
  await ctx.close();
  return [r.n >= 2 && r.rep === 0, `${r.n} sítios ditos, ${r.rep} repetidos`];
};
T['F3-e sem a base a app segue'] = async b => {
  const {ctx, page, erros} = await pagina(b, {semBase: true});
  const r = await page.evaluate(async () => {
    const fora = [{chave: 'x', texto: 'x'}];
    await _juntaBase({lat: 41.1399, lon: -8.6094, modo: 'pe', escolhidos: []}, fora);
    return {n: fora.length, f: await factoConcelho('Porto', 'historia'), c: await baseConcelho('Porto')};
  });
  await ctx.close();
  return [r.n === 1 && !r.f && !r.c && !erros.length, `fontes vivas=${r.n}, ficha=${r.c}, erros=${erros.join()}`];
};
T['F3-f resumo da pré-viagem com a base'] = async b => {
  const {ctx, page, erros} = await pagina(b);
  await page.evaluate(() => { window.ANTES = [JSON.stringify(M), localStorage.getItem('cv-mem'), S.ditos.size]; });
  await page.selectOption('#selFonte', 'sim');
  await page.fill('#txtPartida', 'Lisboa');
  await page.fill('#txtDestino', 'Porto');
  await page.click('#bVerResumo');
  await page.waitForFunction(() => document.querySelector('#bParaResumo').hidden &&
    document.querySelector('#resumoEstado').textContent === '', null, {timeout: 120000});
  const r = await page.evaluate(() => {
    const t = document.querySelector('#resumoCorpo').textContent;
    const [m, mem, n] = window.ANTES;
    return {igual: m === JSON.stringify(M) && mem === localStorage.getItem('cv-mem') && n === S.ditos.size,
      numeros: (t.match(/residentes \(20\d\d\)/g) || []).length,
      ine: document.querySelectorAll('#resumoCorpo a[href^="https://www.ine.pt/"]').length, fontes: /Fontes: .*INE/.test(t),
      imgs: document.querySelectorAll('#resumoCorpo img').length};
  });
  await ctx.close();
  return [r.igual && r.numeros >= 4 && r.ine >= 4 && r.fontes && !r.imgs && !erros.length,
    `M igual=${r.igual}; concelhos com números=${r.numeros}; ligações INE=${r.ine}; rodapé=${r.fontes}; erros=${erros.join()}`];
};

const browser = await chromium.launch({channel: 'chrome', headless: true});
let mau = 0;
for (const [nome, fn] of Object.entries(T)) {
  let ok = false, nota;
  try { [ok, nota] = await fn(browser); } catch (e) { nota = e.message.slice(0, 300); }
  if (!ok) mau++;
  console.log(`${nome} | ${ok ? 'PASSOU' : 'FALHOU'} | ${nota}`);
}
await browser.close();
process.exit(mau ? 1 : 0);
