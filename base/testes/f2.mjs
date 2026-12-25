// Testes F2: pré-viagem pela estrada, frases cheias e resumo escrito. Todo o tráfego externo é simulado.
// Uso (servidor em docs/ na 8124): node base/testes/f2.mjs "<pasta do playwright>"
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require = createRequire(import.meta.url);
const {chromium} = require(process.argv[2]);
const BASE = 'http://127.0.0.1:8124/';
const OSRM = readFileSync(new URL('./dados/osrm-lisboa-porto.json', import.meta.url), 'utf8');

const TERRAS = ['Lisboa', 'Loures', 'Santarém', 'Leiria', 'Coimbra', 'Aveiro', 'Porto'];
const terra = lat => TERRAS[Math.max(0, Math.min(6, Math.floor((+lat - 38.7) / 0.36)))];
const LONGO = 'Um texto de teste suficientemente comprido para contar como informação a sério sobre o lugar.';
const json = (route, corpo, status = 200) => route.fulfill({status, contentType: 'application/json',
  headers: {'access-control-allow-origin': '*'}, body: typeof corpo === 'string' ? corpo : JSON.stringify(corpo)});

function wiki(u) {
  const q = u.searchParams;
  const pag = (id, title, extract, lat, lon) => ({pageid: id, title, extract,
    fullurl: 'https://pt.wikipedia.org/wiki/' + encodeURIComponent(title), coordinates: [{lat, lon}]});
  if (q.get('generator') === 'search') {
    const n = q.get('gsrsearch'), i = TERRAS.indexOf(n);
    if (i < 0) return {query: {pages: []}};
    const lat = 38.7 + i * 0.36 + 0.18;
    return {query: {pages: [pag(100 + i, n, `${n} é uma cidade portuguesa de teste com muita história para contar.`, lat, -8.8)]}};
  }
  if (q.get('list') === 'geosearch') {
    const [lat, lon] = q.get('gscoord').split('|').map(Number), i = TERRAS.indexOf(terra(lat));
    return {query: {geosearch: [{pageid: 200 + i, title: `Castelo de ${TERRAS[i]}`, lat, lon: lon + 0.01, dist: 900},
      {pageid: 300 + i, title: `Vilar de ${TERRAS[i]}`, lat, lon: lon + 0.01, dist: 950}]}};
  }
  if (q.get('list') === 'categorymembers') return {query: {categorymembers: [{title: 'Prato ' + q.get('cmtitle').slice(-12)}]}};
  if (q.get('pageids')) return {query: {pages: q.get('pageids').split('|').map(Number).map(id => {
    const nome = TERRAS[id % 100];
    if (id >= 300) return pag(id, `Vilar de ${nome}`, `Vilar de ${nome} é uma povoação portuguesa. ${LONGO}`, 40, -8.6);
    const ex = id >= 200
      ? `O Castelo de ${nome} é um monumento. ${LONGO} <img src=x onerror="window.MAU=1">.`
      : `${nome} é uma cidade portuguesa. ${LONGO}\n\n== História ==\nA história de ${nome} é antiga e variada. ${LONGO} ${LONGO}`;
    return pag(id, id >= 200 ? `Castelo de ${nome}` : nome, ex, 40, -8.6);
  })}};
  if (q.get('titles')) return {query: {pages: [{pageid: 9, title: q.get('titles'), extract: `${q.get('titles')} é um prato. ${LONGO}`}]}};
  return {query: {}};
}

async function pagina(browser, {osrm = 'ok'} = {}) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const conta = {osrm: 0, nom: [], erros: [], todos: 0};
  page.on('pageerror', e => conta.erros.push(e.message));
  await page.route('**/*', async route => {
    const url = route.request().url();
    // Estas provas medem o percurso sem fichas de concelho (as fichas têm prova própria, F3).
    if (url.startsWith(BASE + 'base/indice.json')) {
      const r = await route.fetch(), i = await r.json();
      delete i.concelhos;
      return json(route, i);
    }
    if (url.startsWith(BASE)) return route.continue();
    const u = new URL(url);
    conta.todos++;
    if (/router\.project-osrm|routing\.openstreetmap/.test(u.host)) {
      conta.osrm++;
      if (osrm === '500') return json(route, {}, 500);
      if (osrm === 'demora') { await new Promise(r => setTimeout(r, 10000)); return json(route, OSRM).catch(() => {}); }
      if (osrm === 'noroute') return json(route, {code: 'NoRoute'});
      if (osrm === 'ilha') { const d = JSON.parse(OSRM); d.waypoints[1].distance = 1419836; return json(route, d); }
      return json(route, OSRM);
    }
    if (u.host.startsWith('nominatim')) {
      conta.nom.push(Date.now());
      if (u.pathname.includes('search')) {
        const porto = /porto/i.test(u.searchParams.get('q'));
        return json(route, [{lat: porto ? '41.1579' : '38.7223', lon: porto ? '-8.6291' : '-9.1393', display_name: 'x'}]);
      }
      const c = terra(u.searchParams.get('lat'));
      return json(route, {address: {municipality: c, suburb: c, county: c === 'Lisboa' ? 'Lisboa' : c}});
    }
    if (u.host.endsWith('wikipedia.org')) return json(route, wiki(u));
    return route.abort();
  });
  await page.addInitScript(() => { try { speechSynthesis.speak = () => {}; } catch (e) {} });
  await page.goto(BASE + '?v=' + Date.now(), {waitUntil: 'load'});
  await page.evaluate(() => { window.diz = () => {}; window.dizJa = () => {}; });
  return {ctx, page, conta};
}
const pede = async page => {
  await page.selectOption('#selFonte', 'sim');
  await page.fill('#txtPartida', 'Lisboa');
  await page.fill('#txtDestino', 'Porto');
  await page.click('#bVerResumo');
};
const pronto = page => page.waitForFunction(() => document.querySelector('#bParaResumo').hidden &&
  document.querySelector('#resumoEstado').textContent === '', null, {timeout: 90000});

const T = {};
T['F2-a estrada'] = async b => {
  const {ctx, page, conta} = await pagina(b);
  const r = await page.evaluate(async () => {
    const v = await resolveViagem('Lisboa', 'Porto');
    await resolveViagem('Lisboa', 'Porto');
    let soma = 0, salto = 0;
    for (let i = 1; i < v.p.length; i++) { const d = distM(...v.p[i - 1], ...v.p[i]); soma += d; salto = Math.max(salto, d); }
    return {real: v.real, soma, salto, total: v.distM, n: v.p.length};
  });
  await ctx.close();
  const ok = r.real && Math.abs(r.soma / r.total - 1) < 0.02 && r.salto < 3000 && conta.osrm === 1;
  return [ok, `${Math.round(r.total / 1000)} km, ${r.n} pontos, soma ${Math.round(r.soma / 1000)} km, salto máx ${Math.round(r.salto)} m, pedidos=${conta.osrm}`];
};
T['F2-b recurso à recta'] = async b => {
  const out = [];
  for (const modo of ['500', 'demora', 'noroute', 'ilha']) {
    const {ctx, page} = await pagina(b, {osrm: modo});
    const t0 = Date.now();
    const r = await page.evaluate(() => resolveViagem('Lisboa', 'Porto').then(v => ({real: v.real, n: v.p.length})));
    out.push({modo, ...r, ms: Date.now() - t0});
    await ctx.close();
  }
  return [out.every(o => !o.real && o.n === 9 && o.ms < 9500), out.map(o => `${o.modo}: ${o.n} pontos ${o.ms} ms`).join('; ')];
};
T['F2-c modo'] = async b => {
  const {ctx, page} = await pagina(b);
  const r = await page.evaluate(async () => {
    const m = [];
    window.anunciar = async () => { m.push(S.modo); };
    await iniciaPreViagem('Lisboa', 'Porto', 200);
    await new Promise(r => setTimeout(r, 2500));
    return m.slice(0, 3);
  });
  await ctx.close();
  return [r.length > 0 && r.every(x => x === 'carro'), `modos: ${r.join(',')}`];
};
T['F2-d frases cheias'] = async b => {
  const {ctx, page} = await pagina(b);
  const r = await page.evaluate(async () => {
    const longa = 'Aqui se conta uma coisa verdadeiramente interessante sobre o sítio, '.repeat(9) + 'e mais nada.';
    const itens = [['Castelo de Leiria e Jardins Envolventes da Encosta', 'Foi erguido por D. Afonso Henriques para vigiar a estrada do sul. Depois mudou muito.'],
      ['Ponte', 'Atravessa o rio desde o séc. XVI e ainda hoje serve quem passa. Tem seis arcos.'], ['Longo', longa]];
    S.ativos = {HISTORIA: true, SABORES: false, ECONOMIA: false, DEMOGRAFIA: false, ACTUALIDADE: false};
    S.canal = 'HISTORIA'; S.fonte = 'sim';
    const maus = []; let n = 0;
    for (const modo of Object.keys(MODOS)) for (const [nome, corpo] of itens) {
      S.modo = modo; S.ditos = new Set();
      CONSTRUTOR.HISTORIA = async () => [{chave: nome, texto: `${nome}. ${corpo}`}];
      const x = await narrar({local: {concelho: 'Leiria', freguesia: 'Leiria', linha: 'Leiria'}}, 39.7, -8.8, modo);
      const dito = paraVoz(x.gancho);
      const util = dito.replace(/^Mais à frente, perto de [^.]+\. /, '').replace(nome + '. ', '');
      n++;
      if (util.length < 25 || dito.length > MODOS[modo].limite + 1) maus.push(`${modo}/${nome}: «${dito.slice(0, 80)}» ${dito.length}`);
    }
    return {n, maus};
  });
  await ctx.close();
  return [r.n === 12 && !r.maus.length, `${r.n - r.maus.length}/${r.n} com conteúdo ${r.maus.join(' | ')}`];
};
T['F2-e só o nome'] = async b => {
  const {ctx, page} = await pagina(b);
  const r = await page.evaluate(async () => {
    S.ativos = {HISTORIA: true}; S.canal = 'HISTORIA'; S.fonte = 'sim'; S.ditos = new Set(); S.modo = 'carro';
    CONSTRUTOR.HISTORIA = async () => [{chave: 'Vazio', texto: 'Vazio. '}, {chave: 'Capela', texto: 'Capela. Foi construída no século XVII por um mercador da terra.'}];
    const x = await narrar({local: {concelho: 'Leiria', linha: 'Leiria'}}, 39.7, -8.8, 'carro');
    return {gancho: x.gancho, marcou: S.ditos.has('Vazio')};
  });
  await ctx.close();
  return [!r.marcou && r.gancho.includes('mercador'), `marcou o vazio=${r.marcou}; «${r.gancho}»`];
};
T['F2-f resumo, memória, conteúdo'] = async b => {
  const {ctx, page, conta} = await pagina(b);
  await page.evaluate(() => { window.ANTES = [JSON.stringify(M), localStorage.getItem('cv-mem'), S.ditos, S.ditos.size]; });
  await pede(page); await pronto(page);
  const r = await page.evaluate(() => {
    const [m, mem, ditos, n] = window.ANTES;
    const ps = [...document.querySelectorAll('#resumoCorpo p')].filter(p => p.querySelector('b'));
    const titulos = ps.map(p => p.childNodes[0].textContent + p.childNodes[1].textContent).filter(t => !t.startsWith('História'));
    const h = [...document.querySelectorAll('#resumoCorpo h3')];
    return {igual: m === JSON.stringify(M) && mem === localStorage.getItem('cv-mem') && ditos === S.ditos && n === S.ditos.size,
      terras: h.filter(x => x.textContent.startsWith('km ')).length, itens: ps.length,
      semLigacao: ps.filter(p => !p.querySelector('a[href^="https://pt.wikipedia.org/"]')).length,
      repetidos: titulos.length - new Set(titulos).size,
      vazias: h.filter(x => !x.nextElementSibling || x.nextElementSibling.tagName !== 'P').length,
      imagens: document.querySelectorAll('#resumoCorpo img').length + (window.MAU || 0),
      povoacoes: ps.filter(p => p.textContent.includes('Vilar de ')).length,
      comer: ps.filter(p => p.textContent.startsWith('Comer')).length,
      sub: document.querySelector('#resumoSub').textContent, guardado: !!localStorage.getItem('cv-resumo')};
  });
  const gaps = conta.nom.slice(1).map((t, i) => t - conta.nom[i]);
  await ctx.close();
  const ok = r.igual && r.terras === 7 && r.itens >= 14 && !r.semLigacao && !r.repetidos && !r.vazias && !r.imagens && !r.povoacoes && r.comer >= 1 &&
    r.guardado && Math.min(...gaps) >= 1150 && conta.nom.length <= 32 && conta.osrm === 1 && !conta.erros.length;
  return [ok, `M igual=${r.igual}; terras=${r.terras}; itens=${r.itens}; comer=${r.comer}; sem ligação=${r.semLigacao}; repetidos=${r.repetidos}; ` +
    `vazias=${r.vazias}; povoações=${r.povoacoes}; imagens=${r.imagens}; «${r.sub}»; nominatim=${conta.nom.length}, intervalo mín ${Math.min(...gaps)} ms; erros=${conta.erros.join()}`];
};
T['F2-g parar e reabrir sem rede'] = async b => {
  const {ctx, page, conta} = await pagina(b);
  await pede(page); await pronto(page);
  const n1 = await page.locator('#resumoCorpo h3').count();
  await page.click('#bFechaResumo');
  await page.route(/^https:/, r => r.abort());
  await page.click('#bUltimoResumo');
  const n2 = await page.locator('#resumoCorpo h3').count();
  await ctx.close();
  const s = await pagina(b);
  await pede(s.page);
  await s.page.waitForFunction(() => /A ver por onde passas: [3-9]/.test(document.querySelector('#resumoEstado').textContent));
  await s.page.click('#bParaResumo');
  await s.page.waitForTimeout(2000);
  const a = s.conta.todos;
  await s.page.waitForTimeout(3000);
  const d = s.conta.todos;
  await s.ctx.close();
  return [n1 === n2 && n1 > 0 && d === a, `títulos ${n1}→${n2}; pedidos 2 s e 5 s depois de Parar: ${a}→${d}`];
};

T['F2-h partida inexistente'] = async b => {
  const {ctx, page, conta} = await pagina(b);
  await page.route(/nominatim.*search.*Xpto/, r => json(r, []));
  const r = await page.evaluate(() => resolveViagem('Xpto', 'Porto'));
  await ctx.close();
  return [!!r.erro && /partida/.test(r.erro) && conta.osrm === 0, `erro=«${r.erro}»; pedidos de estrada=${conta.osrm}`];
};
T['F2-i Wikipédia falha'] = async b => {
  const {ctx, page} = await pagina(b);
  await page.route(/wikipedia\.org/, r => r.abort());
  await pede(page); await pronto(page);
  const h = await page.locator('#resumoCorpo h3').allTextContents();
  await ctx.close();
  return [h.includes('Não consegui ler') && !h.includes('Sem informação'), `títulos: ${h.join(' / ')}`];
};

const browser = await chromium.launch({channel: 'chrome', headless: true});
let mau = false;
for (const [id, fn] of Object.entries(T)) {
  if (process.argv[3] && !id.startsWith(process.argv[3])) continue;
  let ok = false, ev;
  try { [ok, ev] = await fn(browser); } catch (e) { ev = 'excepção: ' + String(e.message).split('\n')[0]; }
  if (!ok) mau = true;
  console.log(`${id} | ${ok ? 'PASSOU' : 'FALHOU'} | ${ev}`);
}
await browser.close();
process.exit(mau ? 1 : 0);
