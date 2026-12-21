/* ==========================================================
   El Observador IA — lógica del cliente (JavaScript vanilla)
   Se comunica exclusivamente con el backend FastAPI existente.
   No contiene ni solicita credenciales: Groq se usa solo en el servidor.
   ========================================================== */
(() => {
  'use strict';

  /* ---------------- Preferencias ---------------- */

  const PREFS_KEY = 'observador:prefs';
  const CONV_KEY = 'observador:conversaciones';
  const DEFAULT_PREFS = { theme: 'system', apiBase: '', demo: 'off', showStats: true };

  const readJSON = (key, fallback) => {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
  };
  const prefs = { ...DEFAULT_PREFS, ...readJSON(PREFS_KEY, {}) };
  const savePrefs = () => localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));

  /* ---------------- Utilidades ---------------- */

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);
  const unesc = (s) => String(s).replace(/&(amp|lt|gt|quot|#39);/g, (m) => ({ '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'" }[m]));
  const icon = (name, cls = '') => `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
  const uid = () => (crypto.randomUUID ? crypto.randomUUID() : `id-${Date.now()}-${Math.random().toString(16).slice(2)}`);
  const norm = (s) => String(s ?? '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

  const safeUrl = (u) => {
    if (!u || typeof u !== 'string') return null;
    try {
      const url = new URL(u);
      return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
    } catch { return null; }
  };

  const pick = (obj, ...keys) => {
    if (!obj || typeof obj !== 'object') return undefined;
    for (const k of keys) if (obj[k] !== undefined && obj[k] !== null && obj[k] !== '') return obj[k];
    return undefined;
  };
  const asList = (data, ...keys) => {
    if (Array.isArray(data)) return data;
    for (const k of keys) if (Array.isArray(data?.[k])) return data[k];
    return [];
  };

  const dateFmt = new Intl.DateTimeFormat('es-ES', { day: 'numeric', month: 'short', year: 'numeric' });
  const dateTimeFmt = new Intl.DateTimeFormat('es-ES', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const toDate = (v) => { if (!v) return null; const d = new Date(v); return isNaN(d) ? null : d; };
  const fmtDate = (v) => { const d = toDate(v); return d ? dateFmt.format(d) : (v ? String(v) : 'Fecha no disponible'); };
  const fmtDateTime = (v) => { const d = toDate(v); return d ? dateTimeFmt.format(d) : ''; };
  const fmtNum = (n) => (typeof n === 'number' ? n.toLocaleString('es-ES') : n);

  const isComposing = (e) => e.isComposing || e.keyCode === 229;

  /* ---------------- Notificaciones ---------------- */

  function toast(message, type = 'ok') {
    const el = document.createElement('div');
    el.className = `toast ${type === 'error' ? 'is-error' : ''}`;
    el.innerHTML = `${icon(type === 'error' ? 'alert' : 'check')}<span>${esc(message)}</span>`;
    $('#toasts').append(el);
    setTimeout(() => el.remove(), 3800);
  }

  /* ---------------- Cliente API ---------------- */

  const API_KEY_STORAGE = 'observador:apikey';
  const readApiKey = () => { try { return sessionStorage.getItem(API_KEY_STORAGE) || ''; } catch { return ''; } };

  class ApiError extends Error {
    constructor(message, status, unavailable) { super(message); this.status = status; this.unavailable = unavailable; }
  }

  async function api(path, { method = 'GET', body, params, timeout = 30000 } = {}) {
    const base = (prefs.apiBase || '').trim().replace(/\/+$/, '');
    const url = new URL(base + path, location.href);
    if (params) {
      for (const [k, v] of Object.entries(params)) if (v !== '' && v !== null && v !== undefined) url.searchParams.set(k, v);
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeout);
    const headers = { Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}) };
    // Incluir clave de API si está disponible (nunca se almacena en localStorage)
    const apiKey = readApiKey();
    if (apiKey && url.origin === location.origin) headers['X-API-Key'] = apiKey;
    // Nunca transferir la clave a otro origen, incluso tras una redirección. 
    let res;
    try {
      res = await fetch(url, {
        method,
        headers,
        body: body ? JSON.stringify(body) : undefined,
        signal: ctrl.signal,
        credentials: 'same-origin',
        redirect: 'error',
      });
    } catch (e) {
      setConnection('offline');
      throw new ApiError(e.name === 'AbortError' ? 'La solicitud ha superado el tiempo de espera.' : 'No se ha podido conectar con el servidor.', 0, true);
    } finally {
      clearTimeout(timer);
    }

    const isJson = (res.headers.get('content-type') || '').includes('json');
    if (!isJson) {
      if (res.ok && method !== 'GET') { setConnection('online'); return null; }
      setConnection('offline');
      throw new ApiError(`El endpoint ${path} no está disponible (${res.status}).`, res.status, true);
    }
    const data = res.status === 204 ? null : await res.json().catch(() => null);
    setConnection('online');
    if (!res.ok) {
      const d = data?.detail;
      const msg = typeof d === 'string' ? d
        : Array.isArray(d) ? d.map((x) => x.msg).join('; ')
          : d && typeof d === 'object' ? d.mensaje || d.error || d.message || JSON.stringify(d)
            : data?.message || data?.error || `Error ${res.status}`;
      throw new ApiError(res.status === 429 ? 'Demasiadas solicitudes. Espera unos segundos e inténtalo de nuevo.' : msg, res.status, false);
    }
    return data;
  }

  /** Intenta la API real; si no está disponible y el modo demo es «auto», devuelve datos simulados. */
  async function load(fetcher, demo) {
    if (prefs.demo === 'on') { markDemo(); return { data: await demo(), demo: true }; }
    try {
      return { data: await fetcher(), demo: false };
    } catch (e) {
      if (e.unavailable && prefs.demo === 'auto' && demo) { markDemo(); return { data: await demo(), demo: true }; }
      throw e;
    }
  }

  function setConnection(state) {
    const el = $('#conn');
    if (prefs.demo === 'on') state = 'offline';
    el.dataset.state = state;
    $('.conn-label', el).textContent = prefs.demo === 'on' ? 'Modo demostración' : state === 'online' ? 'API conectada' : 'API no disponible';
  }
  const markDemo = () => { $('#demo-banner').hidden = false; };
  const clearDemo = () => { $('#demo-banner').hidden = true; };

  /* ---------------- Normalizadores ---------------- */

  function normNews(n, i = 0) {
    const src = pick(n, 'source', 'fuente', 'source_name', 'publisher');
    return {
      id: String(pick(n, 'id', '_id', 'url', 'url_original', 'link') ?? `n-${i}`),
      title: pick(n, 'title', 'titulo', 'headline') || 'Sin título',
      source: (typeof src === 'object' ? pick(src, 'name', 'nombre') : src) || 'Fuente desconocida',
      date: pick(n, 'published_at', 'publishedAt', 'date', 'fecha', 'pubDate', 'created_at', 'fecha_publicacion'),
      summary: pick(n, 'summary', 'resumen', 'description', 'descripcion', 'content') || '',
      url: pick(n, 'url', 'link', 'enlace', 'url_original'),
      category: pick(n, 'category', 'categoria') || '',
      country: pick(n, 'country', 'pais') || '',
      continent: pick(n, 'continent', 'continente', 'region') || '',
      demo: !!n.demo,
    };
  }

  function normSource(s) {
    if (typeof s === 'string') return { title: s, url: null };
    return { title: pick(s, 'title', 'titulo', 'name', 'nombre', 'source', 'url') || 'Fuente', url: safeUrl(pick(s, 'url', 'link')), date: pick(s, 'date', 'fecha', 'published_at') };
  }

  const STATUS = {
    confirmada: { label: 'Confirmada', cls: 'st-confirmada' },
    verificada: { label: 'Verificada', cls: 'st-verificada' },
    parcial: { label: 'Parcialmente verificada', cls: 'st-parcial' },
    noverificada: { label: 'No verificada', cls: 'st-noverificada' },
    falsa: { label: 'Falsa', cls: 'st-falsa' },
  };
  const STATUS_ORDER = ['confirmada', 'verificada', 'parcial', 'noverificada', 'falsa'];

  function mapStatus(raw) {
    const s = norm(raw).replace(/[_-]/g, ' ');
    if (!s) return 'noverificada';
    if (s.includes('confirm')) return 'confirmada';
    if (s.includes('parcial') || s.includes('partial') || s.includes('mixed') || s.includes('mixta')) return 'parcial';
    if (s.includes('no verif') || s.includes('unverif') || s.includes('not verif') || s.includes('sin verif') || s.includes('unknown')) return 'noverificada';
    if (s.includes('fals') || s.includes('fake') || s.includes('bulo')) return 'falsa';
    if (s.includes('verif') || s === 'true' || s.includes('verdader')) return 'verificada';
    return 'noverificada';
  }

  function normVerification(r) {
    // Compatibilidad con backend: afirmaciones anidadas
    const afs = asList(r.afirmaciones || r.afirmations);
    const af = afs.length > 0 ? afs[0] : null;
    const textList = (v) => asList(v).map((x) => (typeof x === 'string' ? x : x));
    const evidence = (v) => asList(v).map((x) => typeof x === 'string' ? { contenido: x } : x);
    const all = (key) => afs.flatMap((claim) => evidence(pick(claim, key)));
    const sources = afs.flatMap((claim) => [...asList(pick(claim, 'fuentes_consultadas', 'sources')).map(normSource), ...asList(claim.urls_consultadas).filter(safeUrl).map(url => ({title: url, url: safeUrl(url)}))]);
    return {
      id: String(pick(r, 'id', '_id') ?? uid()),
      claim: pick(r, 'texto_original', 'claim', 'text', 'texto', 'afirmacion', 'query', 'url') || '',
      status: mapStatus(pick(r, 'clasificacion_global', 'status', 'classification', 'clasificacion', 'verdict', 'veredicto', 'resultado', 'label')
        || (af ? pick(af, 'clasificacion', 'classification', 'status') : '')),
      evidenceFor: afs.length ? all('evidencias_favorables') : evidence(pick(r, 'evidence_for', 'evidencias_a_favor', 'supporting_evidence', 'pros')),
      evidenceAgainst: afs.length ? all('evidencias_contra') : evidence(pick(r, 'evidence_against', 'evidencias_en_contra', 'contradicting_evidence', 'cons')),
      sources: (sources.length ? sources : asList(pick(r, 'sources', 'fuentes', 'fuentes_consultadas')).map(normSource)),
      explanation: pick(r, 'explicacion', 'explanation', 'reasoning', 'analysis', 'analisis')
        || (af ? pick(af, 'justificacion', 'explanation', 'reasoning') : '') || '',
      limitations: textList(pick(r, 'limitaciones', 'limitations')),
      date: pick(r, 'fecha_verificacion', 'checked_at', 'created_at', 'date', 'fecha', 'timestamp'),
      demo: !!r.demo,
    };
  }

  function normAuthor(a, i) {
    if (typeof a === 'string') return { id: `a-${i}`, name: a, kind: 'filosofo', tags: [] };
    const works = pick(a, 'works', 'obras');
    const topics = pick(a, 'topics', 'temas', 'tags');
    return {
      id: String(pick(a, 'id', 'slug', 'name') ?? `a-${i}`),
      name: pick(a, 'name', 'nombre', 'author', 'autor') || 'Autor',
      dates: pick(a, 'dates', 'fechas', 'lifespan', 'era', 'epoca') || '',
      school: pick(a, 'school', 'escuela', 'corriente') || '',
      summary: pick(a, 'summary', 'resumen', 'bio', 'description', 'descripcion') || '',
      works: Array.isArray(works) ? works.join(' · ') : works || '',
      tags: Array.isArray(topics) ? topics : topics ? String(topics).split(',').map((t) => t.trim()) : [],
      quote: pick(a, 'quote', 'cita') || '',
      kind: 'filosofo',
    };
  }

  const nameOf = (x) => (typeof x === 'string' ? x : pick(x, 'name', 'nombre', 'title', 'label', 'slug') || '');

  /* ---------------- Datos simulados (solo vista previa) ---------------- */

  const hoursAgo = (h) => new Date(Date.now() - h * 3600e3).toISOString();
  const DEMO_NEWS = [
    { title: 'Ministros de la UE debaten un nuevo marco común de seguridad energética', summary: 'Los Veintisiete estudian mecanismos de compra conjunta y reservas estratégicas ante la volatilidad de los mercados internacionales del gas.', category: 'Geopolítica', continent: 'Europa', country: 'Bélgica', date: hoursAgo(1) },
    { title: 'Reunión regional en el Sudeste Asiático sobre rutas marítimas y libertad de navegación', summary: 'Los participantes abordan la gestión de incidentes en aguas disputadas y la cooperación en guardacostas.', category: 'Relaciones internacionales', continent: 'Asia', country: 'Indonesia', date: hoursAgo(3) },
    { title: 'La Unión Africana presenta una hoja de ruta para la integración comercial continental', summary: 'El plan propone armonizar aranceles y facilitar corredores logísticos entre las principales economías del continente.', category: 'Economía', continent: 'África', country: 'Etiopía', date: hoursAgo(5) },
    { title: 'Elecciones legislativas en un país andino reconfiguran el mapa político regional', summary: 'Analistas señalan el impacto en los acuerdos de integración y en la política exterior hacia los socios vecinos.', category: 'Política', continent: 'América', country: 'Perú', date: hoursAgo(8) },
    { title: 'Negociaciones multilaterales sobre el agua en una cuenca fluvial transfronteriza', summary: 'Los países ribereños buscan un acuerdo técnico sobre caudales y gestión de presas en periodos de sequía.', category: 'Geopolítica', continent: 'Oriente Medio', country: 'Irak', date: hoursAgo(12) },
    { title: 'Foro del Pacífico debate la cooperación climática y la seguridad de los Estados insulares', summary: 'Los pequeños Estados insulares reclaman financiación para la adaptación y mayor peso en los foros internacionales.', category: 'Clima', continent: 'Oceanía', country: 'Fiyi', date: hoursAgo(20) },
    { title: 'Hallazgo arqueológico arroja nueva luz sobre las rutas comerciales del Mediterráneo antiguo', summary: 'Un pecio documentado frente a la costa permite reconstruir intercambios entre puertos fenicios y griegos.', category: 'Historia', continent: 'Europa', country: 'Grecia', date: hoursAgo(30) },
    { title: 'Organismos multilaterales revisan sus previsiones de crecimiento global', summary: 'Las nuevas estimaciones reflejan tensiones comerciales y la evolución de los tipos de interés en las grandes economías.', category: 'Economía', continent: 'América', country: 'Estados Unidos', date: hoursAgo(50) },
    { title: 'Diálogo diplomático en Asia Central sobre corredores de transporte euroasiáticos', summary: 'Los gobiernos de la región exploran alternativas logísticas que reduzcan la dependencia de rutas tradicionales.', category: 'Relaciones internacionales', continent: 'Asia', country: 'Kazajistán', date: hoursAgo(80) },
  ].map((n, i) => ({ ...n, id: `demo-${i}`, source: 'Fuente simulada', url: null, demo: true }));

  const DEMO_CATEGORIES = ['Geopolítica', 'Relaciones internacionales', 'Economía', 'Política', 'Clima', 'Historia'];

  const demoStore = {
    saved: [
      { id: 'demo-s1', type: 'reflexion', title: 'Séneca sobre el tiempo', content: 'No es que tengamos poco tiempo, sino que perdemos mucho.', created_at: hoursAgo(26), demo: true },
    ],
    alerts: [
      { id: 'demo-a1', type: 'region', value: 'Oriente Medio', created_at: hoursAgo(72), demo: true },
    ],
    verifications: [],
  };

  /* ---------------- Biblioteca editorial local ---------------- */

  const PHILOSOPHERS = [
    { id: 'marco-aurelio', name: 'Marco Aurelio', dates: '121 – 180', school: 'Estoicismo', works: 'Meditaciones', summary: 'Emperador romano y filósofo estoico. Sus notas personales reflexionan sobre el deber, la impermanencia y el gobierno de uno mismo.', tags: ['Ética', 'Poder', 'Deber'], quote: 'Lo que no es útil para el enjambre, tampoco lo es para la abeja.' },
    { id: 'seneca', name: 'Séneca', dates: 'c. 4 a. C. – 65', school: 'Estoicismo', works: 'Cartas a Lucilio · Sobre la brevedad de la vida', summary: 'Filósofo, dramaturgo y consejero de Nerón. Escribió sobre el uso del tiempo, la serenidad y la virtud en medio de la vida pública.', tags: ['Ética', 'Tiempo', 'Política'], quote: 'No es que tengamos poco tiempo, sino que perdemos mucho.' },
    { id: 'aristoteles', name: 'Aristóteles', dates: '384 – 322 a. C.', school: 'Escuela peripatética', works: 'Política · Ética a Nicómaco', summary: 'Discípulo de Platón y maestro de Alejandro Magno. Sistematizó la lógica y analizó las formas de gobierno de las ciudades griegas.', tags: ['Política', 'Ética', 'Lógica'], quote: 'El ser humano es por naturaleza un animal político.' },
    { id: 'platon', name: 'Platón', dates: 'c. 427 – 347 a. C.', school: 'Platonismo', works: 'La República · Apología de Sócrates', summary: 'Fundador de la Academia de Atenas. Su teoría de las Ideas y su reflexión sobre la justicia marcaron la filosofía occidental.', tags: ['Justicia', 'Metafísica', 'Política'], quote: 'El precio de desentenderse de la política es ser gobernado por los peores.' },
    { id: 'kant', name: 'Immanuel Kant', dates: '1724 – 1804', school: 'Ilustración · Idealismo trascendental', works: 'Crítica de la razón pura · Sobre la paz perpetua', summary: 'Pensador central de la Ilustración. Su proyecto de paz perpetua anticipa ideas del derecho internacional y la cooperación entre Estados.', tags: ['Ética', 'Paz', 'Derecho internacional'], quote: 'Ten el valor de servirte de tu propio entendimiento.' },
    { id: 'maquiavelo', name: 'Nicolás Maquiavelo', dates: '1469 – 1527', school: 'Realismo político · Renacimiento', works: 'El príncipe · Discursos sobre la primera década de Tito Livio', summary: 'Diplomático florentino. Separó el análisis del poder de la moral tradicional y fundó el pensamiento político moderno.', tags: ['Poder', 'Política', 'Estado'], quote: 'Quien no se preocupa por el futuro pronto tendrá que lamentarse por el presente.' },
    { id: 'spinoza', name: 'Baruch Spinoza', dates: '1632 – 1677', school: 'Racionalismo', works: 'Ética · Tratado teológico-político', summary: 'Filósofo neerlandés de origen sefardí. Defendió la libertad de pensamiento y una concepción racional de la naturaleza y de Dios.', tags: ['Libertad', 'Metafísica', 'Política'], quote: 'No reír, no llorar, ni detestar, sino comprender.' },
  ].map((p) => ({ ...p, kind: 'filosofo' }));

  const HISTORY = [
    { id: 'tucidides', kind: 'personaje', era: 'Antigüedad', name: 'Tucídides', dates: 'c. 460 – 400 a. C.', summary: 'Historiador ateniense de la Guerra del Peloponeso. Su análisis del poder y el miedo inspira la teoría realista de las relaciones internacionales.', tags: ['Guerra', 'Poder', 'Historiografía'] },
    { id: 'peloponeso', kind: 'acontecimiento', era: 'Antigüedad', name: 'Guerra del Peloponeso', dates: '431 – 404 a. C.', summary: 'Conflicto entre Atenas y Esparta que transformó el mundo griego y se estudia como arquetipo de rivalidad entre potencias.', tags: ['Guerra', 'Hegemonía'] },
    { id: 'alejandro', kind: 'personaje', era: 'Antigüedad', name: 'Alejandro Magno', dates: '356 – 323 a. C.', summary: 'Rey de Macedonia que construyó uno de los mayores imperios de la Antigüedad y difundió la cultura helenística.', tags: ['Imperio', 'Guerra', 'Cultura'] },
    { id: 'tordesillas', kind: 'acontecimiento', era: 'Edad Moderna', name: 'Tratado de Tordesillas', dates: '1494', summary: 'Acuerdo entre Castilla y Portugal para repartir las zonas de navegación y conquista del Atlántico.', tags: ['Diplomacia', 'Imperio'] },
    { id: 'westfalia', kind: 'acontecimiento', era: 'Edad Moderna', name: 'Paz de Westfalia', dates: '1648', summary: 'Tratados que pusieron fin a la Guerra de los Treinta Años. Se asocian al nacimiento del sistema moderno de Estados soberanos.', tags: ['Soberanía', 'Diplomacia', 'Paz'] },
    { id: 'revolucion-francesa', kind: 'acontecimiento', era: 'Edad Contemporánea', name: 'Revolución francesa', dates: '1789 – 1799', summary: 'Proceso revolucionario que derribó el Antiguo Régimen y difundió los principios de ciudadanía y soberanía nacional.', tags: ['Revolución', 'Derechos', 'Estado'] },
    { id: 'viena', kind: 'acontecimiento', era: 'Edad Contemporánea', name: 'Congreso de Viena', dates: '1814 – 1815', summary: 'Conferencia que reorganizó Europa tras Napoleón y estableció el «concierto europeo» basado en el equilibrio de poder.', tags: ['Diplomacia', 'Equilibrio de poder'] },
    { id: 'bolivar', kind: 'personaje', era: 'Edad Contemporánea', name: 'Simón Bolívar', dates: '1783 – 1830', summary: 'Líder de la independencia de varias naciones sudamericanas y promotor de la unidad continental.', tags: ['Independencia', 'América', 'Revolución'] },
    { id: 'muro-berlin', kind: 'acontecimiento', era: 'Edad Contemporánea', name: 'Caída del Muro de Berlín', dates: '1989', summary: 'Símbolo del fin de la Guerra Fría y punto de partida de la reunificación alemana y de un nuevo orden internacional.', tags: ['Guerra Fría', 'Europa'] },
  ];

  /* ---------------- Registro de objetos para acciones delegadas ---------------- */

  const registry = new Map();
  const reg = (obj) => { const k = `r${registry.size + 1}`; registry.set(k, obj); return k; };

  /* ---------------- Plantillas compartidas ---------------- */

  const skeletonCards = (n = 4) => `<div class="news-grid">${Array.from({ length: n }, () => `
    <div class="card skel-card" aria-hidden="true">
      <div class="skeleton skel-line" style="width:30%"></div>
      <div class="skeleton skel-line" style="height:20px;width:90%"></div>
      <div class="skeleton skel-line" style="width:100%"></div>
      <div class="skeleton skel-line" style="width:70%"></div>
    </div>`).join('')}</div><span class="sr-only" role="status">Cargando…</span>`;

  const stateBlock = (iconName, title, text, action = '') => `
    <div class="state"><span>${icon(iconName)}</span><h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;

  const errorBlock = (err, retryId) => `
    <div class="state is-error" role="alert"><span>${icon('alert')}</span><h3>No se ha podido cargar</h3><p>${esc(err?.message || 'Error desconocido.')}</p>
    ${retryId ? `<button class="btn btn-outline btn-sm" data-retry="${retryId}">${icon('refresh')}Reintentar</button>` : ''}</div>`;

  function newsCard(n, i = 0, featured = false) {
    const url = safeUrl(n.url);
    const key = reg(n);
    return `
      <article class="news-card ${featured ? 'featured' : ''}" style="--i:${i}">
        <div class="news-meta">
          ${n.category ? `<span class="tag">${esc(n.category)}</span>` : ''}
          ${n.country || n.continent ? `<span class="dot" aria-hidden="true"></span><span>${esc([n.country, n.continent].filter(Boolean).join(', '))}</span>` : ''}
          ${n.demo ? '<span class="badge-demo">Simulado</span>' : ''}
        </div>
        <h3 class="news-title">${esc(n.title)}</h3>
        ${n.summary ? `<p class="news-summary">${esc(n.summary)}</p>` : ''}
        <footer class="news-foot">
          <div class="news-source"><strong>${esc(n.source)}</strong><time ${toDate(n.date) ? `datetime="${toDate(n.date).toISOString()}"` : ''}>${esc(fmtDate(n.date))}</time></div>
          <div class="news-actions">
            ${url
              ? `<a class="link-original" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Enlace original ${icon('external')}<span class="sr-only">(se abre en una pestaña nueva)</span></a>`
              : `<span class="link-disabled">${n.demo ? 'Sin enlace (simulado)' : 'Sin enlace'}</span>`}
            <button class="btn-icon" data-action="save-news" data-key="${key}" aria-label="Guardar noticia" title="Guardar">${icon('bookmark')}</button>
            <button class="btn-icon" data-action="ask-news" data-key="${key}" aria-label="Analizar con el asistente" title="Analizar con IA">${icon('message')}</button>
          </div>
        </footer>
      </article>`;
  }

  function pageHead(kicker, title, lead, extra = '') {
    return `<header class="page-head"><div><span class="kicker">${esc(kicker)}</span><h1>${esc(title)}</h1>${lead ? `<p class="lead">${esc(lead)}</p>` : ''}</div>${extra}</header>`;
  }

  /* ---------------- Noticias: carga y filtros ---------------- */

  const CONTINENTS = ['África', 'América', 'Asia', 'Europa', 'Oriente Medio', 'Oceanía'];
  const DATE_RANGES = [
    { v: '', l: 'Cualquier fecha' }, { v: '1', l: 'Últimas 24 horas' }, { v: '7', l: 'Últimos 7 días' }, { v: '30', l: 'Últimos 30 días' },
  ];

  let categoriesCache = null;
  async function getCategories() {
    if (categoriesCache) return categoriesCache;
    const { data } = await load(() => api('/news/categories'), async () => DEMO_CATEGORIES).catch(() => ({ data: DEMO_CATEGORIES }));
    categoriesCache = asList(data, 'categories', 'categorias', 'items').map(nameOf).filter(Boolean);
    return categoriesCache;
  }

  function filterLocal(list, f) {
    const since = f.days ? Date.now() - Number(f.days) * 86400e3 : 0;
    return list.filter((n) =>
      (!f.q || norm(`${n.title} ${n.summary}`).includes(norm(f.q))) &&
      (!f.continent || norm(n.continent) === norm(f.continent)) &&
      (!f.country || norm(n.country).includes(norm(f.country))) &&
      (!f.category || norm(n.category) === norm(f.category)) &&
      (!since || (toDate(n.date)?.getTime() ?? 0) >= since));
  }

  async function fetchNews(f = {}) {
    const hasFilters = Object.values(f).some(Boolean);
    const params = {};
    if (f.category) params.topic = f.category;
    if (f.continent) params.region = f.continent;
    if (f.country) params.region = f.country;
    if (f.q || f.country || f.continent || f.days || f.category) {
      // Consultar motor web cuando se solicitan filtros geográficos o temporales.
      const { data, demo } = await load(
        () => api('/news/search', { params: { q: [f.q, f.country || f.continent, f.category].filter(Boolean).join(' ').slice(0, 100) || 'Noticias internacionales', region: f.country || f.continent, time_window: ({'1':'last_24_hours','7':'last_7_days','30':'last_month'})[f.days] || 'any' } }),
        async () => filterLocal(DEMO_NEWS, f),
      );
      const list = asList(data, 'news', 'articles', 'results', 'items', 'noticias').map(normNews);
      return { list: demo ? list.map((n) => ({ ...n, demo: true })) : list, demo, coverage: data?.limitaciones || [] };
    }
    const { data, demo } = await load(
      () => hasFilters
        ? api('/news/live', { params })
        : api('/news/live'),
      async () => filterLocal(DEMO_NEWS, f),
    );
    const list = asList(data, 'news', 'articles', 'results', 'items', 'noticias').map(normNews);
    return { list: demo ? list.map((n) => ({ ...n, demo: true })) : list, demo, coverage: data?.limitaciones || [] };
  }

  function filtersForm(categories, f = {}, { hideCategory = false, withQuery = false } = {}) {
    const opt = (v, l, sel) => `<option value="${esc(v)}" ${sel === v ? 'selected' : ''}>${esc(l)}</option>`;
    return `
      <form class="card filters" id="news-filters" role="search" aria-label="Filtrar noticias">
        ${withQuery ? `<div class="field" style="grid-column:1/-1"><label for="f-q">Palabras clave</label>
          <input class="input" id="f-q" name="q" type="search" placeholder="Ej.: OTAN, aranceles, elecciones…" value="${esc(f.q || '')}" /></div>` : ''}
        <div class="field"><label for="f-continent">Continente</label>
          <select class="select" id="f-continent" name="continent">${opt('', 'Todos', f.continent || '')}${CONTINENTS.map((c) => opt(c, c, f.continent)).join('')}</select></div>
        <div class="field"><label for="f-country">País</label>
          <input class="input" id="f-country" name="country" placeholder="Cualquier país" value="${esc(f.country || '')}" autocomplete="country-name" /></div>
        ${hideCategory ? '' : `<div class="field"><label for="f-category">Categoría</label>
          <select class="select" id="f-category" name="category">${opt('', 'Todas', f.category || '')}${categories.map((c) => opt(c, c, f.category)).join('')}</select></div>`}
        <div class="field"><label for="f-days">Fecha</label>
          <select class="select" id="f-days" name="days">${DATE_RANGES.map((d) => opt(d.v, d.l, f.days || '')).join('')}</select></div>
        <div class="filters-actions">
          <button class="btn btn-primary" type="submit">${icon('search')}Filtrar</button>
          <button class="btn btn-ghost" type="reset">Limpiar</button>
        </div>
      </form>`;
  }

  function bindFilters(root, onChange, fixed = {}) {
    const form = $('#news-filters', root);
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      onChange({ ...Object.fromEntries(new FormData(form)), ...fixed });
    });
    form.addEventListener('reset', () => setTimeout(() => onChange({ ...fixed }), 0));
  }

  async function renderNewsInto(container, f, { featuredFirst = false } = {}) {
    container.innerHTML = skeletonCards(4);
    try {
      const { list, coverage } = await fetchNews(f);
      if (!list.length) {
        container.innerHTML = stateBlock('search', 'Sin resultados', 'No se recuperaron noticias con esos filtros. Esto no demuestra que no existan. ' + (coverage || []).join(' '));
        return list;
      }
      container.innerHTML = `<div class="news-grid">${list.map((n, i) => newsCard(n, i, featuredFirst && i === 0)).join('')}</div>`;
      return list;
    } catch (err) {
      const retry = reg(() => renderNewsInto(container, f, { featuredFirst }));
      container.innerHTML = errorBlock(err, retry);
      return [];
    }
  }

  /* ---------------- Vista: Inicio ---------------- */

  const SUGGESTIONS = [
    '¿Cuáles son las claves geopolíticas de la semana?',
    'Explica la Paz de Westfalia y su legado en el orden internacional',
    '¿Qué diría Maquiavelo sobre la política exterior actual?',
  ];

  async function viewHome(view) {
    const today = new Intl.DateTimeFormat('es-ES', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());
    view.innerHTML = `
      <section class="masthead" aria-labelledby="mast-title">
        <div class="masthead-meta"><span>${esc(today)}</span><span>Edición internacional</span><span>Por José Gabriel Berríos Guerrero</span></div>
        <h1 id="mast-title">El Observador <em>IA</em></h1>
        <p class="tagline">Noticias internacionales, geopolítica, historia y filosofía, analizadas con rigor.</p>
      </section>

      <section class="ticker" aria-label="Titulares internacionales">
        <span class="ticker-label"><span class="live" aria-hidden="true"></span>Última hora</span>
        <div class="ticker-viewport" id="ticker"><span class="ticker-empty">Cargando titulares…</span></div>
      </section>

      <div class="home-grid">
        <section aria-labelledby="home-news">
          <div class="section-title"><h2 id="home-news">Actualidad internacional</h2><a class="btn btn-ghost btn-sm" href="#noticias">Ver todas ${icon('arrow')}</a></div>
          <div id="home-filters"></div>
          <div id="home-news-list"></div>
        </section>

        <aside class="home-aside" aria-label="Accesos rápidos">
          <section class="card ask-card" aria-labelledby="ask-title">
            <span class="kicker">Asistente IA</span>
            <h2 id="ask-title">Pregunta al Observador</h2>
            <form class="ask-form" id="ask-form">
              <label for="ask-input" class="sr-only">Tu pregunta</label>
              <input class="input" id="ask-input" placeholder="Escribe tu pregunta…" autocomplete="off" />
              <button class="btn" type="submit" aria-label="Enviar pregunta">${icon('send')}</button>
            </form>
            <div class="ask-suggest">${SUGGESTIONS.map((s) => `<button type="button" data-action="prompt" data-prompt="${esc(s)}">${icon('arrow')}${esc(s)}</button>`).join('')}</div>
          </section>

          <figure class="card quote-card" id="home-quote" aria-live="polite">
            ${icon('quote', 'icon-quote')}
            <div class="skeleton skel-line" style="height:18px;margin:14px 0 8px"></div>
            <div class="skeleton skel-line" style="width:60%"></div>
          </figure>

          <section class="card mini-card">
            <span class="kicker">Verificación</span>
            <h3>¿Has leído algo dudoso?</h3>
            <p class="muted small">Envía un texto, una afirmación o una URL y revisa las evidencias a favor y en contra.</p>
            <a class="btn btn-outline btn-sm" href="#verificacion" style="align-self:flex-start">${icon('shield')}Verificar una noticia</a>
          </section>
        </aside>
      </div>`;

    $('#ask-form', view).addEventListener('submit', (e) => {
      e.preventDefault();
      const v = $('#ask-input', view).value.trim();
      if (v) goToChat(v);
    });

    renderQuote($('#home-quote', view), 'card');

    const list = $('#home-news-list', view);
    const categories = await getCategories();
    $('#home-filters', view).innerHTML = filtersForm(categories);
    bindFilters(view, (f) => renderNewsInto(list, f, { featuredFirst: true }));
    const items = await renderNewsInto(list, {}, { featuredFirst: true });
    renderTicker($('#ticker', view), items);
  }

  function renderTicker(el, items) {
    if (!items.length) { el.innerHTML = '<span class="ticker-empty">No hay titulares disponibles en este momento.</span>'; return; }
    const one = items.slice(0, 12).map((n) => {
      const url = safeUrl(n.url);
      const inner = `<span class="src">${esc(n.demo ? 'Simulado' : n.source)}</span>${esc(n.title)}`;
      return url ? `<a class="ticker-item" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${inner}</a>` : `<span class="ticker-item">${inner}</span>`;
    }).join('');
    el.innerHTML = `<div class="ticker-track" style="--ticker-dur:${Math.max(30, items.length * 7)}s">${one}<span aria-hidden="true" style="display:contents">${one.replace(/<a /g, '<a tabindex="-1" ')}</span></div>`;
  }

  async function renderQuote(el, variant) {
    try {
      const { data, demo } = await load(() => api('/philosophy/quote'), async () => ({ citas: [{ autor: 'Séneca', cita: 'No es que tengamos poco tiempo, sino que perdemos mucho.', obra: 'Sobre la brevedad de la vida' }] }));
      // Backend devuelve { total, citas: [{cita, autor, obra, ...}] }
      const citaObj = asList(data?.citas || data?.quotes)[0] || data;
      const q = pick(citaObj, 'cita', 'Cita/Paráfrasis', 'quote', 'text', 'texto', 'content') || '';
      const author = pick(citaObj, 'autor', 'author', 'name') || 'Anónimo';
      const work = pick(citaObj, 'obra', 'work', 'source', 'book') || '';
      if (!q) throw new Error('Sin cita');
      const ask = `<button class="btn btn-outline btn-sm" data-action="prompt" data-prompt="${esc(`Analiza esta cita de ${author} y su vigencia hoy: «${q}»`)}">${icon('message')}Reflexionar con la IA</button>`;
      el.innerHTML = variant === 'hero'
        ? `<span class="kicker">Cita del día ${demo ? '<span class="badge-demo">Simulado</span>' : ''}</span><blockquote>«${esc(q)}»</blockquote><figcaption><strong>${esc(author)}</strong>${work ? ` · <em>${esc(work)}</em>` : ''}</figcaption>${ask}`
        : `${icon('quote', 'icon-quote')}<span class="kicker" style="display:block;margin-top:8px">Cita del día ${demo ? '<span class="badge-demo">Simulado</span>' : ''}</span><blockquote>«${esc(q)}»</blockquote><figcaption><strong>${esc(author)}</strong>${work ? ` · <em>${esc(work)}</em>` : ''}</figcaption>`;
    } catch {
      el.innerHTML = `${variant === 'hero' ? '' : icon('quote', 'icon-quote')}<p class="muted small">No se ha podido cargar la cita del día.</p>`;
    }
  }

  /* ---------------- Vista: Noticias ---------------- */

  async function viewNews(view) {
    view.innerHTML = `${pageHead('Redacción', 'Noticias internacionales', 'Busca y filtra la actualidad mundial por continente, país, categoría y fecha. Cada noticia enlaza a su fuente original.')}
      <div id="filters"></div><div id="list"></div>`;
    const categories = await getCategories();
    $('#filters', view).innerHTML = filtersForm(categories, {}, { withQuery: true });
    const list = $('#list', view);
    bindFilters(view, (f) => renderNewsInto(list, f));
    renderNewsInto(list, {});
  }

  /* ---------------- Vista: Geopolítica ---------------- */

  const GEO_PROMPTS = [
    { t: 'Equilibrio de poder', p: 'Analiza el equilibrio de poder actual entre las grandes potencias desde la teoría realista.' },
    { t: 'Rutas y estrechos', p: '¿Qué estrechos marítimos son estratégicos hoy y qué riesgos geopolíticos concentran?' },
    { t: 'Orden multilateral', p: '¿Cómo están evolucionando las instituciones multilaterales y qué retos afrontan?' },
    { t: 'Energía y recursos', p: 'Explica la relación entre seguridad energética y política exterior en la actualidad.' },
  ];

  async function viewGeo(view) {
    view.innerHTML = `${pageHead('Análisis', 'Geopolítica', 'Tensiones, alianzas y equilibrios de poder. Noticias de la categoría de geopolítica y relaciones internacionales.')}
      <section aria-labelledby="geo-q" style="margin-bottom:28px">
        <div class="section-title"><h2 id="geo-q">Preguntas de análisis</h2></div>
        <div class="lib-grid">${GEO_PROMPTS.map((g, i) => `
          <article class="lib-card" style="--i:${i}"><span class="kicker">Tema</span><h3>${esc(g.t)}</h3><p class="summary">${esc(g.p)}</p>
          <button class="btn btn-outline btn-sm" data-action="prompt" data-prompt="${esc(g.p)}">${icon('message')}Analizar con la IA</button></article>`).join('')}
        </div>
      </section>
      <div class="section-title"><h2>Noticias geopolíticas</h2></div>
      <div id="filters"></div><div id="list"></div>`;
    const fixed = { category: 'Geopolítica' };
    $('#filters', view).innerHTML = filtersForm([], {}, { hideCategory: true });
    const list = $('#list', view);
    bindFilters(view, (f) => renderNewsInto(list, f), fixed);
    renderNewsInto(list, fixed);
  }

  /* ---------------- Vista: Biblioteca (Historia / Filosofía) ---------------- */

  function libCard(item, i) {
    const prompt = item.kind === 'filosofo'
      ? `Profundiza en el pensamiento de ${item.name} y su relevancia para entender el mundo actual.`
      : `Explícame en profundidad: ${item.name}${item.dates ? ` (${item.dates})` : ''}. Contexto, causas, consecuencias y lecciones para hoy.`;
    const kindLabel = item.kind === 'filosofo' ? item.school : `${item.kind === 'personaje' ? 'Personaje' : 'Acontecimiento'} · ${item.era}`;
    return `
      <article class="lib-card" style="--i:${i}">
        <span class="lib-initial" aria-hidden="true">${esc(item.name.replace(/^(Immanuel|Nicolás|Baruch|Simón)\s/, '').charAt(0))}</span>
        ${kindLabel ? `<span class="kicker">${esc(kindLabel)}</span>` : ''}
        <h3>${esc(item.name)}</h3>
        ${item.dates ? `<span class="lib-dates">${esc(item.dates)}</span>` : ''}
        ${item.summary ? `<p class="summary">${esc(item.summary)}</p>` : ''}
        ${item.works ? `<p class="works">${esc(item.works)}</p>` : ''}
        ${item.quote ? `<p class="lib-quote">«${esc(item.quote)}»</p>` : ''}
        ${item.tags?.length ? `<div class="lib-tags">${item.tags.map((t) => `<span>${esc(t)}</span>`).join('')}</div>` : ''}
        <button class="btn btn-outline btn-sm" data-action="prompt" data-prompt="${esc(prompt)}">${icon('message')}Profundizar con la IA</button>
      </article>`;
  }

  function mountLibrary(view, { items, groups, placeholder }) {
    const state = { q: '', filters: Object.fromEntries(groups.map((g) => [g.key, ''])) };
    const tools = `
      <div class="library-tools">
        <div class="search-box" role="search">${icon('search')}<label for="lib-q" class="sr-only">Buscar</label>
          <input class="input" id="lib-q" type="search" placeholder="${esc(placeholder)}" autocomplete="off" /></div>
        ${groups.map((g) => `
          <div class="filter-row" role="group" aria-label="${esc(g.label)}"><span class="label">${esc(g.label)}</span>
            <div class="chips">
              <button class="chip" aria-pressed="true" data-group="${g.key}" data-value="">Todos</button>
              ${g.values.map((v) => `<button class="chip" aria-pressed="false" data-group="${g.key}" data-value="${esc(v)}">${esc(v)}</button>`).join('')}
            </div></div>`).join('')}
      </div>
      <div id="lib-results" aria-live="polite"></div>`;
    $('#lib-mount', view).innerHTML = tools;

    const results = $('#lib-results', view);
    const draw = () => {
      const q = norm(state.q);
      const list = items.filter((it) =>
        (!q || norm(`${it.name} ${it.summary} ${it.school || ''} ${(it.tags || []).join(' ')} ${it.works || ''}`).includes(q)) &&
        groups.every((g) => !state.filters[g.key] || g.match(it, state.filters[g.key])));
      results.innerHTML = list.length
        ? `<div class="lib-grid">${list.map(libCard).join('')}</div>`
        : stateBlock('search', 'Sin resultados', 'No hay fichas que coincidan con tu búsqueda. Puedes preguntar directamente al asistente.',
          state.q ? `<button class="btn btn-primary btn-sm" data-action="prompt" data-prompt="${esc(`Háblame de ${state.q}`)}">${icon('message')}Preguntar por «${esc(state.q)}»</button>` : '');
    };

    $('#lib-q', view).addEventListener('input', (e) => { state.q = e.target.value; draw(); });
    $$('.chip[data-group]', view).forEach((chip) => chip.addEventListener('click', () => {
      const g = chip.dataset.group;
      state.filters[g] = chip.dataset.value;
      $$(`.chip[data-group="${g}"]`, view).forEach((c) => c.setAttribute('aria-pressed', String(c === chip)));
      draw();
    }));
    draw();
  }

  function viewHistory(view) {
    view.innerHTML = `${pageHead('Biblioteca', 'Historia', 'Personajes y acontecimientos que ayudan a entender las relaciones internacionales de hoy.')}
      <div id="lib-mount"></div>`;
    const tags = [...new Set(HISTORY.flatMap((h) => h.tags))].slice(0, 8);
    mountLibrary(view, {
      items: HISTORY,
      placeholder: 'Busca personajes históricos o acontecimientos…',
      groups: [
        { key: 'kind', label: 'Tipo', values: ['Personajes', 'Acontecimientos'], match: (it, v) => (v === 'Personajes' ? it.kind === 'personaje' : it.kind === 'acontecimiento') },
        { key: 'era', label: 'Época', values: ['Antigüedad', 'Edad Moderna', 'Edad Contemporánea'], match: (it, v) => it.era === v },
        { key: 'tag', label: 'Tema', values: tags, match: (it, v) => it.tags.includes(v) },
      ],
    });
  }

  async function viewPhilosophy(view) {
    view.innerHTML = `${pageHead('Biblioteca', 'Filosofía', 'Filósofos y escuelas de pensamiento para leer la actualidad con perspectiva.')}
      <figure class="card quote-hero" id="quote-hero"><div class="skeleton skel-line" style="height:24px;width:70%"></div></figure>
      <div id="lib-mount">${skeletonCards(3)}</div>`;
    renderQuote($('#quote-hero', view), 'hero');

    const [authorsR, schoolsR, topicsR] = await Promise.allSettled([
      load(() => api('/philosophy/authors'), async () => PHILOSOPHERS),
      load(() => api('/philosophy/schools'), async () => [...new Set(PHILOSOPHERS.map((p) => p.school))]),
      load(() => api('/philosophy/topics'), async () => [...new Set(PHILOSOPHERS.flatMap((p) => p.tags))]),
    ]);

    let authors = authorsR.status === 'fulfilled' ? asList(authorsR.value.data, 'authors', 'autores', 'items').map(normAuthor) : [];
    // Las fichas editoriales destacadas se completan con los datos de la API cuando existen.
    const byName = new Map(authors.map((a) => [norm(a.name), a]));
    for (const p of PHILOSOPHERS) {
      const existing = byName.get(norm(p.name));
      if (existing) Object.assign(existing, Object.fromEntries(Object.entries(p).filter(([k]) => !existing[k] || (Array.isArray(existing[k]) && !existing[k].length))));
      else authors.push(p);
    }
    if (authorsR.status === 'rejected' && !authors.length) {
      $('#lib-mount', view).innerHTML = errorBlock(authorsR.reason);
      return;
    }

    const schools = schoolsR.status === 'fulfilled' ? asList(schoolsR.value.data, 'schools', 'escuelas', 'items').map(nameOf).filter(Boolean) : [];
    const topics = topicsR.status === 'fulfilled' ? asList(topicsR.value.data, 'topics', 'temas', 'items').map(nameOf).filter(Boolean) : [];

    mountLibrary(view, {
      items: authors,
      placeholder: 'Busca filósofos, escuelas de pensamiento u obras…',
      groups: [
        { key: 'school', label: 'Escuela', values: schools.slice(0, 8), match: (it, v) => norm(it.school).includes(norm(v)) || norm(v).includes(norm(it.school).split(' ·')[0]) },
        { key: 'topic', label: 'Tema', values: topics.slice(0, 10), match: (it, v) => (it.tags || []).some((t) => norm(t) === norm(v)) },
      ].filter((g) => g.values.length),
    });
  }

  /* ---------------- Vista: Asistente IA ---------------- */

  const chat = {
    conversations: readJSON(CONV_KEY, []),
    activeId: null,
    pendingPrompt: null,
    busy: false,
  };
  const saveConversations = () => {
    try { localStorage.setItem(CONV_KEY, JSON.stringify(chat.conversations.slice(0, 50))); } catch { /* almacenamiento lleno */ }
  };
  const activeConv = () => chat.conversations.find((c) => c.id === chat.activeId);

  function goToChat(prompt) {
    chat.pendingPrompt = prompt;
    chat.activeId = null;
    if (location.hash === '#asistente') router(); else location.hash = '#asistente';
  }

  function normChatResponse(r, clientMs) {
    const usage = r?.usage || r?.token_usage || {};
    let time = pick(r, 'response_time', 'elapsed', 'latency', 'duration', 'tiempo_respuesta');
    if (typeof time === 'number') time = time > 100 ? time / 1000 : time;
    const content = typeof r === 'string' ? r : pick(r, 'response', 'answer', 'reply', 'message', 'content', 'output', 'respuesta') || '';
    return {
      content: typeof content === 'string' ? content : JSON.stringify(content, null, 2),
      sources: asList(pick(r, 'sources', 'fuentes', 'references', 'citations')).map(normSource),
      tools: asList(pick(r, 'tools_used', 'tools', 'herramientas', 'tool_calls')).map((t) => (typeof t === 'string' ? t : pick(t, 'name', 'tool', 'nombre') || 'herramienta')),
      conversationId: pick(r, 'conversation_id', 'session_id', 'thread_id'),
      stats: {
        model: pick(r, 'model', 'modelo') || pick(usage, 'model'),
        provider: pick(r, 'provider', 'proveedor') || (pick(r, 'model', 'modelo') || '').split('/')[0] || 'gemini',
        totalTokens: pick(usage, 'total_tokens', 'total') ?? pick(r, 'total_tokens', 'tokens'),
        promptTokens: pick(usage, 'prompt_tokens', 'input_tokens'),
        completionTokens: pick(usage, 'completion_tokens', 'output_tokens'),
        serverTime: typeof time === 'number' ? time : undefined,
        clientTime: clientMs / 1000,
      },
    };
  }

  function demoChatAnswer(q) {
    return {
      response: `> **Respuesta simulada.** El backend no está disponible en esta vista previa; esta respuesta es solo una demostración del formato.\n\n## Sobre tu pregunta\n\nHas preguntado: *«${q.slice(0, 160)}»*.\n\nCuando el servidor FastAPI esté conectado, el agente:\n\n1. Consultará **noticias en vivo** y fuentes verificables.\n2. Contrastará la información con contexto **histórico** y **filosófico**.\n3. Devolverá un análisis con enlaces a las fuentes originales.\n\n---\n\nEl formato admite \`código\`, listas, citas y [enlaces](https://example.org).`,
      tools_used: ['news_search (simulado)', 'philosophy_lookup (simulado)'],
      sources: [],
      model: 'demostración',
    };
  }

  function md(src) {
    const inline = (s) => s
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>')
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text, href) => {
        const u = safeUrl(unesc(href));
        return u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${text}</a>` : text;
      })
      .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (m, pre, href) => {
        const u = safeUrl(unesc(href));
        return u ? `${pre}<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${href}</a>` : m;
      });

    const lines = esc(src).replace(/\r/g, '').split('\n');
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (/^```/.test(line)) {
        const code = [];
        i++;
        while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]);
        i++;
        out.push(`<pre><code>${code.join('\n')}</code></pre>`);
        continue;
      }
      const h = line.match(/^(#{1,4})\s+(.*)$/);
      if (h) { out.push(`<h${h[1].length + 1}>${inline(h[2])}</h${h[1].length + 1}>`); i++; continue; }
      if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { out.push('<hr />'); i++; continue; }
      if (/^&gt;\s?/.test(line)) {
        const q = [];
        while (i < lines.length && /^&gt;\s?/.test(lines[i])) q.push(lines[i++].replace(/^&gt;\s?/, ''));
        out.push(`<blockquote>${inline(q.join('<br />'))}</blockquote>`);
        continue;
      }
      if (/^\s*[-*+]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*+]\s+/, ''));
        out.push(`<ul>${items.map((t) => `<li>${inline(t)}</li>`).join('')}</ul>`);
        continue;
      }
      if (/^\s*\d+[.)]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*\d+[.)]\s+/, ''));
        out.push(`<ol>${items.map((t) => `<li>${inline(t)}</li>`).join('')}</ol>`);
        continue;
      }
      if (/^\|.*\|\s*$/.test(line) && /^\|[\s:|-]+\|\s*$/.test(lines[i + 1] || '')) {
        const cells = (l) => l.trim().replace(/^\||\|$/g, '').split('|').map((c) => inline(c.trim()));
        const head = cells(line);
        i += 2;
        const rows = [];
        while (i < lines.length && /^\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
        out.push(`<table><thead><tr>${head.map((c) => `<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`);
        continue;
      }
      if (!line.trim()) { i++; continue; }
      const para = [];
      while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|&gt;|\s*[-*+]\s|\s*\d+[.)]\s|\|)/.test(lines[i])) para.push(lines[i++]);
      if (!para.length) para.push(lines[i++]);
      out.push(`<p>${inline(para.join('<br />'))}</p>`);
    }
    return out.join('');
  }

  function messageHTML(m) {
    if (m.role === 'user') return `<div class="msg user"><div class="bubble">${esc(m.content)}</div></div>`;
    const key = reg(m);
    const s = m.stats || {};
    const statsBits = [
      s.model && `<span>${icon('cpu')}${esc(s.model)}</span>`,
      s.totalTokens != null && `<span>${icon('bolt')}${esc(fmtNum(s.totalTokens))} tokens</span>`,
      (s.serverTime ?? s.clientTime) != null && `<span>${icon('clock')}${(s.serverTime ?? s.clientTime).toFixed(2)} s</span>`,
    ].filter(Boolean).join('');
    return `
      <div class="msg assistant ${m.error ? 'error' : ''}">
        <div class="msg-head"><span class="brand-mark" aria-hidden="true">O</span><strong>El Observador IA</strong>${m.demo ? '<span class="badge-demo">Simulado</span>' : ''}<span>${esc(fmtDateTime(m.ts))}</span></div>
        ${m.tools?.length ? `<div class="tools-used" aria-label="Herramientas utilizadas">${m.tools.map((t) => `<span class="tool-pill">${icon('tool')}${esc(t)}</span>`).join('')}</div>` : ''}
        <div class="md">${md(m.content)}</div>
        ${m.sources?.length ? `<div class="sources"><h4>Fuentes</h4><ol>${m.sources.map((src) => `<li>${src.url ? `<a href="${esc(src.url)}" target="_blank" rel="noopener noreferrer">${esc(src.title)}</a>` : esc(src.title)}${src.date ? ` <span class="muted">· ${esc(fmtDate(src.date))}</span>` : ''}</li>`).join('')}</ol></div>` : ''}
        ${m.error ? '' : `<div class="msg-actions">
          <button class="btn btn-ghost btn-sm" data-action="copy" data-key="${key}">${icon('copy')}Copiar</button>
          <button class="btn btn-ghost btn-sm" data-action="save-msg" data-key="${key}">${icon('bookmark')}Guardar</button>
        </div>`}
        ${statsBits ? `<div class="msg-stats">${statsBits}</div>` : ''}
      </div>`;
  }

  function statsPanelHTML(conv) {
    const last = conv?.messages.filter((m) => m.role === 'assistant' && !m.error).at(-1);
    const s = last?.stats;
    const total = conv?.messages.reduce((acc, m) => acc + (Number(m.stats?.totalTokens) || 0), 0) || 0;
    const stat = (ic, label, value, sub = '', mono = false) => `<div class="stat"><span class="stat-label">${icon(ic)}${esc(label)}</span><span class="stat-value ${mono ? 'mono' : ''}">${value}</span>${sub ? `<span class="stat-sub">${esc(sub)}</span>` : ''}</div>`;
    if (!s) return `<h3>Estadísticas</h3><p class="muted small">Las métricas de consumo aparecerán aquí cuando el backend las proporcione.</p>`;
    return `<h3>Última respuesta</h3>
      ${stat('cpu', 'Modelo', esc(s.model || '—'), s.provider ? `Proveedor: ${esc(s.provider)}` : (s.model ? '' : 'No proporcionado por el backend'), true)}
      ${stat('bolt', 'Tokens', s.totalTokens != null ? esc(fmtNum(s.totalTokens)) : '—', s.promptTokens != null ? `Entrada ${fmtNum(s.promptTokens)} · Salida ${fmtNum(s.completionTokens ?? 0)}` : s.totalTokens == null ? 'No proporcionado por el backend' : '')}
      ${stat('clock', 'Tiempo de respuesta', s.serverTime != null ? `${s.serverTime.toFixed(2)} s` : s.clientTime != null ? `${s.clientTime.toFixed(2)} s` : '—', s.serverTime != null ? 'Medido por el servidor' : 'Medido en el navegador')}
      <h3 style="margin-top:8px">Conversación</h3>
      ${stat('message', 'Mensajes', String(conv.messages.length))}
      ${stat('bolt', 'Tokens acumulados', total ? esc(fmtNum(total)) : '—')}`;
  }

  function viewChat(view) {
    if (!chat.activeId && !chat.pendingPrompt && chat.conversations[0]) chat.activeId = chat.conversations[0].id;
    view.innerHTML = `
      <h1 class="sr-only">Asistente IA</h1>
      <div class="chat-layout ${prefs.showStats ? 'with-stats' : ''}">
        <aside class="chat-history" id="chat-history" aria-label="Historial de conversaciones">
          <div class="chat-history-head"><button class="btn btn-primary" id="new-chat">${icon('plus')}Nueva conversación</button></div>
          <ul class="conv-list" id="conv-list"></ul>
          <p class="conv-note">El historial se guarda solo en este navegador.</p>
        </aside>
        <section class="chat-main" aria-label="Conversación">
          <div class="chat-toolbar">
            <button class="btn-icon history-toggle" id="history-toggle" aria-label="Mostrar historial" aria-expanded="false" aria-controls="chat-history">${icon('history')}</button>
            <span class="title" id="chat-title">Nueva conversación</span>
            <button class="btn-icon" id="new-chat-2" aria-label="Nueva conversación" title="Nueva conversación">${icon('plus')}</button>
          </div>
          <div class="messages" id="messages" aria-live="polite" aria-relevant="additions"></div>
          <form class="composer" id="composer">
            <div class="composer-box">
              <label for="composer-input" class="sr-only">Escribe tu pregunta</label>
              <textarea id="composer-input" rows="1" placeholder="Pregunta sobre actualidad internacional, historia, filosofía o geopolítica…" maxlength="4000"></textarea>
              <button class="btn btn-primary" type="submit" id="send-btn" aria-label="Enviar">${icon('send')}<span class="send-label">Enviar</span></button>
            </div>
            <p class="composer-hint">Intro para enviar · Mayús + Intro para nueva línea. Verifica la información importante en las fuentes originales.</p>
          </form>
        </section>
        ${prefs.showStats ? '<aside class="stats-panel" id="stats-panel" aria-label="Estadísticas"></aside>' : ''}
      </div>`;

    const input = $('#composer-input', view);
    const history = $('#chat-history', view);
    const autosize = () => { input.style.height = 'auto'; input.style.height = `${Math.min(input.scrollHeight, 200)}px`; };
    input.addEventListener('input', autosize);
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !isComposing(e)) { e.preventDefault(); $('#composer', view).requestSubmit(); }
    });
    $('#composer', view).addEventListener('submit', (e) => {
      e.preventDefault();
      const text = input.value.trim();
      if (!text || chat.busy) return;
      input.value = ''; autosize();
      sendMessage(text);
    });
    const newChat = () => { chat.activeId = null; drawChat(); history.classList.remove('open'); input.focus(); };
    $('#new-chat', view).addEventListener('click', newChat);
    $('#new-chat-2', view).addEventListener('click', newChat);
    $('#history-toggle', view).addEventListener('click', (e) => {
      const open = history.classList.toggle('open');
      e.currentTarget.setAttribute('aria-expanded', String(open));
    });

    drawChat();
    if (chat.pendingPrompt) { const p = chat.pendingPrompt; chat.pendingPrompt = null; sendMessage(p); }
    else input.focus({ preventScroll: true });
  }

  function drawChat() {
    const list = $('#conv-list');
    if (!list) return;
    const conv = activeConv();
    list.innerHTML = chat.conversations.length
      ? chat.conversations.map((c) => `
        <li class="conv-item ${c.id === chat.activeId ? 'active' : ''}">
          <button class="conv-open" data-conv="${esc(c.id)}" ${c.id === chat.activeId ? 'aria-current="true"' : ''}><span class="conv-title">${esc(c.title)}</span><span class="conv-date">${esc(fmtDateTime(c.updated))}</span></button>
          <button class="btn-icon" data-del-conv="${esc(c.id)}" aria-label="Eliminar conversación «${esc(c.title)}»">${icon('trash')}</button>
        </li>`).join('')
      : '<li class="muted small" style="padding:10px">Aún no hay conversaciones.</li>';

    $$('[data-conv]', list).forEach((b) => b.addEventListener('click', () => { chat.activeId = b.dataset.conv; $('#chat-history').classList.remove('open'); drawChat(); }));
    $$('[data-del-conv]', list).forEach((b) => b.addEventListener('click', () => {
      chat.conversations = chat.conversations.filter((c) => c.id !== b.dataset.delConv);
      if (chat.activeId === b.dataset.delConv) chat.activeId = null;
      saveConversations(); drawChat();
    }));

    $('#chat-title').textContent = conv?.title || 'Nueva conversación';
    const box = $('#messages');
    box.innerHTML = conv?.messages.length
      ? conv.messages.map(messageHTML).join('')
      : `<div class="chat-empty"><span class="brand-mark" aria-hidden="true">O</span><h2>¿Qué quieres comprender hoy?</h2>
         <p class="muted">Pregunta sobre noticias internacionales, geopolítica, historia, filosofía o relaciones internacionales.</p>
         <div class="chips">${SUGGESTIONS.map((s) => `<button class="chip" data-action="send-suggestion" data-prompt="${esc(s)}">${esc(s)}</button>`).join('')}</div></div>`;
    box.scrollTop = box.scrollHeight;
    const panel = $('#stats-panel');
    if (panel) panel.innerHTML = statsPanelHTML(conv);
  }

  async function sendMessage(text) {
    let conv = activeConv();
    if (!conv) {
      conv = { id: uid(), serverId: null, title: text.length > 60 ? `${text.slice(0, 57)}…` : text, messages: [], updated: new Date().toISOString() };
      chat.conversations.unshift(conv);
      chat.activeId = conv.id;
    }
    const history = conv.messages.filter((m) => !m.error).slice(-10).map((m) => ({ role: m.role, content: m.content }));
    conv.messages.push({ role: 'user', content: text, ts: new Date().toISOString() });
    conv.updated = new Date().toISOString();
    saveConversations();
    drawChat();

    chat.busy = true;
    const sendBtn = $('#send-btn');
    if (sendBtn) sendBtn.disabled = true;
    const box = $('#messages');
    const typing = document.createElement('div');
    typing.className = 'msg assistant';
    typing.innerHTML = `<div class="typing" role="status"><span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span><span id="typing-label">Analizando tu pregunta…</span></div>`;
    box?.append(typing);
    if (box) box.scrollTop = box.scrollHeight;
    const steps = ['Analizando tu pregunta…', 'Consultando fuentes…', 'Contrastando información…', 'Redactando la respuesta…'];
    let step = 0;
    const stepTimer = setInterval(() => { const l = $('#typing-label'); if (l) l.textContent = steps[Math.min(++step, steps.length - 1)]; }, 2200);

    const t0 = performance.now();
    try {
      const { data, demo } = await load(
        () => api('/agent/chat', { method: 'POST', body: { message: text, session_id: conv.serverId || undefined }, timeout: 90000 }),
        async () => { await new Promise((r) => setTimeout(r, 900)); return demoChatAnswer(text); },
      );
      const r = normChatResponse(data, performance.now() - t0);
      if (r.conversationId) conv.serverId = r.conversationId;
      conv.messages.push({ role: 'assistant', content: r.content || '_El agente no ha devuelto contenido._', sources: r.sources, tools: r.tools, stats: r.stats, demo, ts: new Date().toISOString() });
    } catch (err) {
      conv.messages.push({ role: 'assistant', error: true, content: `**No se ha podido obtener respuesta.** ${err.message}`, ts: new Date().toISOString() });
    } finally {
      clearInterval(stepTimer);
      chat.busy = false;
      conv.updated = new Date().toISOString();
      saveConversations();
      if (location.hash === '#asistente') { drawChat(); const b = $('#send-btn'); if (b) b.disabled = false; $('#composer-input')?.focus({ preventScroll: true }); }
    }
  }

  /* ---------------- Vista: Verificación ---------------- */

  function verdictHTML(v) {
    const st = STATUS[v.status];
    const list = (items, empty) => (items.length ? `<ul>${items.map((x) => {
      if (typeof x === 'string') return `<li>${esc(x)}</li>`;
      const excerpt = pick(x, 'contenido', 'text', 'texto') || '';
      const source = pick(x, 'fuente', 'source', 'title') || '';
      const doc = pick(x, 'tipo_documento') || '';
      const date = pick(x, 'fecha', 'date');
      const page = pick(x, 'pagina');
      const link = safeUrl(pick(x, 'url', 'link'));
      return `<li>${excerpt ? `<blockquote>${esc(excerpt)}</blockquote>` : ''}<span class="muted small">${esc([source, doc, date ? fmtDate(date) : '', page ? `p. ${page}` : ''].filter(Boolean).join(' · '))}</span>${link ? ` <a href="${esc(link)}" target="_blank" rel="noopener noreferrer">Documento original</a>` : ''}</li>`;
    }).join('')}</ul>` : `<p class="muted small">${esc(empty)}</p>`);
    return `
      <article class="card verdict ${st.cls}" aria-labelledby="verdict-title">
        <div class="verdict-head">
          <span class="verdict-badge" id="verdict-title">${icon(v.status === 'falsa' ? 'x' : v.status === 'noverificada' ? 'alert' : 'check')}${esc(st.label)}</span>
          ${v.demo ? '<span class="badge-demo" style="align-self:flex-start">Resultado simulado</span>' : ''}
          ${v.claim ? `<p class="verdict-claim">«${esc(v.claim.length > 400 ? `${v.claim.slice(0, 400)}…` : v.claim)}»</p>` : ''}
          <ol class="scale" aria-label="Escala de clasificación">${STATUS_ORDER.map((k) => `<li class="${STATUS[k].cls} ${k === v.status ? 'on' : ''}" ${k === v.status ? 'aria-current="true"' : ''}>${esc(STATUS[k].label)}</li>`).join('')}</ol>
          ${v.date ? `<span class="muted small">Verificado el ${esc(fmtDateTime(v.date) || v.date)}</span>` : ''}
        </div>
        <div class="verdict-body">
          <section class="verdict-section full"><h3>${icon('eye')}Explicación</h3>${v.explanation ? `<div class="md">${md(v.explanation)}</div>` : '<p class="muted small">El backend no ha proporcionado una explicación.</p>'}</section>
          <section class="verdict-section ev-for"><h3>${icon('check')}Evidencias a favor</h3>${list(v.evidenceFor, 'No se han aportado evidencias a favor.')}</section>
          <section class="verdict-section ev-against"><h3>${icon('x')}Evidencias en contra</h3>${list(v.evidenceAgainst, 'No se han aportado evidencias en contra.')}</section>
          <section class="verdict-section full"><h3>${icon('link')}Fuentes consultadas</h3>${v.sources.length ? `<ul>${v.sources.map((s) => { const url = safeUrl(s.url); return `<li>${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a>` : esc(s.title)}${s.date ? ` <span class="muted">· ${esc(fmtDate(s.date))}</span>` : ''}</li>`; }).join('')}</ul>` : '<p class="muted small">No se han indicado fuentes.</p>'}</section>
          <section class="verdict-section full"><h3>${icon('alert')}Limitaciones de la verificación</h3>${list(v.limitations, 'El backend no ha indicado limitaciones. Toda verificación automática debe contrastarse con fuentes primarias.')}</section>
        </div>
      </article>`;
  }

  async function viewVerify(view) {
    let mode = 'texto';
    view.innerHTML = `${pageHead('Herramientas', 'Verificación de noticias', 'Introduce un texto, una afirmación o una URL. El resultado muestra evidencias, fuentes y limitaciones, sin porcentajes de certeza inventados.')}
      <div class="verify-grid">
        <div>
          <form class="card verify-form" id="verify-form">
            <div class="segmented" role="group" aria-label="Tipo de contenido">
              <button type="button" data-mode="texto" aria-pressed="true">Texto</button>
              <button type="button" data-mode="afirmacion" aria-pressed="false">Afirmación</button>
              <button type="button" data-mode="url" aria-pressed="false">URL</button>
            </div>
            <div class="field"><label for="verify-input" id="verify-label">Texto de la noticia</label>
              <textarea class="textarea" id="verify-input" required maxlength="8000" placeholder="Pega aquí el texto que quieres verificar…"></textarea></div>
            <div>
              <span class="label">Clasificaciones posibles</span>
              <ol class="scale" style="margin-top:8px">${STATUS_ORDER.map((k) => `<li class="${STATUS[k].cls} on" style="font-weight:500">${esc(STATUS[k].label)}</li>`).join('')}</ol>
            </div>
            <div class="verify-form-foot">
              <span class="muted small" id="verify-count">0 / 8000</span>
              <button class="btn btn-primary" type="submit" id="verify-btn">${icon('shield')}Verificar</button>
            </div>
          </form>
          <div id="verify-result" aria-live="polite"></div>
        </div>
        <aside aria-labelledby="ver-hist">
          <div class="section-title"><h2 id="ver-hist">Verificaciones recientes</h2></div>
          <div id="ver-history"></div>
        </aside>
      </div>`;

    const input = $('#verify-input', view);
    const labels = { texto: ['Texto de la noticia', 'Pega aquí el texto que quieres verificar…'], afirmacion: ['Afirmación', 'Ej.: «El país X ha abandonado la organización Y»'], url: ['URL de la noticia', 'https://…'] };
    $$('[data-mode]', view).forEach((b) => b.addEventListener('click', () => {
      mode = b.dataset.mode;
      $$('[data-mode]', view).forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      $('#verify-label', view).textContent = labels[mode][0];
      input.placeholder = labels[mode][1];
      input.rows = mode === 'texto' ? 6 : 2;
      input.focus();
    }));
    input.addEventListener('input', () => { $('#verify-count', view).textContent = `${input.value.length} / 8000`; });

    $('#verify-form', view).addEventListener('submit', async (e) => {
      e.preventDefault();
      const value = input.value.trim();
      const result = $('#verify-result', view);
      if (!value) return;
      if (mode === 'url' && !safeUrl(value)) { result.innerHTML = `<div class="state is-error" role="alert" style="margin-top:20px">${icon('alert')}<p>Introduce una URL válida que empiece por http:// o https://</p></div>`; return; }
      const btn = $('#verify-btn', view);
      btn.disabled = true; btn.innerHTML = '<span class="spinner" aria-hidden="true"></span>Verificando…';
      result.innerHTML = `<div class="card" style="margin-top:24px;padding:22px"><div class="typing" role="status"><span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span>Buscando evidencias y contrastando fuentes…</div></div>`;
      try {
        const body = mode === 'url' ? { texto: value, url: value } : { texto: value };
        const { data, demo } = await load(
          () => api('/news/verify', { method: 'POST', body: body, timeout: 90000 }),
          async () => {
            await new Promise((r) => setTimeout(r, 1000));
            const d = { id: uid(), claim: value, status: 'no verificada', explanation: 'Este es un **resultado simulado** para la vista previa. Sin conexión con el backend no se ha consultado ninguna fuente real, por lo que la afirmación se clasifica como *No verificada*.', evidence_for: [], evidence_against: [], sources: [], limitations: ['Resultado simulado: no se ha realizado ninguna consulta real.', 'Conecta el backend FastAPI para obtener una verificación auténtica.'], checked_at: new Date().toISOString(), demo: true };
            demoStore.verifications.unshift(d);
            return d;
          },
        );
        const v = normVerification(data?.result || data?.verification || data);
        if (demo) v.demo = true;
        if (!v.claim) v.claim = value;
        result.innerHTML = verdictHTML(v);
        loadVerifHistory(view);
      } catch (err) {
        result.innerHTML = `<div style="margin-top:20px">${errorBlock(err)}</div>`;
      } finally {
        btn.disabled = false; btn.innerHTML = `${icon('shield')}Verificar`;
      }
    });

    loadVerifHistory(view);
  }

  async function loadVerifHistory(view) {
    const el = $('#ver-history', view);
    if (!el) return;
    el.innerHTML = '<div class="skeleton skel-line" style="height:48px;margin-bottom:8px"></div><div class="skeleton skel-line" style="height:48px"></div>';
    try {
      const { data } = await load(() => api('/news/verifications'), async () => demoStore.verifications);
      const list = asList(data, 'verifications', 'items', 'results', 'verificaciones').map(normVerification).slice(0, 12);
      el.innerHTML = list.length
        ? `<ul class="ver-history">${list.map((v) => { const k = reg(v); return `<li><span class="status-dot ${STATUS[v.status].cls}">${esc(STATUS[v.status].label)}</span><button class="btn-ghost" style="border:0;text-align:left;padding:0;cursor:pointer" data-action="show-verif" data-key="${k}"><span class="claim">${esc(v.claim || 'Sin texto')}</span></button><span class="muted small">${esc(fmtDateTime(v.date))}</span></li>`; }).join('')}</ul>`
        : stateBlock('shield', 'Sin verificaciones', 'Las verificaciones que realices aparecerán aquí.');
    } catch (err) {
      el.innerHTML = errorBlock(err);
    }
  }

  /* ---------------- Vista: Guardados ---------------- */

  async function saveItem(payload) {
    // Mapeo de campos del frontend al backend (titulo, categoria, fuente, tipo, url, nota_personal)
    const body = {
      titulo: payload.title || '',
      categoria: payload.category || '',
      fuente: payload.source || '',
      tipo: payload.type === 'reflexion' ? 'reflexión' : (payload.type || 'noticia'),
      url: payload.url || '',
      nota_personal: payload.content || '',
    };
    try {
      const { demo } = await load(() => api('/saved', { method: 'POST', body }), async () => {
        demoStore.saved.unshift({ ...payload, id: uid(), created_at: new Date().toISOString(), demo: true });
      });
      toast(demo ? 'Guardado en modo demostración (solo en esta sesión).' : 'Guardado correctamente.');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function viewSaved(view) {
    let filter = '';
    view.innerHTML = `${pageHead('Archivo', 'Noticias guardadas', 'Tu archivo personal de noticias y reflexiones.')}
      <div class="filter-row" style="margin-bottom:20px" role="group" aria-label="Tipo de guardado">
        <div class="chips">
          <button class="chip" aria-pressed="true" data-f="">Todo</button>
          <button class="chip" aria-pressed="false" data-f="noticia">Noticias</button>
          <button class="chip" aria-pressed="false" data-f="reflexion">Reflexiones</button>
        </div>
      </div>
      <div id="saved-list"></div>`;
    const el = $('#saved-list', view);
    let items = [];

    const draw = () => {
      const list = items.filter((s) => !filter || norm(s.type).startsWith(filter));
      el.innerHTML = list.length
        ? `<div class="list">${list.map((s, i) => {
            const url = safeUrl(s.url);
            const isNews = norm(s.type).startsWith('noticia') || (!!url && !norm(s.type).startsWith('reflex'));
            return `<article class="card list-item" style="--i:${i}">
              <span class="li-icon" aria-hidden="true">${icon(isNews ? 'globe' : 'feather')}</span>
              <div class="li-body">
                <span class="tag">${isNews ? 'Noticia' : 'Reflexión'} ${s.demo ? '<span class="badge-demo">Simulado</span>' : ''}</span>
                <h3>${esc(s.title || 'Sin título')}</h3>
                ${s.content ? `<p class="li-excerpt">${esc(s.content)}</p>` : ''}
                <span class="muted small">${esc([s.source, fmtDate(s.date || s.created_at)].filter(Boolean).join(' · '))}</span>
              </div>
              <div class="li-actions">
                ${url ? `<a class="btn-icon" href="${esc(url)}" target="_blank" rel="noopener noreferrer" aria-label="Abrir enlace original">${icon('external')}</a>` : ''}
                <button class="btn-icon" data-del="${esc(s.id)}" aria-label="Eliminar «${esc(s.title || 'guardado')}»">${icon('trash')}</button>
              </div>
            </article>`;
          }).join('')}</div>`
        : stateBlock('bookmark', 'Nada guardado todavía', 'Guarda noticias desde las tarjetas o respuestas del asistente con el icono de marcador.', '<a class="btn btn-outline btn-sm" href="#noticias">Explorar noticias</a>');

      $$('[data-del]', el).forEach((b) => b.addEventListener('click', async () => {
        if (!confirm('¿Eliminar este elemento guardado?')) return;
        const id = b.dataset.del;
        b.disabled = true;
        try {
          await load(() => api(`/saved/${encodeURIComponent(id)}`, { method: 'DELETE' }), async () => { demoStore.saved = demoStore.saved.filter((x) => x.id !== id); });
          items = items.filter((x) => String(x.id) !== id);
          draw(); toast('Elemento eliminado.');
        } catch (err) { b.disabled = false; toast(err.message, 'error'); }
      }));
    };

    $$('[data-f]', view).forEach((c) => c.addEventListener('click', () => {
      filter = c.dataset.f;
      $$('[data-f]', view).forEach((x) => x.setAttribute('aria-pressed', String(x === c)));
      draw();
    }));

    const fetchAll = async () => {
      el.innerHTML = skeletonCards(2);
      try {
        const { data } = await load(() => api('/saved'), async () => demoStore.saved);
        items = asList(data, 'saved', 'items', 'results', 'guardados').map((s, i) => ({
          id: String(pick(s, 'id', '_id') ?? i), type: pick(s, 'type', 'tipo', 'kind') || '', title: pick(s, 'title', 'titulo'),
          content: pick(s, 'content', 'summary', 'resumen', 'text', 'contenido'), url: pick(s, 'url', 'link'),
          source: pick(s, 'source', 'fuente'), date: pick(s, 'date', 'fecha'), created_at: pick(s, 'created_at', 'saved_at'), demo: !!s.demo,
        }));
        draw();
      } catch (err) {
        el.innerHTML = errorBlock(err, reg(fetchAll));
      }
    };
    fetchAll();
  }

  /* ---------------- Vista: Alertas ---------------- */

  const ALERT_TYPES = { tema: 'Tema', pais: 'País', region: 'Región' };

  async function viewAlerts(view) {
    view.innerHTML = `${pageHead('Seguimiento', 'Alertas personalizadas', 'Recibe avisos cuando aparezcan noticias sobre los temas, países o regiones que sigues.',
      '<button class="btn btn-outline" id="check-alerts">' + icon('refresh') + 'Comprobar alertas</button>')}
      <div class="two-col">
        <div style="display:flex;flex-direction:column;gap:20px">
          <form class="card form-card" id="alert-form">
            <h2>Nueva alerta</h2>
            <div class="field"><label for="a-type">Tipo</label>
              <select class="select" id="a-type" name="type">${Object.entries(ALERT_TYPES).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select></div>
            <div class="field"><label for="a-value">Valor</label>
              <input class="input" id="a-value" name="value" required maxlength="120" placeholder="Ej.: transición energética, Japón, Sahel…" /></div>
            <div class="field"><label for="a-keywords">Palabras clave adicionales <span class="muted">(opcional)</span></label>
              <input class="input" id="a-keywords" name="keywords" maxlength="200" placeholder="Separadas por comas" /></div>
            <button class="btn btn-primary" type="submit">${icon('bell')}Crear alerta</button>
          </form>

          <section class="card whatsapp" aria-labelledby="wa-title">
            <div class="whatsapp-head"><span class="li-icon" aria-hidden="true">${icon('whatsapp')}</span><h2 id="wa-title" style="font-size:18px">Avisos por WhatsApp</h2><span class="soon">Próximamente</span></div>
            <p class="muted small">Este apartado está preparado para una futura integración. Las alertas podrán enviarse a tu WhatsApp cuando el backend habilite el canal. No se almacena ningún número todavía.</p>
            <div class="field"><label for="wa-phone">Número de teléfono</label><input class="input" id="wa-phone" type="tel" placeholder="+34 600 000 000" disabled /></div>
            <button class="btn btn-outline btn-sm" disabled style="align-self:flex-start">${icon('whatsapp')}Vincular WhatsApp</button>
          </section>
        </div>
        <div style="display:flex;flex-direction:column;gap:28px">
          <section aria-labelledby="alerts-h"><div class="section-title"><h2 id="alerts-h">Mis alertas</h2></div><div id="alerts-list"></div></section>
          <section aria-labelledby="matches-h" id="matches-wrap" hidden><div class="section-title"><h2 id="matches-h">Coincidencias</h2></div><div id="matches"></div></section>
        </div>
      </div>`;

    const listEl = $('#alerts-list', view);
    let alerts = [];

    const draw = () => {
      listEl.innerHTML = alerts.length
        ? `<div class="list">${alerts.map((a, i) => `
            <article class="card list-item" style="--i:${i}">
              <span class="li-icon" aria-hidden="true">${icon(a.type === 'tema' ? 'feather' : 'globe')}</span>
              <div class="li-body"><span class="tag">${esc(ALERT_TYPES[a.type] || a.type || 'Alerta')} ${a.demo ? '<span class="badge-demo">Simulado</span>' : ''}</span>
                <h3>${esc(a.value)}</h3>
                ${a.keywords ? `<span class="muted small">Palabras clave: ${esc(a.keywords)}</span>` : ''}
                ${a.created ? `<span class="muted small">Creada el ${esc(fmtDate(a.created))}</span>` : ''}</div>
              <div class="li-actions"><button class="btn-icon" data-del="${esc(a.id)}" aria-label="Eliminar alerta «${esc(a.value)}»">${icon('trash')}</button></div>
            </article>`).join('')}</div>`
        : stateBlock('bell', 'Sin alertas', 'Crea tu primera alerta para seguir un tema, un país o una región.');

      $$('[data-del]', listEl).forEach((b) => b.addEventListener('click', async () => {
        if (!confirm('¿Eliminar esta alerta?')) return;
        const id = b.dataset.del;
        b.disabled = true;
        try {
          await load(() => api(`/alerts/${encodeURIComponent(id)}`, { method: 'DELETE' }), async () => { demoStore.alerts = demoStore.alerts.filter((x) => x.id !== id); });
          alerts = alerts.filter((x) => String(x.id) !== id);
          draw(); toast('Alerta eliminada.');
        } catch (err) {
          b.disabled = false;
          toast(err.status === 404 || err.status === 405 ? 'El backend aún no expone DELETE /alerts/{id}.' : err.message, 'error');
        }
      }));
    };

    const fetchAll = async () => {
      listEl.innerHTML = skeletonCards(2);
      try {
        const { data } = await load(() => api('/alerts'), async () => demoStore.alerts);
        alerts = asList(data, 'alerts', 'alertas', 'items').map((a, i) => ({
          id: String(pick(a, 'id', '_id') ?? i), type: norm(pick(a, 'type', 'tipo') || 'tema').replace('país', 'pais'),
          value: pick(a, 'value', 'valor', 'query', 'topic', 'name') || '—', keywords: pick(a, 'keywords', 'palabras_clave'),
          created: pick(a, 'created_at', 'fecha'), demo: !!a.demo,
        }));
        draw();
      } catch (err) { listEl.innerHTML = errorBlock(err, reg(fetchAll)); }
    };

    $('#alert-form', view).addEventListener('submit', async (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      const fd = new FormData(form);
      const type = fd.get('type');
      const value = fd.get('value').trim();
      if (!value) return;
      // Mapear type/value del frontend a tema/region del backend
      const payload = {
        tema: type === 'region' ? '' : value,
        region: type === 'region' ? value : (type === 'pais' ? value : ''),
      };
      const btn = $('button[type="submit"]', form);
      btn.disabled = true;
      try {
        const { demo } = await load(() => api('/alerts', { method: 'POST', body: payload }), async () => {
          demoStore.alerts.unshift({ ...Object.fromEntries(fd), id: uid(), created_at: new Date().toISOString(), demo: true });
        });
        form.reset();
        toast(demo ? 'Alerta creada en modo demostración.' : 'Alerta creada.');
        fetchAll();
      } catch (err) { toast(err.message, 'error'); }
      finally { btn.disabled = false; }
    });

    $('#check-alerts', view).addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      const wrap = $('#matches-wrap', view);
      const out = $('#matches', view);
      wrap.hidden = false;
      btn.disabled = true;
      out.innerHTML = '<div class="typing" role="status"><span class="spinner" aria-hidden="true"></span>Comprobando alertas…</div>';
      try {
        const { data } = await load(() => api('/alerts/check'), async () => demoStore.alerts.map((a) => ({ alert: a, news: filterLocal(DEMO_NEWS, { continent: a.value }).slice(0, 3) })));
        const groups = asList(data, 'results', 'matches', 'alerts', 'coincidencias');
        const rendered = groups.map((g) => {
          const label = nameOf(g.alert) || pick(g.alert, 'value', 'valor') || pick(g, 'value', 'alert_value', 'topic') || 'Alerta';
          const news = asList(pick(g, 'news', 'matches', 'articles', 'items', 'noticias')).map(normNews);
          return news.length ? `<article class="card match-group"><span class="tag">${esc(label)}</span><ul>${news.map((n) => { const u = safeUrl(n.url); return `<li>${u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(n.title)}</a>` : esc(n.title)} <span class="muted small">· ${esc(n.source)}</span></li>`; }).join('')}</ul></article>` : '';
        }).filter(Boolean);
        out.innerHTML = rendered.length ? `<div class="list">${rendered.join('')}</div>` : stateBlock('check', 'Sin novedades', 'No hay noticias nuevas que coincidan con tus alertas.');
      } catch (err) { out.innerHTML = errorBlock(err); }
      finally { btn.disabled = false; }
    });

    fetchAll();
  }

  /* ---------------- Vista: Configuración ---------------- */

  const ENDPOINTS = [
    ['POST', '/agent/chat'], ['GET', '/news/live'], ['GET', '/news/search'], ['GET', '/news/categories'], ['POST', '/news/verify'],
    ['GET', '/news/verifications'], ['GET', '/philosophy/quote'], ['GET', '/philosophy/authors'], ['GET', '/philosophy/schools'],
    ['GET', '/philosophy/topics'], ['GET', '/saved'], ['POST', '/saved'], ['DELETE', '/saved/{id}'], ['GET', '/alerts'], ['POST', '/alerts'], ['GET', '/alerts/check'],
  ];

  function viewSettings(view) {
    view.innerHTML = `${pageHead('Preferencias', 'Configuración', 'Ajusta la apariencia y la conexión con el backend.')}
      <div class="settings">
        <section class="card setting"><h2>Apariencia</h2><p>Elige el tema de la interfaz.</p>
          <div class="segmented" role="group" aria-label="Tema">${[['light', 'Claro'], ['dark', 'Oscuro'], ['system', 'Sistema']].map(([v, l]) => `<button type="button" data-theme-opt="${v}" aria-pressed="${prefs.theme === v}">${l}</button>`).join('')}</div>
        </section>

        <section class="card setting"><h2>Conexión con la API</h2>
          <p>Por defecto, la interfaz usa el mismo origen desde el que la sirve FastAPI. Indica una URL base solo si el backend está en otro dominio.</p>
          <form class="setting-row" id="api-form" style="align-items:flex-end">
            <div class="field" style="flex:1;min-width:220px"><label for="api-base">URL base</label>
              <input class="input" id="api-base" type="url" placeholder="Mismo origen (recomendado)" value="${esc(prefs.apiBase)}" /></div>
            <button class="btn btn-primary" type="submit">Guardar</button>
            <button class="btn btn-outline" type="button" id="test-api">${icon('refresh')}Probar conexión</button>
          </form>
          <p class="small" id="api-test-result" role="status"></p>
          <form class="setting-row" id="apikey-form" style="align-items:flex-end">
            <div class="field" style="flex:1;min-width:220px"><label for="apikey-input">Clave de API (X-API-Key)</label>
              <input class="input" id="apikey-input" type="password" placeholder="Tu API key (solo en esta sesión)" value="" autocomplete="off" /></div>
            <button class="btn btn-primary" type="submit">Guardar</button>
          </form>
          <p class="small"><strong>Seguridad:</strong> la clave se guarda solo en la memoria de esta sesión (sessionStorage) y se envía como cabecera <code>X-API-Key</code> en cada petición. Las credenciales de Groq residen exclusivamente en el servidor.</p>
        </section>

        <section class="card setting"><h2>Datos de demostración</h2>
          <p>Controla cuándo se muestran datos simulados. Siempre se identifican con la etiqueta «Simulado».</p>
          <div class="segmented" role="group" aria-label="Modo de demostración">${[['auto', 'Automático'], ['on', 'Siempre'], ['off', 'Nunca']].map(([v, l]) => `<button type="button" data-demo-opt="${v}" aria-pressed="${prefs.demo === v}">${l}</button>`).join('')}</div>
          <p class="small">Automático: se usan solo si la API no responde.</p>
        </section>

        <section class="card setting"><div class="setting-row"><div><h2>Panel de estadísticas</h2><p>Muestra modelo, tokens y tiempo de respuesta en el asistente cuando el backend los proporcione.</p></div>
          <label class="switch"><input type="checkbox" id="stats-toggle" ${prefs.showStats ? 'checked' : ''} /><span></span><span class="sr-only">Mostrar panel de estadísticas</span></label></div>
        </section>

        <section class="card setting"><div class="setting-row"><div><h2>Historial local</h2><p>${chat.conversations.length} conversación(es) guardadas en este navegador.</p></div>
          <button class="btn btn-danger" id="clear-history">${icon('trash')}Borrar historial</button></div>
        </section>

        <section class="card setting"><h2>Endpoints integrados</h2>
          <ul class="endpoint-list">${ENDPOINTS.map(([m, p]) => `<li><b>${m}</b>${esc(p)}</li>`).join('')}<li><b>DELETE</b>/alerts/{id} <span class="muted">(pendiente)</span></li></ul>
        </section>
      </div>`;

    $$('[data-theme-opt]', view).forEach((b) => b.addEventListener('click', () => {
      prefs.theme = b.dataset.themeOpt; savePrefs(); applyTheme();
      $$('[data-theme-opt]', view).forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    }));
    $$('[data-demo-opt]', view).forEach((b) => b.addEventListener('click', () => {
      prefs.demo = b.dataset.demoOpt; savePrefs();
      $$('[data-demo-opt]', view).forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      categoriesCache = null;
      if (prefs.demo === 'on') { setConnection('offline'); markDemo(); } else { clearDemo(); pingApi(); }
    }));
    $('#stats-toggle', view).addEventListener('change', (e) => { prefs.showStats = e.target.checked; savePrefs(); });
    $('#api-form', view).addEventListener('submit', (e) => {
      e.preventDefault();
      const v = $('#api-base', view).value.trim();
      if (v && !safeUrl(v)) { toast('La URL debe empezar por http:// o https://', 'error'); return; }
      prefs.apiBase = v; savePrefs(); categoriesCache = null; toast('Conexión actualizada.'); pingApi();
    });
    $('#test-api', view).addEventListener('click', async () => {
      const out = $('#api-test-result', view);
      out.textContent = 'Probando…';
      try { await api('/news/categories', { timeout: 8000 }); out.textContent = 'Conexión correcta con el backend.'; }
      catch (err) { out.textContent = `Sin conexión: ${err.message}`; }
    });
    $('#apikey-form', view).addEventListener('submit', (e) => {
      e.preventDefault();
      const v = $('#apikey-input', view).value.trim();
      if (!v) { toast('Introduce una clave de API.', 'error'); return; }
      try { sessionStorage.setItem(API_KEY_STORAGE, v); } catch { /* sesión sin sessionStorage */ }
      toast('Clave de API guardada para esta sesión.');
      $('#apikey-input', view).value = '';
      pingApi();
    });
    $('#clear-history', view).addEventListener('click', () => {
      if (!confirm('¿Borrar todas las conversaciones guardadas en este navegador?')) return;
      chat.conversations = []; chat.activeId = null; saveConversations(); toast('Historial borrado.'); viewSettings(view);
    });
  }

  /* ---------------- Acciones delegadas ---------------- */

  document.addEventListener('click', async (e) => {
    const retry = e.target.closest('[data-retry]');
    if (retry) { registry.get(retry.dataset.retry)?.(); return; }

    const el = e.target.closest('[data-action]');
    if (!el) return;
    const item = el.dataset.key ? registry.get(el.dataset.key) : null;

    switch (el.dataset.action) {
      case 'prompt':
        goToChat(el.dataset.prompt);
        break;
      case 'send-suggestion':
        if (!chat.busy) sendMessage(el.dataset.prompt);
        break;
      case 'ask-news':
        if (item) goToChat(`Analiza esta noticia y su contexto geopolítico e histórico: «${item.title}» (${item.source}, ${fmtDate(item.date)}).${safeUrl(item.url) ? ` Enlace: ${item.url}` : ''}`);
        break;
      case 'save-news':
        if (!item) break;
        el.disabled = true;
        await saveItem({ type: 'noticia', title: item.title, content: item.summary, url: safeUrl(item.url), source: item.source, date: item.date, category: item.category });
        el.classList.add('is-active'); el.disabled = false;
        break;
      case 'copy':
        if (!item) break;
        try { await navigator.clipboard.writeText(item.content); el.innerHTML = `${icon('check')}Copiado`; setTimeout(() => { el.innerHTML = `${icon('copy')}Copiar`; }, 1800); }
        catch { toast('No se ha podido copiar al portapapeles.', 'error'); }
        break;
      case 'save-msg': {
        if (!item) break;
        const conv = activeConv();
        el.disabled = true;
        await saveItem({ type: 'reflexion', title: conv?.title || 'Respuesta del asistente', content: item.content, sources: (item.sources || []).map((s) => s.url || s.title) });
        el.disabled = false;
        break;
      }
      case 'show-verif': {
        const out = $('#verify-result');
        if (item && out) { out.innerHTML = verdictHTML(item); out.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
        break;
      }
    }
  });

  /* ---------------- Tema ---------------- */

  const mqDark = matchMedia('(prefers-color-scheme: dark)');
  function applyTheme() {
    const t = prefs.theme === 'system' ? (mqDark.matches ? 'dark' : 'light') : prefs.theme;
    document.documentElement.dataset.theme = t;
    $('#theme-toggle').setAttribute('aria-label', t === 'dark' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro');
  }
  mqDark.addEventListener('change', () => prefs.theme === 'system' && applyTheme());
  $('#theme-toggle').addEventListener('click', () => {
    prefs.theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    savePrefs(); applyTheme();
  });

  /* ---------------- Menú lateral móvil ---------------- */

  const sidebar = $('#sidebar');
  const scrim = $('#scrim');
  const menuBtn = $('#menu-btn');
  const openSidebar = () => { sidebar.classList.add('open'); scrim.hidden = false; menuBtn.setAttribute('aria-expanded', 'true'); $('.nav a', sidebar)?.focus(); };
  const closeSidebar = () => { sidebar.classList.remove('open'); scrim.hidden = true; menuBtn.setAttribute('aria-expanded', 'false'); };
  menuBtn.addEventListener('click', openSidebar);
  $('#sidebar-close').addEventListener('click', closeSidebar);
  scrim.addEventListener('click', closeSidebar);
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && sidebar.classList.contains('open')) { closeSidebar(); menuBtn.focus(); } });

  /* ---------------- Enrutador ---------------- */

  const routes = {
    inicio: { title: 'Inicio', render: viewHome },
    asistente: { title: 'Asistente IA', render: viewChat },
    noticias: { title: 'Noticias internacionales', render: viewNews },
    geopolitica: { title: 'Geopolítica', render: viewGeo },
    historia: { title: 'Historia', render: viewHistory },
    filosofia: { title: 'Filosofía', render: viewPhilosophy },
    verificacion: { title: 'Verificación de noticias', render: viewVerify },
    guardados: { title: 'Noticias guardadas', render: viewSaved },
    alertas: { title: 'Alertas personalizadas', render: viewAlerts },
    configuracion: { title: 'Configuración', render: viewSettings },
  };

  function router() {
    const key = location.hash.replace(/^#/, '') || 'inicio';
    const route = routes[key] || routes.inicio;
    registry.clear();
    clearDemo();
    if (prefs.demo === 'on') markDemo();
    $$('.nav a').forEach((a) => (a.dataset.route === key ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
    $('#topbar-title').textContent = route.title;
    document.title = `${route.title} · El Observador IA`;
    closeSidebar();
    const view = $('#view');
    view.style.animation = 'none'; void view.offsetWidth; view.style.animation = '';
    window.scrollTo({ top: 0 });
    route.render(view);
  }

  async function pingApi() {
    if (prefs.demo === 'on') { setConnection('offline'); return; }
    try { await api('/news/categories', { timeout: 8000 }); } catch { /* setConnection ya refleja el estado */ }
  }

  window.addEventListener('hashchange', router);
  applyTheme();
  router();
  pingApi();
})();
