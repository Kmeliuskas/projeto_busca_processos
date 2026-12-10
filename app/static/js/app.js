const state = {
  page: 1,
  pageSize: 24,
  category: '',
  searchCenter: { lat: -23.5505, lon: -46.6333, uf: 'SP', label: 'São Paulo - SP' },
  radarScope: 'radius',
  radarCenter: { lat: -23.5505, lon: -46.6333, uf: 'SP', label: 'São Paulo - SP' },
  soundEnabled: true,
  nextScanAt: null,
  unreadAlerts: 0,
  currentModalVacancy: null,
  lastBannerVacancyId: null,
  radarMap: null,
  radarMarker: null,
  radarCircle: null,
};

const EDU_LABELS = {
  fundamental: 'Fundamental',
  medio: 'Médio',
  tecnico: 'Técnico',
  superior: 'Superior',
  todos: 'Vários níveis',
  nao_informado: 'Não informado',
};

const SOURCE_LABELS = {
  pci_concursos: 'PCI Concursos',
  concursos_brasil: 'Concursos no Brasil',
  querido_diario: 'Querido Diário',
};

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function playAlertChime() {
  if (!state.soundEnabled) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(660, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(880, ctx.currentTime + 0.14);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.36);
  } catch (_) {}
}

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(txt || `HTTP ${res.status}`);
  }
  return res.json();
}

// --- TABS ---
function switchTab(tabName) {
  document.querySelectorAll('.nav-tab').forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle('active', active);
    btn.classList.toggle('border-emerald-400', active);
    btn.classList.toggle('text-emerald-400', active);
    btn.classList.toggle('border-transparent', !active);
    btn.classList.toggle('text-slate-400', !active);
  });
  document.querySelectorAll('.tab-panel').forEach((panel) => {
    panel.classList.toggle('hidden', panel.id !== `tab-${tabName}`);
  });
  if (tabName === 'radars') {
    initRadarMap();
    setTimeout(() => state.radarMap && state.radarMap.invalidateSize(), 150);
    loadRadars();
  } else if (tabName === 'alerts') {
    state.unreadAlerts = 0;
    updateAlertsBadge();
    loadAlerts();
  } else if (tabName === 'settings') {
    loadSettings();
    loadStatus();
  }
}

function updateAlertsBadge() {
  const badge = document.getElementById('alerts-badge');
  if (state.unreadAlerts > 0) {
    badge.textContent = state.unreadAlerts;
    badge.classList.remove('hidden');
  } else {
    badge.classList.add('hidden');
  }
}

// --- GEO AUTOCOMPLETE ---
function setupPlaceAutocomplete(inputId, resultsId, onSelect) {
  const input = document.getElementById(inputId);
  const box = document.getElementById(resultsId);
  let timer = null;

  input.addEventListener('input', () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) {
      box.classList.add('hidden');
      return;
    }
    timer = setTimeout(async () => {
      try {
        const items = await api(`/api/geo/search?q=${encodeURIComponent(q)}&global_mode=true`);
        if (!items.length) {
          box.classList.add('hidden');
          return;
        }
        box.innerHTML = items
          .map(
            (p, i) => `
          <button type="button" data-idx="${i}" class="w-full text-left px-3 py-2 text-xs hover:bg-slate-800 border-b border-slate-800/60 flex justify-between">
            <span>${escapeHtml(p.label)}</span>
            <span class="text-slate-500">${escapeHtml(p.country)}</span>
          </button>`
          )
          .join('');
        box.classList.remove('hidden');
        box.querySelectorAll('button').forEach((btn) => {
          btn.addEventListener('click', () => {
            const chosen = items[Number(btn.dataset.idx)];
            input.value = chosen.label;
            box.classList.add('hidden');
            onSelect(chosen);
          });
        });
      } catch (_) {}
    }, 260);
  });

  document.addEventListener('click', (e) => {
    if (!box.contains(e.target) && e.target !== input) {
      box.classList.add('hidden');
    }
  });
}

// --- VACANCIES ---
async function loadVacancies() {
  const q = document.getElementById('filter-q').value.trim();
  const scope = document.getElementById('filter-scope').value;
  const edu = document.getElementById('filter-edu').value;
  const status = document.getElementById('filter-status').value;
  const minSal = document.getElementById('filter-min-salary').value;
  const source = document.getElementById('filter-source').value;

  const params = new URLSearchParams({
    page: state.page,
    page_size: state.pageSize,
    scope_mode: scope,
    status: status,
  });
  if (q) params.set('q', q);
  if (state.category) params.set('category', state.category);
  if (edu) params.set('education', edu);
  if (minSal) params.set('min_salary', minSal);
  if (source) params.set('source', source);

  if (scope === 'radius') {
    params.set('lat', state.searchCenter.lat);
    params.set('lon', state.searchCenter.lon);
    if (state.searchCenter.uf) params.set('uf', state.searchCenter.uf);
    params.set('radius_km', document.getElementById('search-radius-slider').value);
    params.set('include_national_state', document.getElementById('search-include-nat').checked);
  } else if (scope === 'states') {
    const ufVal = document.getElementById('search-uf-input').value.trim();
    if (ufVal) params.set('uf', ufVal);
    params.set('include_national_state', document.getElementById('search-state-include-nat').checked);
  }

  const data = await api(`/api/vacancies?${params.toString()}`);
  renderVacancies(data);
}

function renderVacancies(data) {
  const grid = document.getElementById('vacancies-grid');
  const totalPages = Math.max(1, Math.ceil(data.total / data.page_size));
  document.getElementById('vacancies-count-label').textContent = `${data.total} vaga(s) encontrada(s)`;
  document.getElementById('page-indicator').textContent = `Página ${data.page} de ${totalPages}`;
  document.getElementById('btn-prev-page').disabled = data.page <= 1;
  document.getElementById('btn-next-page').disabled = data.page >= totalPages;

  if (!data.items.length) {
    grid.innerHTML = `
      <div class="col-span-full rounded-2xl bg-cardbg border border-slate-800 p-8 text-center text-slate-400">
        Nenhuma vaga encontrada com esses filtros. Experimente ampliar o raio, limpar palavras-chave ou clicar em <strong>Verificar Agora</strong>.
      </div>`;
    return;
  }

  grid.innerHTML = data.items
    .map((v) => {
      const loc =
        v.scope_type === 'national'
          ? '🇧🇷 Nacional'
          : v.city && v.state_uf
          ? `${v.city}/${v.state_uf}`
          : v.state_uf || v.country || 'Global';
      const distBadge =
        v.distance_km !== null && v.distance_km !== undefined && v.scope_type === 'municipal'
          ? `<span class="text-sky-400 font-medium">• ${v.distance_km.toFixed(0)} km</span>`
          : '';
      const matchedBadges = (v.matched_radars || [])
        .map((r) => `<span class="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[11px]">🎯 ${escapeHtml(r)}</span>`)
        .join('');

      return `
      <article class="rounded-2xl bg-cardbg border border-slate-800 hover:border-slate-700 p-4 flex flex-col justify-between gap-3 transition">
        <div class="space-y-2">
          <div class="flex items-center justify-between gap-2 text-xs">
            <span class="px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 font-semibold">${escapeHtml(v.category)}</span>
            <span class="text-slate-400">${escapeHtml(loc)} ${distBadge}</span>
          </div>
          <h3 class="font-bold text-white text-sm leading-snug line-clamp-2">${escapeHtml(v.title)}</h3>
          ${v.organization && v.organization !== v.title ? `<p class="text-xs text-slate-400 truncate">${escapeHtml(v.organization)}</p>` : ''}
          <div class="flex flex-wrap gap-1.5 text-xs text-slate-300 pt-1">
            ${v.salary_text ? `<span class="px-2 py-0.5 rounded bg-slate-900 border border-slate-800">💰 ${escapeHtml(v.salary_text)}</span>` : ''}
            ${v.vacancies_text || v.vacancies_count ? `<span class="px-2 py-0.5 rounded bg-slate-900 border border-slate-800">👥 ${escapeHtml(v.vacancies_text || v.vacancies_count + ' vagas')}</span>` : ''}
            <span class="px-2 py-0.5 rounded bg-slate-900 border border-slate-800">🎓 ${escapeHtml(EDU_LABELS[v.education_level] || v.education_level)}</span>
          </div>
          ${v.registration_deadline ? `<p class="text-xs text-amber-300/90">📅 Inscrições: ${escapeHtml(v.registration_deadline)}</p>` : ''}
          <p class="text-xs text-slate-400 line-clamp-3">${escapeHtml(v.summary)}</p>
          ${matchedBadges ? `<div class="flex flex-wrap gap-1 pt-1">${matchedBadges}</div>` : ''}
        </div>
        <div class="pt-3 border-t border-slate-800/80 flex items-center justify-between gap-2">
          <div class="flex items-center gap-1">
            <button onclick="setVacancyStatus(${v.id}, '${v.status === 'favorite' ? 'new' : 'favorite'}')" title="Favoritar"
              class="px-2 py-1 rounded-lg text-xs ${v.status === 'favorite' ? 'bg-amber-500/25 text-amber-300' : 'bg-slate-900 text-slate-400 hover:text-amber-300'}">⭐</button>
            <button onclick="setVacancyStatus(${v.id}, '${v.status === 'applied' ? 'new' : 'applied'}')" title="Marcar como inscrito"
              class="px-2 py-1 rounded-lg text-xs ${v.status === 'applied' ? 'bg-emerald-500/25 text-emerald-300' : 'bg-slate-900 text-slate-400 hover:text-emerald-300'}">✅</button>
            <button onclick="setVacancyStatus(${v.id}, 'ignored')" title="Ignorar vaga"
              class="px-2 py-1 rounded-lg text-xs bg-slate-900 text-slate-400 hover:text-rose-400">🚫</button>
          </div>
          <div class="flex items-center gap-2">
            <span class="text-[11px] text-slate-500">${escapeHtml(SOURCE_LABELS[v.source] || v.source)}</span>
            <button onclick="openVacancyModal(${v.id})" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-emerald-600 text-xs font-semibold text-white transition">Detalhes</button>
          </div>
        </div>
      </article>`;
    })
    .join('');
}

window.setVacancyStatus = async (id, newStatus) => {
  await api(`/api/vacancies/${id}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status: newStatus }),
  });
  await loadVacancies();
  if (state.currentModalVacancy && state.currentModalVacancy.id === id) {
    document.getElementById('vacancy-modal').classList.add('hidden');
  }
};

window.openVacancyModal = async (id) => {
  const v = await api(`/api/vacancies/${id}`);
  state.currentModalVacancy = v;
  document.getElementById('modal-cat').textContent = v.category;
  document.getElementById('modal-title').textContent = v.title;
  document.getElementById('modal-org').textContent = v.organization || '';

  const loc =
    v.scope_type === 'national'
      ? 'Abrangência Nacional (Brasil)'
      : v.city && v.state_uf
      ? `${v.city}/${v.state_uf}`
      : v.state_uf || v.country;
  const metaItems = [
    ['Localização', loc],
    ['Salário', v.salary_text || 'Ver edital'],
    ['Vagas', v.vacancies_text || (v.vacancies_count ? `${v.vacancies_count} vagas` : 'Ver edital')],
    ['Escolaridade', EDU_LABELS[v.education_level] || v.education_level],
    ['Inscrições', v.registration_deadline || 'Ver edital'],
    ['Fonte', SOURCE_LABELS[v.source] || v.source],
  ];
  if (v.roles_text) metaItems.push(['Cargos', v.roles_text]);
  if (v.banca) metaItems.push(['Banca', v.banca]);

  document.getElementById('modal-meta').innerHTML = metaItems
    .map(
      ([k, val]) => `
    <div class="rounded-lg bg-slate-900 border border-slate-800 p-2">
      <div class="text-slate-400 text-[11px]">${escapeHtml(k)}</div>
      <div class="text-white font-semibold mt-0.5">${escapeHtml(val)}</div>
    </div>`
    )
    .join('');

  document.getElementById('modal-summary').textContent = v.summary || 'Sem resumo adicional.';
  document.getElementById('modal-radars').innerHTML = (v.matched_radars || [])
    .map((r) => `<span class="px-2.5 py-1 rounded-full bg-emerald-500/20 text-emerald-300 text-xs">🎯 Match no Radar: ${escapeHtml(r)}</span>`)
    .join('');

  const editalLink = document.getElementById('modal-edital-link');
  if (v.edital_url) {
    editalLink.href = v.edital_url;
    editalLink.classList.remove('hidden');
  } else {
    editalLink.classList.add('hidden');
  }
  document.getElementById('modal-ext-link').href = v.external_url;
  document.getElementById('vacancy-modal').classList.remove('hidden');
};

// --- RADARS & LEAFLET MAP ---
function initRadarMap() {
  if (state.radarMap || typeof L === 'undefined') return;
  const map = L.map('radar-map').setView([state.radarCenter.lat, state.radarCenter.lon], 9);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap',
  }).addTo(map);

  const marker = L.marker([state.radarCenter.lat, state.radarCenter.lon], { draggable: true }).addTo(map);
  const radiusKm = Number(document.getElementById('radar-radius-slider').value);
  const circle = L.circle([state.radarCenter.lat, state.radarCenter.lon], {
    radius: radiusKm * 1000,
    color: '#10b981',
    fillColor: '#10b981',
    fillOpacity: 0.15,
  }).addTo(map);

  function moveCenter(lat, lon, label = '') {
    state.radarCenter.lat = lat;
    state.radarCenter.lon = lon;
    if (label) {
      state.radarCenter.label = label;
      document.getElementById('radar-place-input').value = label;
    }
    marker.setLatLng([lat, lon]);
    circle.setLatLng([lat, lon]);
  }

  map.on('click', (e) => {
    moveCenter(e.latlng.lat, e.latlng.lng, `${e.latlng.lat.toFixed(3)}, ${e.latlng.lng.toFixed(3)}`);
    state.radarCenter.uf = null;
  });
  marker.on('dragend', () => {
    const pos = marker.getLatLng();
    moveCenter(pos.lat, pos.lng, `${pos.lat.toFixed(3)}, ${pos.lng.toFixed(3)}`);
    state.radarCenter.uf = null;
  });

  state.radarMap = map;
  state.radarMarker = marker;
  state.radarCircle = circle;
}

function updateRadarMapCircle() {
  const km = Number(document.getElementById('radar-radius-slider').value);
  document.getElementById('radar-radius-val').textContent = `${km} km`;
  if (state.radarMarker && state.radarCircle && state.radarMap) {
    state.radarMarker.setLatLng([state.radarCenter.lat, state.radarCenter.lon]);
    state.radarCircle.setLatLng([state.radarCenter.lat, state.radarCenter.lon]);
    state.radarCircle.setRadius(km * 1000);
    state.radarMap.fitBounds(state.radarCircle.getBounds(), { padding: [20, 20] });
  }
}

function setRadarScope(scope) {
  state.radarScope = scope;
  document.querySelectorAll('.radar-scope-btn').forEach((btn) => {
    const active = btn.dataset.scope === scope;
    btn.classList.toggle('active', active);
    btn.classList.toggle('border-emerald-500', active);
    btn.classList.toggle('bg-emerald-500/15', active);
    btn.classList.toggle('text-emerald-300', active);
    btn.classList.toggle('border-slate-700', !active);
    btn.classList.toggle('bg-slate-900', !active);
    btn.classList.toggle('text-slate-300', !active);
  });
  document.getElementById('radar-radius-panel').classList.toggle('hidden', scope !== 'radius');
  document.getElementById('radar-states-panel').classList.toggle('hidden', scope !== 'states');
  document.getElementById('radar-global-panel').classList.toggle('hidden', scope !== 'global');
  if (scope === 'radius' && state.radarMap) {
    setTimeout(() => state.radarMap.invalidateSize(), 120);
  }
}

async function loadRadars() {
  const radars = await api('/api/radars');
  const list = document.getElementById('radars-list');
  if (!radars.length) {
    list.innerHTML = `<div class="rounded-2xl bg-cardbg border border-slate-800 p-6 text-center text-xs text-slate-400">Nenhum Radar criado ainda. Configure o primeiro ao lado para receber alertas automáticos!</div>`;
    return;
  }
  list.innerHTML = radars
    .map((r) => {
      const kws = r.keywords.length ? r.keywords.join(', ') : 'Qualquer vaga';
      const cats = r.categories.length ? r.categories.join(', ') : 'Todas categorias';
      let scopeDesc = '🌍 Mundo Todo';
      if (r.scope_mode === 'states') {
        scopeDesc = `🗺️ Estados: ${r.target_states.join(', ') || 'Todos'}`;
      } else if (r.scope_mode === 'radius') {
        scopeDesc = `📍 Raio ${Math.round(r.radius_km)} km de ${r.center_label || 'ponto no mapa'}${r.include_national_state ? ' + Nac/Est' : ' (estrito)'}`;
      }
      return `
      <div class="rounded-2xl bg-cardbg border ${r.active ? 'border-emerald-500/35' : 'border-slate-800 opacity-75'} p-4 space-y-2.5">
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="flex items-center gap-2">
              <span class="w-2.5 h-2.5 rounded-full ${r.active ? 'bg-emerald-400' : 'bg-slate-500'}"></span>
              <h3 class="font-bold text-white text-sm">${escapeHtml(r.name)}</h3>
            </div>
            <p class="text-xs text-slate-400 mt-1">${escapeHtml(scopeDesc)}</p>
          </div>
          <span class="px-2.5 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-xs text-emerald-400 font-semibold">${r.match_count} matches</span>
        </div>
        <div class="text-xs text-slate-300 space-y-1">
          <p><span class="text-slate-400">Termos:</span> ${escapeHtml(kws)}</p>
          <p><span class="text-slate-400">Categorias:</span> ${escapeHtml(cats)}</p>
        </div>
        <div class="flex items-center justify-end gap-2 pt-2 border-t border-slate-800 text-xs">
          <button onclick="toggleRadar(${r.id})" class="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700">${r.active ? '⏸️ Pausar' : '▶️ Ativar'}</button>
          <button onclick='editRadar(${JSON.stringify(r)})' class="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700">✏️ Editar</button>
          <button onclick="deleteRadar(${r.id})" class="px-2.5 py-1 rounded-lg bg-rose-950/60 hover:bg-rose-800 text-rose-300">🗑️ Excluir</button>
        </div>
      </div>`;
    })
    .join('');
}

window.toggleRadar = async (id) => {
  await api(`/api/radars/${id}/toggle`, { method: 'POST' });
  await loadRadars();
  await loadStatus();
};

window.deleteRadar = async (id) => {
  if (!confirm('Deseja excluir este Radar?')) return;
  await api(`/api/radars/${id}`, { method: 'DELETE' });
  await loadRadars();
  await loadStatus();
};

window.editRadar = (r) => {
  document.getElementById('radar-id').value = r.id;
  document.getElementById('radar-form-title').textContent = `✏️ Editando Radar: ${r.name}`;
  document.getElementById('btn-radar-reset').classList.remove('hidden');
  document.getElementById('radar-name').value = r.name;
  document.getElementById('radar-keywords').value = (r.keywords || []).join(', ');
  document.getElementById('radar-min-salary').value = r.min_salary || '';

  document.querySelectorAll('#radar-categories input').forEach((cb) => {
    cb.checked = (r.categories || []).includes(cb.value);
  });
  document.querySelectorAll('#radar-education input').forEach((cb) => {
    cb.checked = (r.education_levels || []).includes(cb.value);
  });

  setRadarScope(r.scope_mode);
  if (r.scope_mode === 'radius') {
    state.radarCenter = {
      lat: r.center_lat || -23.5505,
      lon: r.center_lon || -46.6333,
      uf: r.center_uf || null,
      label: r.center_label || '',
    };
    document.getElementById('radar-place-input').value = r.center_label || '';
    document.getElementById('radar-radius-slider').value = r.radius_km || 50;
    document.getElementById('radar-include-nat').checked = !!r.include_national_state;
    updateRadarMapCircle();
  } else if (r.scope_mode === 'states') {
    document.getElementById('radar-target-states').value = (r.target_states || []).join(', ');
    document.getElementById('radar-states-include-nat').checked = !!r.include_national_state;
  }
};

function resetRadarForm() {
  document.getElementById('radar-id').value = '';
  document.getElementById('radar-form-title').textContent = '🎯 Criar Novo Radar de Monitoramento';
  document.getElementById('btn-radar-reset').classList.add('hidden');
  document.getElementById('radar-form').reset();
  document.getElementById('radar-radius-slider').value = 50;
  document.getElementById('radar-radius-val').textContent = '50 km';
  document.getElementById('radar-include-nat').checked = true;
  setRadarScope('radius');
}

// --- ALERTS ---
async function loadAlerts() {
  const alerts = await api('/api/alerts?limit=60');
  const box = document.getElementById('alerts-list');
  if (!alerts.length) {
    box.innerHTML = `<div class="rounded-2xl bg-cardbg border border-slate-800 p-8 text-center text-slate-400 text-sm">Nenhum alerta registrado ainda. Crie um Radar para começar a vigiar!</div>`;
    return;
  }
  box.innerHTML = alerts
    .map((a) => {
      const when = new Date(a.created_at).toLocaleString('pt-BR');
      const loc = a.vacancy_city && a.vacancy_uf ? `${a.vacancy_city}/${a.vacancy_uf}` : a.vacancy_uf || 'Nacional';
      const dist = a.distance_km !== null && a.distance_km !== undefined ? ` • ${a.distance_km.toFixed(0)} km` : '';
      return `
      <div class="rounded-xl bg-cardbg border ${a.is_baseline ? 'border-slate-800' : 'border-emerald-500/40'} p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div class="space-y-1">
          <div class="flex flex-wrap items-center gap-2 text-xs">
            <span class="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 font-semibold">🎯 ${escapeHtml(a.radar_name)}</span>
            ${a.is_baseline ? '<span class="px-2 py-0.5 rounded bg-slate-800 text-slate-400">Carga inicial</span>' : '<span class="px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 font-semibold">AO VIVO</span>'}
            ${a.telegram_sent ? '<span class="px-2 py-0.5 rounded bg-sky-500/15 text-sky-300">✈️ Telegram OK</span>' : ''}
            <span class="text-slate-500">${escapeHtml(when)}</span>
          </div>
          <p class="text-sm font-semibold text-white">${escapeHtml(a.message)}</p>
          <p class="text-xs text-slate-400">${escapeHtml(a.vacancy_category)} • ${escapeHtml(loc)}${escapeHtml(dist)} ${a.vacancy_salary_text ? '• ' + escapeHtml(a.vacancy_salary_text) : ''}</p>
        </div>
        <button onclick="openVacancyModal(${a.vacancy_id})" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-emerald-600 text-xs font-semibold text-white">Ver Vaga</button>
      </div>`;
    })
    .join('');
}

// --- SETTINGS & STATUS ---
async function loadSettings() {
  const cfg = await api('/api/settings');
  document.getElementById('cfg-tg-token').value = cfg.telegram_bot_token_masked || '';
  document.getElementById('cfg-tg-chat').value = cfg.telegram_chat_id || '';
  document.getElementById('cfg-interval').value = cfg.scan_interval_minutes || 15;
  document.getElementById('cfg-pci').checked = cfg.enable_pci;
  document.getElementById('cfg-cb').checked = cfg.enable_concursos_brasil;
  document.getElementById('cfg-qd').checked = cfg.enable_querido_diario;
  document.getElementById('cfg-tg-status').textContent = cfg.telegram_configured
    ? `Status: Token salvo (${cfg.telegram_bot_token_masked})`
    : 'Status: Nenhum token configurado ainda';
}

async function loadStatus() {
  const st = await api('/api/status');
  document.getElementById('stat-vacancies').textContent = st.total_vacancies;
  document.getElementById('stat-radars').textContent = st.active_radars;
  state.nextScanAt = st.next_scan_at ? new Date(st.next_scan_at) : null;

  const scanBtn = document.getElementById('btn-scan-now');
  document.getElementById('scan-label').textContent = st.is_scanning ? 'Varrendo...' : 'Verificar Agora';
  scanBtn.disabled = st.is_scanning;

  const connBox = document.getElementById('connectors-status-list');
  if (connBox) {
    connBox.innerHTML = st.connectors
      .map(
        (c) => `
      <div class="p-2.5 rounded-xl bg-slate-900 border border-slate-800 flex items-center justify-between gap-2">
        <div>
          <div class="font-semibold text-white">${escapeHtml(c.name)}</div>
          <div class="text-slate-400 text-[11px]">${escapeHtml(c.region)}</div>
        </div>
        <span class="px-2 py-0.5 rounded-full text-[11px] ${c.enabled ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'}">${c.enabled ? 'Ativo' : 'Desligado'}</span>
      </div>`
      )
      .join('');
  }

  const histBox = document.getElementById('scan-history-list');
  if (histBox) {
    histBox.innerHTML = st.recent_scans.length
      ? st.recent_scans
          .map((s) => {
            const dt = new Date(s.started_at).toLocaleTimeString('pt-BR');
            return `
          <div class="p-2 rounded-lg bg-slate-900 border border-slate-800 flex items-center justify-between">
            <span>${escapeHtml(dt)} — <strong>${s.vacancies_found}</strong> lidas (${s.new_vacancies} novas, ${s.alerts_triggered} alertas)</span>
            <span class="${s.status === 'completed' ? 'text-emerald-400' : 'text-amber-400'}">${escapeHtml(s.status)}</span>
          </div>`;
          })
          .join('')
      : '<p class="text-slate-500">Nenhuma varredura concluída ainda.</p>';
  }
}

function startCountdownTimer() {
  setInterval(() => {
    const el = document.getElementById('stat-next-scan');
    if (!state.nextScanAt) {
      el.textContent = '--:--';
      return;
    }
    const diff = Math.max(0, Math.floor((state.nextScanAt.getTime() - Date.now()) / 1000));
    const min = String(Math.floor(diff / 60)).padStart(2, '0');
    const sec = String(diff % 60).padStart(2, '0');
    el.textContent = `${min}:${sec}`;
  }, 1000);
}

// --- SSE AO VIVO ---
function connectSSE() {
  const pill = document.getElementById('live-pill');
  const es = new EventSource('/api/events');

  es.addEventListener('connected', () => {
    pill.classList.remove('bg-amber-500/15', 'text-amber-400');
    pill.classList.add('bg-emerald-500/15', 'text-emerald-400');
  });

  es.addEventListener('scan_started', () => {
    document.getElementById('scan-label').textContent = 'Varrendo...';
    document.getElementById('btn-scan-now').disabled = true;
  });

  es.addEventListener('scan_completed', async () => {
    await loadStatus();
    await loadVacancies();
  });

  es.addEventListener('vacancy_updated', async () => {
    await loadVacancies();
  });

  es.addEventListener('new_vacancy_match', async (ev) => {
    const payload = JSON.parse(ev.data).data;
    state.unreadAlerts += 1;
    updateAlertsBadge();

    state.lastBannerVacancyId = payload.vacancy_id;
    document.getElementById('live-banner-title').textContent = payload.message;
    document.getElementById('live-banner-sub').textContent = `Radar: ${payload.radar_name} • ${payload.category}${payload.city ? ' • ' + payload.city + '/' + payload.state_uf : ''}`;
    document.getElementById('live-alert-banner').classList.remove('hidden');

    playAlertChime();
    if ('Notification' in window && Notification.permission === 'granted') {
      new Notification('RadarConcursos — Nova Vaga!', { body: payload.message });
    }
    await loadVacancies();
    await loadAlerts();
  });

  es.onerror = () => {
    pill.classList.remove('bg-emerald-500/15', 'text-emerald-400');
    pill.classList.add('bg-amber-500/15', 'text-amber-400');
  };
}

// --- EVENT LISTENERS ---
document.addEventListener('DOMContentLoaded', async () => {
  document.querySelectorAll('.nav-tab').forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });

  // Filtros de vagas
  let qTimer = null;
  document.getElementById('filter-q').addEventListener('input', () => {
    clearTimeout(qTimer);
    qTimer = setTimeout(() => {
      state.page = 1;
      loadVacancies();
    }, 250);
  });

  ['filter-edu', 'filter-status', 'filter-min-salary', 'filter-source', 'search-uf-input', 'search-include-nat', 'search-state-include-nat'].forEach((id) => {
    document.getElementById(id).addEventListener('change', () => {
      state.page = 1;
      loadVacancies();
    });
  });

  document.getElementById('filter-scope').addEventListener('change', (e) => {
    const v = e.target.value;
    document.getElementById('search-radius-box').classList.toggle('hidden', v !== 'radius');
    document.getElementById('search-state-box').classList.toggle('hidden', v !== 'states');
    state.page = 1;
    loadVacancies();
  });

  document.getElementById('search-radius-slider').addEventListener('input', (e) => {
    document.getElementById('search-radius-val').textContent = `${e.target.value} km`;
  });
  document.getElementById('search-radius-slider').addEventListener('change', () => {
    state.page = 1;
    loadVacancies();
  });

  document.querySelectorAll('.cat-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      document.querySelectorAll('.cat-chip').forEach((c) => {
        c.classList.remove('active', 'bg-emerald-600', 'text-white');
        c.classList.add('bg-slate-800', 'text-slate-300');
      });
      chip.classList.add('active', 'bg-emerald-600', 'text-white');
      chip.classList.remove('bg-slate-800', 'text-slate-300');
      state.category = chip.dataset.cat;
      state.page = 1;
      loadVacancies();
    });
  });

  document.getElementById('btn-prev-page').addEventListener('click', () => {
    if (state.page > 1) {
      state.page -= 1;
      loadVacancies();
    }
  });
  document.getElementById('btn-next-page').addEventListener('click', () => {
    state.page += 1;
    loadVacancies();
  });

  // Autocomplete lugares
  setupPlaceAutocomplete('search-place-input', 'search-place-results', (p) => {
    state.searchCenter = { lat: p.lat, lon: p.lon, uf: p.uf, label: p.label };
    state.page = 1;
    loadVacancies();
  });
  setupPlaceAutocomplete('radar-place-input', 'radar-place-results', (p) => {
    state.radarCenter = { lat: p.lat, lon: p.lon, uf: p.uf, label: p.label };
    updateRadarMapCircle();
  });

  // GPS
  document.getElementById('btn-use-my-loc-search').addEventListener('click', () => {
    navigator.geolocation?.getCurrentPosition((pos) => {
      state.searchCenter = { lat: pos.coords.latitude, lon: pos.coords.longitude, uf: null, label: 'Minha localização GPS' };
      document.getElementById('search-place-input').value = 'Minha localização GPS';
      state.page = 1;
      loadVacancies();
    });
  });
  document.getElementById('btn-radar-gps').addEventListener('click', () => {
    navigator.geolocation?.getCurrentPosition((pos) => {
      state.radarCenter = { lat: pos.coords.latitude, lon: pos.coords.longitude, uf: null, label: 'Minha localização GPS' };
      document.getElementById('radar-place-input').value = 'Minha localização GPS';
      updateRadarMapCircle();
    });
  });

  // Radar form
  document.querySelectorAll('.radar-scope-btn').forEach((btn) => {
    btn.addEventListener('click', () => setRadarScope(btn.dataset.scope));
  });
  document.getElementById('radar-radius-slider').addEventListener('input', updateRadarMapCircle);
  document.getElementById('btn-radar-reset').addEventListener('click', resetRadarForm);

  document.getElementById('radar-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const id = document.getElementById('radar-id').value;
    const kws = document.getElementById('radar-keywords').value.split(',').map((s) => s.trim()).filter(Boolean);
    const cats = [...document.querySelectorAll('#radar-categories input:checked')].map((i) => i.value);
    const edus = [...document.querySelectorAll('#radar-education input:checked')].map((i) => i.value);
    const minSalRaw = document.getElementById('radar-min-salary').value;

    const payload = {
      name: document.getElementById('radar-name').value.trim(),
      active: true,
      keywords: kws,
      categories: cats,
      education_levels: edus,
      min_salary: minSalRaw ? Number(minSalRaw) : null,
      scope_mode: state.radarScope,
      center_label: state.radarCenter.label || document.getElementById('radar-place-input').value.trim(),
      center_lat: state.radarCenter.lat,
      center_lon: state.radarCenter.lon,
      center_uf: state.radarCenter.uf,
      radius_km: Number(document.getElementById('radar-radius-slider').value),
      include_national_state:
        state.radarScope === 'states'
          ? document.getElementById('radar-states-include-nat').checked
          : document.getElementById('radar-include-nat').checked,
      target_states: document.getElementById('radar-target-states').value.split(',').map((s) => s.trim().toUpperCase()).filter(Boolean),
    };

    if (id) {
      await api(`/api/radars/${id}`, { method: 'PUT', body: JSON.stringify(payload) });
    } else {
      await api('/api/radars', { method: 'POST', body: JSON.stringify(payload) });
    }
    resetRadarForm();
    await loadRadars();
    await loadStatus();
    await loadVacancies();
  });

  // Settings form
  document.getElementById('settings-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fb = document.getElementById('cfg-feedback');
    try {
      await api('/api/settings', {
        method: 'PUT',
        body: JSON.stringify({
          telegram_bot_token: document.getElementById('cfg-tg-token').value.trim(),
          telegram_chat_id: document.getElementById('cfg-tg-chat').value.trim(),
          scan_interval_minutes: Number(document.getElementById('cfg-interval').value || 15),
          enable_pci: document.getElementById('cfg-pci').checked,
          enable_concursos_brasil: document.getElementById('cfg-cb').checked,
          enable_querido_diario: document.getElementById('cfg-qd').checked,
        }),
      });
      fb.className = 'text-xs text-emerald-400';
      fb.textContent = '✅ Configurações salvas e monitor atualizado!';
      await loadSettings();
      await loadStatus();
    } catch (err) {
      fb.className = 'text-xs text-rose-400';
      fb.textContent = `❌ Erro ao salvar: ${err.message}`;
    }
  });

  document.getElementById('btn-test-telegram').addEventListener('click', async () => {
    const fb = document.getElementById('cfg-feedback');
    fb.className = 'text-xs text-slate-300';
    fb.textContent = 'Enviando mensagem de teste...';
    const res = await api('/api/settings/telegram/test', {
      method: 'POST',
      body: JSON.stringify({
        telegram_bot_token: document.getElementById('cfg-tg-token').value.trim(),
        telegram_chat_id: document.getElementById('cfg-tg-chat').value.trim(),
      }),
    });
    fb.className = res.ok ? 'text-xs text-emerald-400' : 'text-xs text-rose-400';
    fb.textContent = res.message;
  });

  // Header actions
  document.getElementById('btn-scan-now').addEventListener('click', async () => {
    await api('/api/scan', { method: 'POST' });
    await loadStatus();
  });
  document.getElementById('btn-refresh-alerts').addEventListener('click', loadAlerts);
  document.getElementById('btn-sound-toggle').addEventListener('click', (e) => {
    state.soundEnabled = !state.soundEnabled;
    e.target.textContent = state.soundEnabled ? '🔔 Som ON' : '🔕 Som OFF';
  });
  document.getElementById('btn-notify-perm').addEventListener('click', async (e) => {
    if ('Notification' in window) {
      const perm = await Notification.requestPermission();
      e.target.textContent = perm === 'granted' ? '🖥️ Notificações ON' : '🖥️ Bloqueada';
    }
  });

  // Live banner & Modal
  document.getElementById('live-banner-close').addEventListener('click', () => {
    document.getElementById('live-alert-banner').classList.add('hidden');
  });
  document.getElementById('live-banner-open').addEventListener('click', () => {
    if (state.lastBannerVacancyId) openVacancyModal(state.lastBannerVacancyId);
  });
  document.getElementById('modal-close').addEventListener('click', () => {
    document.getElementById('vacancy-modal').classList.add('hidden');
  });
  document.querySelectorAll('.modal-status-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (state.currentModalVacancy) {
        setVacancyStatus(state.currentModalVacancy.id, btn.dataset.modalStatus);
      }
    });
  });

  connectSSE();
  startCountdownTimer();
  await Promise.all([loadStatus(), loadVacancies()]);
});
