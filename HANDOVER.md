# HANDOVER — Companheiro de Viagem

Actualizado: 23/12/2026.

## Próximo: base para Leiria, Coimbra, Gaia, Aveiro e Porto (pedido do João, 24/12; janela «Companheiro 3»)
«Enriquecer a App com dados públicos… pesquisa bem, várias fontes locais, para a base de dados ficar já com dados actualizados: notícias, história, economia, factos relevantes. Pesquisa muito bem!»
- Partir do pipeline existente (`base/`, `projecto/PLANO-MARCO1-GEO.md`); hoje só há Lumiar e Benfica. Publicar só com OK do João.

## Pré-viagem melhorada (24/12, **publicada**)
- Segue a estrada (OSRM de carro, FOSSGIS a pé; se falhar, linha recta e avisa); frases de carro já não saem só com a introdução; botão «Ver resumo da viagem» (por concelho: história, ver, comer, com fontes; guarda o último).
- Provas: `base/testes/f2.mjs` 7/7 (serviços simulados), F1 12/12, R sem falhas; Lisboa→Porto ao vivo: 313 km, 50 s, 0 erros.
- Por melhorar: «Ver» ainda traz algumas estações e entradas fracas; o Nominatim dá por vezes a vila em vez do concelho. Publicada com OK do João; falta o teste no telemóvel.

## Marco 1 geo, 2.ª execução (publicado; ler primeiro)
Plano: `projecto/PLANO-MARCO1-GEO.md`. **E1–E8 feitas (23/12), J1/J2/J4 (24/12). Publicado.**
- Base: 77 tiles, 1231 factos (`docs/base/`); a app consulta-a primeiro (`baseAqui`). F1 12/12; R1–R14 sem falhas (só R8/Sintra inconclusivo, fonte externa).
- Auditoria de 100 factos: 1.ª reprovou (gancho), 2.ª passou (98 ok, 2 distorcidos em quarentena). Verificação final Opus: **com ressalvas**, nada bloqueia.
- Corrigido depois do veredicto: «no/na/nas» conforme o nome da via; ordem das facetas passou a nome, gente, história (desvio ao plano T11.4).
- Ressalvas em aberto: (a) estimados 20–25 factos com contexto omitido entre os 1118 não auditados; (b) `M.ditos` ganha ≥4 chaves por facto de rua (limite 2000 enche mais depressa); (c) POI homónimos calam-se uns aos outros; (d) gralhas vindas da fonte.
- Desvios aceites: 384 ruas com historial (plano: 385); `fora_poligono` olha todos os vértices; facetas sem acento; gancho = 1.ª frase do texto.
- `.gitattributes` por criar (bloqueado pelo modo automático; plano §3).
- **J1, J2, J4 decididos e feitos (24/12):** património CML publicado (CC0; 13 de 15 factos, os 2 do Monteiro-Mor/Angeja-Palmela em quarentena, `base/c3/auditoria-patrimonio.json`); 1231 factos; ecrã «Fontes e licenças» (arranque e rodapé, com ligações às licenças); linha «Base: N de M zonas prontas» na pré-viagem. F1 12/12, R sem falhas. J7 fica para a F2.
- Melhorias por fazer: a consulta ao vivo `patrimonioCML` pode repetir o engano do Monteiro-Mor; o ecrã credita a Wikipédia em geral, não cada artigo.
- **Publicado em `main` a 24/12 (OK do João)** e confirmado no ar (77 tiles, 1231 factos, sem erros na consola). Falta o teste no telemóvel no Lumiar (GPS, voz, ecrã bloqueado).
- Depois: teste no telemóvel (GPS, voz, ecrã bloqueado) e passeio no Lumiar.

## Ronda de 23/12/2026 (prevalece sobre o que está abaixo)
- **R7 corrigido**: `parseNoticiasMarkdown` ignora itens cujo título é um URL. Medido em 4 terras: de 200 itens (100 maus) para 100 (0 maus).
- **Bateria R1–R14 no PC**: passa toda, excepto **R8 em Sintra**, inconclusivo (o feed do Sintra Notícias devolve verificação anti-robô, mesmo com `x-no-cache`; a app recorre ao Google News). Coimbra, Funchal e Ponta Delgada passam.
- **Cache de erros corrigida**: `busca()` guardava respostas 200 com um erro lá dentro («too busy» da Wikipédia até 7 dias; 429 do INE via jina até fechar a app). Agora `_erroDentro` trata-as como falha, as já guardadas são limpas no arranque da cache, pedidos iguais em simultâneo juntam-se num só, e um erro guardado pelo r.jina.ai é repetido uma vez com `x-no-cache` (se falhar, pausa de 10 min nesse site). Limites conhecidos: `wikisourceExcerto` e `sipaExcerto` gastam a tentativa mesmo quando o pedido falha; `carregaRadios` não volta a tentar; no pior caso um pedido ao jina demora ~32 s (antes 20 s).
- **Marco 1 geo (C1–C4) perdeu-se** (feito na nuvem, nunca enviado): refazer. O pormenor está em `HANDOVER-SESSAO-LOCAL.md` e `companheiro-planos-recuperados.md`, só no PC, fora do git.

## Estado
- Plano das 6 fases **concluído**, testado e publicado (interesses, passaporte, colecções, estatísticas, rádio/podcast, pré-viagem, Wikisource, Porto/Cascais/Sesimbra).
- Ronda de desempenho feita: cache persistente (`cv-cache`, localStorage, TTL por host), coordenadas arredondadas (`q3`/`q4`), fontes opcionais em paralelo com prazo (`comPrazo`). Execução fria medida ~6 s (**uma só medição**; antes 18–45 s).
- Corrigido Cascais (agora via r.jina.ai). **SIPA partido** (precisa de POST; corsproxy.io exige chave) — sem substituto gratuito.

## Pendente / por verificar
1. Teste em telemóvel real (GPS, voz, ecrã bloqueado) — nunca feito.
2. Repetir a bateria R1–R14 após as alterações de desempenho — não repetida.
3. Documentar no `projecto/historico-fases.md` a ronda de desempenho e a retirada dos proxies mortos.
4. Fontes novas verificadas a 08/10/2026 mas **não integradas**: etimologia de ruas (Overpass `name:etymology:wikidata` + Wikidata), placas/inscrições (Overpass `historic~memorial|plaque`, `inscription`), Commons geosearch, AgendaLX (`/wp-json/agendalx/v1/events`), alertas Carris (`api.carrismetropolitana.pt/v1/alerts`), Open-Meteo (ar/mar), IPMA (UV/sismos), Arquivo.pt (`siteSearch`), Europeana (chave demo), pesquisa web `r.jina.ai/https://html.duckduckgo.com/html/?q=`. Overpass dá 504 com frequência.

## Próximo grande passo: Base de Conhecimento Geo
Ideia do João: base que cresce com o uso, consultada antes da Internet, com backup, pesquisa geo, pré-carregamento antes da viagem, facetas para não repetir. **Primeiro caso: freguesias Lumiar e Benfica (Lisboa)**; Alfama/Baixa só depois e se não forem grandes demais.
Decisões já tomadas:
- Modelos como **editores** de texto recolhido (com fonte citada), nunca como fonte de factos (H2). Ingestão determinística primeiro (OSM, Wikidata, Wikipédia, CML, Commons).
- Empresas: só comércio histórico/marcos. Pessoas: só falecidas/públicas via Wikidata. Guardar fonte e licença por facto.
- Um só utilizador por agora; sem servidor.
- Desenvolvimento numa **janela nova**, depois da avaliação do Opus (arquitectura) e do Haiku (contagens).
Em curso a 24/10: Opus escreve `DESENHO-BASE-CONHECIMENTO.md`; Haiku escreve `saida/contagens_lisboa.md` (pasta `saida/` não vai para o git — copiar para `projecto/dados/` quando pronto).

## Decisões acrescentadas a 24/10 (pipeline de conhecimento)
- Desenho do Opus em `DESENHO-BASE-CONHECIMENTO.md` (lido e aceite; relações OSM Lumiar 6384124 / Benfica 6385130 confirmadas; toponímia CML = dataset aberto **CC0** em dados.gov.pt). Esqueleto do marco 1 = toponímia CML (Lumiar 253, Benfica 182 topónimos), não a Wikipédia (pobre nestas freguesias). A etapa de entrevista (§4.1) e o piloto medível (F1.0) já estão no desenho.
- Entrevista entre modelos: Haiku-entrevista-Haiku só vale como auto-consistência (5 tentativas, ficam as estáveis); concordância entre o mesmo modelo NÃO prova nada. Sonnet valida **contra texto de fonte** (a frase sustenta a afirmação? cita-a), nunca de memória. Opus audita 100 factos por marco. Locais (Ollama) = segunda voz independente, só com OK do João e VRAM livre medida.
- **Primeira tarefa da construção = piloto medível**: ~20 entidades de Lumiar/Benfica com verdade conhecida; comparar Haiku sozinho vs Haiku+Sonnet validador vs consenso entre modelos diferentes; decidir por taxa de acerto.
- Decisões do João ainda abertas (recomendações no desenho): base pública sob ODbL+CC BY-SA; editor do marco 1 = Haiku (~0,60 $); texto web só depois de verificado; exportação manual de `M` com lembrete mensal.
- Contagens do Haiku entregues e guardadas em `projecto/dados/contagens_lisboa.md`: batem com as do Opus (Wikidata Lisboa 2 167 entidades, 899 com artigo PT; OSM wikidata 2 028; Lumiar 46 e Benfica 28 entidades no Wikidata). Diferença só de unidade (5 213 segmentos de via com etimologia vs 911 nomes únicos). Novo facto: **"Lojas com História" NÃO existe como dataset aberto** em dados.gov.pt (0 resultados) — riscar do desenho como candidata. Overpass de Lumiar/Benfica medido depois (admin_level 8): historic 48/46, museus 2/0, culto 10/10, wikidata 49/63 — igual ao desenho.

## Decisões do João (24/10, respondidas)
1. Base **pública** (ODbL + CC BY-SA, ecrã «Fontes»). 2. Locais Ollama **autorizados** com portão de VRAM; Haiku editor do marco 1. 3. Texto web da lista branca **só depois de verificado**. 4. **Backup de M automático**, com pop-up de autorização que diz o que vai ser guardado, e o João dá OK (não exportação manual). Nota técnica: app estática não escreve no OneDrive sozinha; desenho proposto = agendar sozinho (semanal/mensal), mostrar o pop-up «Guardar cópia de segurança? (N ditos, sem localização)» e, no OK, `showSaveFilePicker`/Web Share/download para uma pasta do OneDrive; confirmar com o João o mecanismo exacto antes de implementar (F2).

## Piloto F1.0 FEITO (24/10) — ver `base/piloto/RELATORIO.md`
- Entrevista de memória: hiperlocais → Haiku/Sonnet 0 % de cobertura, Opus 10 %, qwen3:30b inventa (88 % erro confiante). Critério não cumprido → modo «descobrir lacunas»; entrevista nunca cria factos. gemma4/gpt-oss não corridos (VRAM 3,5 GB livres; não alteram a decisão).
- Editor Haiku sobre texto CML: 58/60 ok, 2 distorções, 0 invenções; checks automáticos e Sonnet validador apanharam 0 das 2 distorções; só o Opus as apanhou. Decisão: Haiku editor + checks automáticos + auditoria Opus; sem validador Sonnet. Regra para o brief do editor: preservar ressalvas («pode ser considerado») e não trocar obra adaptada por obra original.
- Feito também: `base/c0_cml_toponimia.py` e `base/bruto/cml/toponimia-{lumiar,benfica}-2026-10-24.json.gz` (253 + 182, bate com o desenho). Pasta `base/` ainda não commitada.

## C0 FEITO (24/10)
`base/bruto/`: cml (toponímia Lumiar 253 / Benfica 182, património 11+12, casas religiosas), osm (Lumiar+Benfica, polígono + elementos: ~1135 em Benfica), wikidata (157 QIDs), wikipedia-pt (133 extractos). Scripts `base/c0_*.py`. Cartão de sessão nova «Marco 1 geo» proposto (task_0e8f7418) para C1→publicar. Falta o geosearch Wikipédia (opcional) e o Commons (só metadados).

## Próximo passo (por ordem)
C0 restante (OSM por Overpass relações 6384124/6385130 a 15 s entre pedidos, património CML camadas 11+12, Wikidata, Wikipédia geosearch) → C1 fusão → C2 Haiku editor (lotes de 10, âncoras = números de frases, checks de `p4_checks.py`) → C3 auditoria Opus de 100 factos → tiles geohash-6 + `baseAqui` no `docs/index.html` → testes F1 em http://127.0.0.1:8124/ → publicar. Depois F2 (escrita de volta + backup com pop-up).

## Como começar a próxima janela
Ler este ficheiro e `DESENHO-BASE-CONHECIMENTO.md`; não ler `projecto/` salvo necessidade. Decidir com o João as "Decisões que só ele pode tomar" do desenho antes de construir.

## Base das cinco cidades (24/12) — feita, NÃO publicada nem commitada
- Porto, Gaia, Coimbra, Aveiro, Leiria em `docs/base/` (`t/` + `c/<slug>.json`): 1391 factos novos auditados; Lisboa igual. Ramo `marco1-geo`.
- Fontes: Wikipédia, Carta de Património do Porto (CC0), INE (CC BY). Sem fonte local aberta nas outras quatro; DGPC sem licença declarada (não usada); sem ruas nesta volta.
- Refazer: `base/c0_ine.py` → `c1_cidade.py` (cache em `base/cidades/cache/`, apaga os lotes) → Haiku com `base/cidades/prompt_editor.md` → `c2_junta --raiz` → `c3_amostra --n 60` → auditoria Opus → `c3_aplica` → `c4_tiles.py --modo final --cidades`.
- Provas: `base/testes/f1|f2|f3.mjs` e `r_bateria.mjs` verdes (R7/R8 inconclusivas por fonte externa).
- A saber: mais factos enchem `M.ditos` (limite 2000) mais depressa.
- Menor, em aberto: um sítio com homónimo noutra terra pode ser contado duas vezes (fonte viva + base); F3 não testa injecção de HTML.
- OK do João para publicar dado a 24/12. O filtro de privacidade recusou o commit/push feito pelo Claude: o João corre o comando.
- Pesquisa manual do João: `base/cidades/pesquisa.json` (8 factos do Porto, porto.pt e JN, «palavras nossas» com ligação, decisão dele de 24/12); o `c4_tiles --cidades` junta-os. Prompts em `PROMPTS-PESQUISA.md`.

## Em curso (24/12): fontes sem licença aberta, «palavras nossas»
- Pedido do João. Plano em notas da sessão (plano-fontes-sem-licenca.md). Património Cultural e cm-coimbra recusam (403): fora. Haiku escreve `base/cidades/pesquisa-{leiria,aveiro,gaia}.json` (brief `base/cidades/prompt_citadas.md`); falta: geocodificar (Nominatim), `python -X utf8 base/pesquisa_copia.py`, auditoria Opus, `c4_tiles --modo final --versao 2026-12-24 --cidades`, provas f1-f3 e R.

- **Feito (24/12):** 83 factos das câmaras de Leiria, Aveiro e Gaia + 8 do Porto na base local; auditoria e verificação do Opus feitas; F1 12/12, F2 9/9, F3 6/6, R1-R14 14/14. Não publicado. Os de Gaia e Aveiro são só de concelho (ficha/resumo), sem pontos no mapa. Ficaram de fora: Património Cultural e cm-coimbra (403), Agromuseu, Igreja da Misericórdia. Risco menor: ids `pesq:` iguais para homónimos do mesmo concelho.

- **Publicado (25/12):** `482d9cc` em `main`; App no ar confirmada (indice 2026-12-24, 12 fontes, 5 fichas de concelho). Os «não publicado» acima ficam sem efeito.

- **25/12:** 4 factos de Gaia trazidos pelo João (PDF da CM Gaia) em `base/cidades/pesquisa-gaia2.json`, aprovados pelo Opus; base 2026-12-25; F1-F3 passam, R 9 PASSOU e 5 INCONCLUSIVO (fontes externas em baixo). `pesquisa_pagina.py` lê PDF (pypdf). Por publicar: comando dado ao João.

- **25/12, Coimbra:** 23 factos de juntas de freguesia, turismo e Pordata em `pesquisa-coimbra.json`, verificados (Opus). Os factos de cm-coimbra.pt do João NÃO entraram (403; esperam o texto das páginas colado por ele). Botão «Fechar» das fontes ficou fixo ao fundo. Por publicar (com os de Gaia).

## 25/12 (tarde): lote Leiria + Porto + Gaia (NÃO publicado)
- Feito: 54 factos por palavras nossas (`base/cidades/pesquisa-{leiria3,porto3,gaia3}.json`); fontes novas em `c4_tiles.py`; F1 12/12, F2 9/9, F3 6/6.
- De fora: fontes que recusam ou não abrem (Infopédia, Britannica, várias 404, Camões, U.Minho), j-f.org (sem https), blogues/wiki/opinião, Marinha Grande (outro concelho; sexto concelho fica por decidir, recomendado não).
- `pesquisa_pagina.py` não carrega `fontTools` (o Windows bloqueia um módulo).
- Opus: 8 correcções aplicadas; depois F1 12/12, F2 9/9, F3 6/6, R 10 passam e 4 sem resposta externa.
- Falta: publicar (só com OK do João; inclui Gaia2 e Coimbra de antes); páginas da câmara de Coimbra se o João colar o texto.

## 25/12 (noite): lote publicado (019400b) e ícone de app
- Publicado e conferido no ar: fichas de Leiria, Porto, Gaia e Coimbra iguais.
- Ícone: `docs/manifest.webmanifest`, `docs/icons/`, 3 linhas no head (sem service worker). F1 12/12; R 9 passam, 5 sem resposta externa. Falta publicar; depois o João instala no Android (Chrome > ⋮ > Adicionar ao ecrã principal > Instalar).
