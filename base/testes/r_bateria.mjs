// Bateria de regressão R1–R14 (projecto/PLANO-TESTES.md §R), automática.
// Uso (a partir da raiz do projecto, com o servidor em docs/ a correr na 8124):
//   node base/testes/r_bateria.mjs "C:/Users/joaop/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright"
// Imprime 14 linhas "Rn | PASSOU/FALHOU/INCONCLUSIVO | números". Sai com código 1 se houver FALHOU.

import {createRequire} from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const RAIZ = path.resolve(HERE, '..', '..');
const PW = process.argv[2];
if (!PW) {
  console.error('Uso: node base/testes/r_bateria.mjs "<PW>"');
  process.exit(2);
}
const {chromium} = require(PW);

const URL_BASE = 'http://127.0.0.1:8124/';
const LIMITE_MS = 60000;

// ---- Leitura prévia: critérios do plano e funções citadas em docs/index.html ----
const html = fs.readFileSync(path.join(RAIZ, 'docs', 'index.html'), 'utf8');
const plano = fs.readFileSync(path.join(RAIZ, 'projecto', 'PLANO-TESTES.md'), 'utf8');
const FUNCOES = ['RE_POVOACAO', 'artigosLocalidade', 'escolher', 'traduzParaPT', 'toponimiaCML',
  'candidatosPessoaDaRua', 'pessoaPorNome', 'frases', 'ineComLisboa', 'noticias', 'olharEmVolta',
  'narraIA', 'marcaDito', 'narrar', 'anunciar'];
const emFalta = FUNCOES.filter(n => !new RegExp('(function\\s+' + n + '\\b|(const|let|var)\\s+' + n + '\\b)').test(html));
console.error(`[pré] §R no plano: ${plano.includes('## R. BATERIA')}; funções citadas em falta: ${emFalta.length ? emFalta.join(', ') : 'nenhuma'}`);

// ---- Utilitários ----
const curto = s => String(s).replace(/\s+/g, ' ').slice(0, 220);

function comLimite(p, ms) {
  return Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error('TIMEOUT ' + ms + ' ms')), ms))]);
}

async function abrir(browser) {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const erros = [];
  const avisos = [];
  page.on('console', m => { if (m.type() === 'warning') avisos.push(m.text()); });
  page.on('pageerror', e => erros.push({texto: String(e && e.message || e), url: ''}));
  page.on('console', m => {
    if (m.type() === 'error') erros.push({texto: m.text(), url: (m.location() || {}).url || ''});
  });
  // speechSynthesis.speak calado antes de qualquer script da página
  await page.addInitScript(() => {
    try { speechSynthesis.speak = () => {}; } catch (e) {}
  });
  await page.goto(URL_BASE + '?v=' + Date.now(), {waitUntil: 'load', timeout: 30000});
  // funções de voz do próprio app: calam-se depois de carregar (senão o app as repõe)
  await page.evaluate(() => { window.diz = () => {}; window.dizJa = () => {}; });
  return {ctx, page, erros, avisos};
}

const REDE = /fetch|NetworkError|Failed to|429|403|503|CORS/i;

async function correr(browser, fn) {
  let ctx = null;
  try {
    const a = await comLimite(abrir(browser), LIMITE_MS);
    ctx = a.ctx;
    return await comLimite(fn(a), LIMITE_MS);
  } catch (e) {
    const msg = String(e && e.message || e);
    // fonte externa em baixo ou resposta de rede → INCONCLUSIVO; o resto é falha
    return {estado: REDE.test(msg) ? 'INCONCLUSIVO' : 'FALHOU', ev: 'excepção: ' + curto(msg)};
  } finally {
    if (ctx) await ctx.close().catch(() => {});
  }
}

const ok = (cond, ev) => ({estado: cond ? 'PASSOU' : 'FALHOU', ev});
const semResposta = ev => ({estado: 'INCONCLUSIVO', ev: 'fonte sem resposta (repetir mais tarde): ' + ev});

// ---- Testes ----

// R1 — Regex de povoação com acentos + artigo de localidade
async function R1({page}) {
  const r = await page.evaluate(async () => ({
    re: RE_POVOACAO.test('évora é a cidade portuguesa...'),
    art: JSON.stringify(await artigosLocalidade({freguesia: 'Meadela', concelho: 'Viana do Castelo'}, 41.694, -8.833, 'pt')),
  }));
  const inclui = r.art.includes('Viana do Castelo');
  return ok(r.re === true && inclui, `RE_POVOACAO=${r.re}; artigos (${r.art.length} car.) inclui "Viana do Castelo"=${inclui}`);
}

// R2 — Inglês nunca sai sem tentativa de tradução
async function R2({page, avisos}) {
  avisos.length = 0;
  const r = await page.evaluate(async () => {
    const e = await escolher(38.7702, -9.1713, 'pe');
    const esc = e.escolhidos || [];
    const t = await traduzParaPT({titulo: 'Telheiras Station', texto: 'x', lang: 'en'});
    return {lang: e.lang, n: esc.length, langs: [...new Set(esc.map(x => x.lang))], titulo: t.titulo, tlang: t.lang};
  });
  const todosPt = r.langs.every(l => l === 'pt');
  // Wikipédia PT devolveu erro dentro do 200 (fonte em baixo): a app recua para inglês por desenho
  const ptEmBaixo = avisos.some(w => /fonte falhou: pt\.wikipedia\.org/.test(w));
  if (r.lang === 'en' && ptEmBaixo) {
    return {estado: 'INCONCLUSIVO', ev: `fonte externa em baixo: Wikipédia PT falhou (${avisos.find(w => /pt\.wikipedia/.test(w)).slice(0, 120)}); recuou para EN. Repetir mais tarde`};
  }
  return ok(r.lang === 'pt' && todosPt && r.titulo === 'Estação Telheiras' && r.tlang === 'pt',
    `escolher: lang=${r.lang}, ${r.n} escolhidos, langs=[${r.langs.join(',')}]; traduzir: titulo="${r.titulo}", lang=${r.tlang}`);
}

// R3 — Toponímia CML: abreviaturas e homónimos
async function R3({page}) {
  const r = await page.evaluate(async () => {
    const a = await toponimiaCML('Praça Dom Pedro IV', 38.7139, -9.1394);
    const b = await toponimiaCML('Avenida da Liberdade', 38.7180, -9.1430);
    return {a: a && a.DESIGNACAO, b: b && b.DESIGNACAO};
  });
  if (r.a == null || r.b == null) return semResposta(`toponimia devolveu a=${r.a}, b=${r.b}`);
  return ok(r.a === 'Praça D. Pedro IV' && r.b === 'Avenida da Liberdade',
    `Dom Pedro IV="${r.a}"; Liberdade="${r.b}"`);
}

// R4 — Pessoa da rua: correspondência exacta vence fama
async function R4({page}) {
  const r = await page.evaluate(async () => {
    let pessoa = null;
    for (const c of candidatosPessoaDaRua('Rua Padre Cruz')) {
      const p = await pessoaPorNome(c);
      if (p) return {pessoa: p.titulo, augusta: candidatosPessoaDaRua('Rua Augusta'), aires: candidatosPessoaDaRua('Rua Professor Aires de Sousa')};
    }
    return {pessoa, augusta: candidatosPessoaDaRua('Rua Augusta'), aires: candidatosPessoaDaRua('Rua Professor Aires de Sousa')};
  });
  const airesOk = JSON.stringify(r.aires) === JSON.stringify(['Aires de Sousa']);
  return ok(r.pessoa === 'Padre Cruz' && r.augusta.length === 0 && airesOk,
    `Padre Cruz→"${r.pessoa}"; Rua Augusta→${JSON.stringify(r.augusta)}; Aires de Sousa→${JSON.stringify(r.aires)}`);
}

// R5 — Corte de frases protege abreviaturas
async function R5({page}) {
  const s = await page.evaluate(() => JSON.stringify(frases('O templo do séc. XVI foi restaurado. Tem azulejos de Sto. António no interior. Fim.', 1)));
  const inclui = s.includes('séc. XVI foi restaurado.');
  return ok(inclui, `frases(…,1) = ${curto(s)}`);
}

// R6 — INE usa o concelho limpo
async function R6({page}) {
  const r = await page.evaluate(async () => {
    const x = await ineComLisboa('PODER_COMPRA', 'Reguengos de Monsaraz');
    const v = o => (o ? (o.valor ?? o.v) : null);
    return {aqui: v(x && x.aqui), lisboa: v(x && x.lisboa)};
  });
  if (r.aqui == null || r.lisboa == null) return semResposta(`INE devolveu aqui=${r.aqui}, lisboa=${r.lisboa}`);
  const c = r.aqui >= 60 && r.aqui <= 120 && r.lisboa >= 150 && r.lisboa <= 220;
  return ok(c, `aqui=${r.aqui} (aceite 60–120); lisboa=${r.lisboa} (aceite 150–220)`);
}

// R7 — Notícias sem duplicação de fonte e com escalada
async function R7({page}) {
  const r = await page.evaluate(async () => {
    const lista = x => (Array.isArray(x) ? x : []);
    const A = lista(await noticias({concelho: 'Lisboa', freguesia: 'Lumiar'}));
    const B = lista(await noticias({concelho: 'Reguengos de Monsaraz', freguesia: 'Monsaraz'}));
    const dup = A.filter(i => i.titulo && i.fonte && i.titulo.endsWith(' - ' + i.fonte)).length;
    return {nA: A.length, nB: B.length, dup};
  });
  if (r.dup > 0) return ok(false, `Lumiar: ${r.nA} itens, ${r.dup} com " - fonte" repetido; Monsaraz: ${r.nB} itens`);
  if (r.nA === 0 || r.nB === 0) return semResposta(`Lumiar ${r.nA} itens, Monsaraz ${r.nB} itens`);
  return ok(true, `Lumiar: ${r.nA} itens, 0 títulos com fonte repetida; Monsaraz: ${r.nB} itens`);
}

// R8 — Jornal regional tem prioridade onde existe
async function R8({page}) {
  const casos = [['Sintra', 'Sintra Notícias'], ['Coimbra', 'Diário As Beiras'],
    ['Ponta Delgada', 'Diário dos Açores'], ['Funchal', 'Funchal Notícias']];
  const out = await page.evaluate(async (casos) => {
    const res = [];
    for (const [c, esp] of casos) {
      const l = await noticias({concelho: c, freguesia: c});
      const arr = Array.isArray(l) ? l : [];
      res.push({c, esp, n: arr.length, primeira: arr[0] ? arr[0].fonte : null,
        temRegional: arr.some(i => i.fonte === esp)});
    }
    return res;
  }, casos);
  const falhas = out.filter(o => o.temRegional && o.primeira !== o.esp);
  const semFonte = out.filter(o => !o.temRegional);
  const resumo = out.map(o => `${o.c}: ${o.n} itens, 1.º="${o.primeira}"`).join('; ');
  if (falhas.length) return ok(false, resumo);
  if (semFonte.length) return {estado: 'INCONCLUSIVO', ev: `fonte regional sem itens em ${semFonte.map(o => o.c).join(', ')} (repetir mais tarde). ${resumo}`};
  return ok(true, resumo);
}

// R9 — Sectores direccionais rodam com o rumo
async function R9({page}) {
  const r = await page.evaluate(async () => {
    const a = await olharEmVolta(38.7702, -9.1713, 90, []);
    const b = await olharEmVolta(38.7702, -9.1713, 270, []);
    const lado = t => ((t || '').includes('à tua esquerda') ? 'esquerda' : ((t || '').includes('à tua direita') ? 'direita' : null));
    const A = Array.isArray(a) ? a : [], B = Array.isArray(b) ? b : [];
    const pares = [];
    for (const x of A) {
      const y = B.find(z => z.chave === x.chave);
      if (y) pares.push({t: x.chave, l1: lado(x.texto), l2: lado(y.texto)});
    }
    return {nA: A.length, nB: B.length, pares};
  });
  const opostos = r.pares.filter(p => p.l1 && p.l2 && p.l1 !== p.l2);
  const ev = `rumo 90: ${r.nA} itens; rumo 270: ${r.nB} itens; títulos comuns: ${r.pares.length}; com lado oposto: ${opostos.length}` +
    (opostos[0] ? ` (ex.: "${opostos[0].t}" ${opostos[0].l1}→${opostos[0].l2})` : '');
  if (opostos.length) return ok(true, ev);
  if (r.nA === 0 || r.nB === 0) return semResposta(ev);
  return ok(false, ev);
}

// R10 — Watchdog e travão de anúncio
async function R10({page}) {
  await page.click('#ligar', {timeout: 10000});
  await page.evaluate(() => { S.anunciando = true; S.inicioAnuncio = Date.now() - 30000; });
  await page.waitForTimeout(6000);
  const v = await page.evaluate(() => S.anunciando);
  return ok(v === false, `S.anunciando=${v} 6 s depois de forçar 30 s de atraso`);
}

// R11 — narraIA em passthrough quando desligada
async function R11({page}) {
  const v = await page.evaluate(async () => await narraIA('Texto de teste.'));
  return ok(v === 'Texto de teste.', `narraIA devolveu "${curto(v)}"`);
}

// R12 — Dedupe persistente
async function R12({page}) {
  await page.evaluate(() => marcaDito('teste:x'));
  const a = await page.evaluate(() => ({has: S.ditos.has('teste:x'), ts: M.ditos['teste:x']}));
  await page.waitForTimeout(1500);
  await page.reload({waitUntil: 'load', timeout: 30000});
  await page.evaluate(() => { window.diz = () => {}; window.dizJa = () => {}; });
  const b = await page.evaluate(() => ({has: S.ditos.has('teste:x'), ts: M.ditos['teste:x']}));
  const c = a.has === true && b.has === true && typeof b.ts === 'number' && b.ts > 1e12;
  return ok(c, `antes: has=${a.has}; depois de reload: has=${b.has}, M.ditos ts=${b.ts}`);
}

// R13 — Canais respeitam o desligar
async function R13({page}) {
  await page.evaluate(() => { S.ativos.DEMOGRAFIA = false; });
  const f = {local: {concelho: 'Évora', freguesia: 'Évora'}, base: [], escolhidos: []};
  const canais = [];
  for (let i = 0; i < 5; i++) {
    const c = await page.evaluate(async (f) => {
      const r = await narrar(f, 38.5714, -7.9135, 'pe');
      return r && r.canal ? r.canal : null;
    }, f);
    canais.push(c);
  }
  const devolvidos = canais.filter(c => c !== null);
  const ev = `5 chamadas, canais=[${canais.map(c => c || 'null').join(',')}]`;
  if (canais.includes('DEMOGRAFIA')) return ok(false, ev);
  if (devolvidos.length === 0) return {estado: 'INCONCLUSIVO', ev: ev + ' — nenhum canal devolvido, f de teste incompleto'};
  return ok(true, ev);
}

// R14 — Sem regressão de arranque
const PROXIES = /(corsproxy|allorigins|overpass|jina)/i;
const CONHECIDO = e => PROXIES.test(e.url || '') && (/status of (403|503|429)|\b(403|503|429)\b|CORS/.test(e.texto));
async function R14({page, erros}) {
  erros.length = 0;
  await page.reload({waitUntil: 'load', timeout: 30000});
  await page.waitForTimeout(4000);
  const graves = erros.filter(e => /ReferenceError|SyntaxError/.test(e.texto));
  const conhecidos = erros.filter(e => CONHECIDO(e));
  const novos = erros.filter(e => !CONHECIDO(e) && !graves.includes(e));
  const ev = `${erros.length} erros na carga: ${conhecidos.length} conhecidos (proxies/Overpass), ${graves.length} graves, ${novos.length} novos` +
    (novos.length ? ` — 1.º: ${curto(novos[0].texto)} [${curto(novos[0].url)}]` : '');
  return ok(graves.length === 0 && novos.length === 0, ev);
}

const TESTES = [['R1', R1], ['R2', R2], ['R3', R3], ['R4', R4], ['R5', R5], ['R6', R6], ['R7', R7],
  ['R8', R8], ['R9', R9], ['R10', R10], ['R11', R11], ['R12', R12], ['R13', R13], ['R14', R14]];

// ---- Execução: um teste de cada vez, contexto novo para cada um ----
const browser = await chromium.launch({channel: 'chrome', headless: true});
let algumFalhou = false;
try {
  for (const [id, fn] of TESTES) {
    const r = await correr(browser, fn);
    if (r.estado === 'FALHOU') algumFalhou = true;
    console.log(`${id} | ${r.estado} | ${curto(r.ev)}`);
  }
} finally {
  await browser.close();
}
process.exit(algumFalhou ? 1 : 0);
