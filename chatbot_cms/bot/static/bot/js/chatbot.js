/**
 * CHATBOT INSTITUCIONAL WHATSAPP — CÍRCULO MÉDICO DE SALTA (Django SPA)
 * Incluye: Dashboard, Simulador Interactivo WhatsApp (Listas + Botones + JSON Meta),
 * Derivaciones/Tickets con control de ventana 24h, Flujos, Padrón y Seguridad API.
 */

const BotApp = {
  user: null,
  activeTab: 'dashboard',
  contenidosCache: [],
  simHistory: [],
};

// =====================================================================
// UTILIDADES DE SEGURIDAD (CSRF + JWT BEARER)
// =====================================================================

function getCsrfToken() {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : '';
}

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  const jwt = sessionStorage.getItem('cms_jwt_access');
  if (jwt) headers['Authorization'] = `Bearer ${jwt}`;

  const method = (options.method || 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers['X-CSRFToken'] = getCsrfToken();
    if (!headers['Content-Type'] && !(options.body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
    }
  }

  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) {
    sessionStorage.removeItem('cms_jwt_access');
    window.location.href = '/login/';
    throw new Error('Sesión expirada');
  }
  return res;
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text || '';
  return div.innerHTML;
}

// =====================================================================
// INICIALIZACIÓN
// =====================================================================

document.addEventListener('DOMContentLoaded', async () => {
  initTheme();
  initNav();
  initModals();

  try {
    const res = await apiFetch('/api/auth/me');
    if (!res.ok) {
      window.location.href = '/login/';
      return;
    }
    BotApp.user = await res.json();
    renderUserCard(BotApp.user);
  } catch {
    return;
  }

  await cargarDashboard();
});

function initTheme() {
  const saved = localStorage.getItem('cirmedsa_theme') || 'light';
  document.documentElement.setAttribute('data-theme', saved);
  updateThemeIcon(saved);
  const btn = document.getElementById('btn-toggle-theme');
  if (btn) {
    btn.addEventListener('click', () => {
      const curr = document.documentElement.getAttribute('data-theme');
      const next = curr === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      localStorage.setItem('cirmedsa_theme', next);
      updateThemeIcon(next);
    });
  }
}

function updateThemeIcon(theme) {
  const icon = document.getElementById('theme-icon');
  if (icon) icon.className = theme === 'dark' ? 'fas fa-sun' : 'fas fa-moon';
}

function renderUserCard(u) {
  document.getElementById('user-display-name').textContent = u.nombre;
  document.getElementById('user-display-role').textContent = u.rol;
  const initials = (u.nombre || 'CM').split(' ').map(x => x[0]).slice(0, 2).join('').toUpperCase();
  document.getElementById('user-avatar-initials').textContent = initials;
  if (u.rol !== 'ADMIN') {
    const navSec = document.getElementById('nav-item-seguridad');
    if (navSec) navSec.style.display = 'none';
  }
}

function initNav() {
  document.querySelectorAll('.nav-item').forEach(el => {
    el.addEventListener('click', (e) => {
      e.preventDefault();
      cambiarSeccion(el.getAttribute('data-tab'));
    });
  });

  const btnLogout = document.getElementById('btn-logout');
  if (btnLogout) {
    btnLogout.addEventListener('click', async () => {
      try { await apiFetch('/api/auth/logout', { method: 'POST' }); } catch {}
      sessionStorage.removeItem('cms_jwt_access');
      sessionStorage.removeItem('cms_jwt_refresh');
      window.location.href = '/login/';
    });
  }
}

function cambiarSeccion(tab) {
  BotApp.activeTab = tab;
  document.querySelectorAll('.nav-item').forEach(n => n.classList.toggle('active', n.getAttribute('data-tab') === tab));
  document.querySelectorAll('.view-section').forEach(s => s.classList.remove('active'));
  const target = document.getElementById(`section-${tab}`);
  if (target) target.classList.add('active');

  if (tab === 'dashboard') cargarDashboard();
  else if (tab === 'tickets') cargarTickets();
  else if (tab === 'conversaciones') cargarConversaciones();
  else if (tab === 'flujos') cargarFlujos();
  else if (tab === 'socios') cargarSocios();
  else if (tab === 'seguridad') cargarSeguridad();
}

function initModals() {
  document.querySelectorAll('.modal-overlay').forEach(ov => {
    ov.addEventListener('click', (e) => { if (e.target === ov) ov.classList.remove('active'); });
  });
}
function abrirModal(id) { document.getElementById(id)?.classList.add('active'); }
function cerrarModal(id) { document.getElementById(id)?.classList.remove('active'); }

// =====================================================================
// 1. DASHBOARD
// =====================================================================

async function cargarDashboard() {
  const res = await apiFetch('/api/dashboard/metricas');
  if (!res.ok) return;
  const data = await res.json();
  const k = data.kpis;

  document.getElementById('kpi-verificados').textContent = k.socios_verificados;
  document.getElementById('kpi-total-conv').textContent = k.total_conversaciones;
  document.getElementById('kpi-respuestas-bot').textContent = k.respuestas_bot;
  document.getElementById('kpi-ventanas').textContent = k.ventanas_24h_activas;
  document.getElementById('kpi-tickets-pend').textContent = k.tickets_pendientes;
  document.getElementById('kpi-tickets-alta').textContent = k.tickets_prioridad_alta;
  document.getElementById('kpi-satisfaccion').textContent = `${k.tasa_satisfaccion}%`;
  document.getElementById('kpi-enc-detalle').textContent =
    `${k.encuestas.total} encuestas (${k.encuestas.excelente} Exc / ${k.encuestas.regular} Reg / ${k.encuestas.mala} Mala)`;

  const badgeSidebar = document.getElementById('badge-tickets-pendientes');
  if (badgeSidebar) {
    badgeSidebar.textContent = k.tickets_pendientes;
    badgeSidebar.style.display = k.tickets_pendientes > 0 ? 'inline-block' : 'none';
  }

  const tbody = document.getElementById('tbody-dashboard-tickets');
  if (!data.ultimos_tickets.length) {
    tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-muted">Sin derivaciones registradas aún.</td></tr>';
    return;
  }

  tbody.innerHTML = data.ultimos_tickets.map(t => `
    <tr>
      <td><strong><code>${escapeHtml(t.expediente)}</code></strong></td>
      <td><strong>${escapeHtml(t.nombre_contacto)}</strong><br><small class="text-muted">+${escapeHtml(t.wa_id)}</small></td>
      <td>${escapeHtml(t.sector_label)}</td>
      <td><span class="badge badge-${t.prioridad.toLowerCase()}">${escapeHtml(t.prioridad)}</span></td>
      <td style="max-width:260px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="${escapeHtml(t.motivo)}">${escapeHtml(t.motivo)}</td>
      <td>${t.ventana_24h ? '<span class="badge badge-acepto">⚡ 24h Activa</span>' : '<span class="badge badge-failed">🔒 >24h UTILITY</span>'}</td>
      <td><span class="badge ${t.estado === 'RESUELTO' ? 'badge-resuelto' : 'badge-sent'}">${escapeHtml(t.estado)}</span></td>
    </tr>
  `).join('');
}

// =====================================================================
// 2. SIMULADOR INTERACTIVO DEL BOT
// =====================================================================

function enviarAtajoSim(texto) {
  document.getElementById('sim-input-texto').value = texto;
  enviarMensajeSimulador();
}

async function enviarMensajeSimulador(interactiveId = '', labelVisible = '') {
  const input = document.getElementById('sim-input-texto');
  const waId = document.getElementById('sim-wa-id').value.trim() || '5493875123456';
  const texto = interactiveId ? labelVisible : input.value.trim();
  if (!texto && !interactiveId) return;

  if (!interactiveId) input.value = '';
  cerrarDrawerLista();

  appendSimBubble('incoming', texto || interactiveId, null);

  const res = await apiFetch('/api/simulador/mensaje', {
    method: 'POST',
    body: JSON.stringify({
      wa_id: waId,
      texto: texto,
      interactive_id: interactiveId,
      wa_name: 'Socio Simulador',
    }),
  });

  if (!res.ok) return;
  const data = await res.json();

  document.getElementById('sim-fsm-pill').textContent = data.estado_fsm;
  const socioEl = document.getElementById('sim-socio-status');
  if (data.identidad_verificada && data.socio) {
    socioEl.innerHTML = `<span class="badge badge-acepto"><i class="fas fa-check-circle"></i> ${escapeHtml(data.socio.nombre)} (MP ${escapeHtml(data.socio.matricula)})</span>`;
  } else {
    socioEl.innerHTML = `<span class="badge badge-sent">No validado • Estado: ${escapeHtml(data.estado_fsm)}</span>`;
  }

  let ultimoPayload = null;
  (data.respuestas || []).forEach(r => {
    appendSimBubble('outgoing', r.texto, r.payload_meta);
    ultimoPayload = r.payload_meta;
  });

  if (ultimoPayload) {
    document.getElementById('sim-meta-payload').textContent = JSON.stringify(ultimoPayload, null, 2);
  }
}

function appendSimBubble(dir, texto, payloadMeta) {
  const container = document.getElementById('sim-chat-messages');
  if (BotApp.simHistory.length === 0) container.innerHTML = '';
  BotApp.simHistory.push({ dir, texto, payloadMeta });

  const row = document.createElement('div');
  row.className = `sim-msg-row ${dir}`;

  const hora = new Date().toTimeString().slice(0, 5);
  let html = `<div class="sim-bubble">${formatWhatsAppText(texto)}<div class="sim-bubble-time">${hora}</div></div>`;

  // Si es interactive/list, agregar botón que abre el drawer nativo de Meta
  if (payloadMeta && payloadMeta.type === 'interactive' && payloadMeta.interactive?.type === 'list') {
    const btnText = payloadMeta.interactive.action?.button || 'Ver opciones';
    const idx = BotApp.simHistory.length - 1;
    html += `
      <button class="sim-list-trigger" onclick="abrirDrawerLista(${idx})">
        <i class="fas fa-list-ul"></i> ${escapeHtml(btnText)}
      </button>
    `;
  }

  // Si es interactive/button (máximo 3 botones rápidos Meta)
  if (payloadMeta && payloadMeta.type === 'interactive' && payloadMeta.interactive?.type === 'button') {
    const btns = payloadMeta.interactive.action?.buttons || [];
    html += `<div class="sim-quick-buttons">` + btns.map(b => `
      <button class="sim-reply-btn" onclick="enviarMensajeSimulador('${escapeHtml(b.reply.id)}', '${escapeHtml(b.reply.title)}')">
        ${escapeHtml(b.reply.title)}
      </button>
    `).join('') + `</div>`;
  }

  row.innerHTML = html;
  container.appendChild(row);
  container.scrollTop = container.scrollHeight;
}

function abrirDrawerLista(historyIdx) {
  const item = BotApp.simHistory[historyIdx];
  if (!item || !item.payloadMeta) return;
  const sections = item.payloadMeta.interactive?.action?.sections || [];
  const header = item.payloadMeta.interactive?.header?.text || 'Opciones del CMS';
  document.getElementById('sim-drawer-title').textContent = header;

  let rowsHtml = '';
  sections.forEach(sec => {
    (sec.rows || []).forEach(r => {
      const len = (r.title || '').length;
      rowsHtml += `
        <div class="sim-drawer-row" onclick="enviarMensajeSimulador('${escapeHtml(r.id)}', '${escapeHtml(r.title)}')">
          <div class="sim-drawer-row-title">
            <span>${escapeHtml(r.title)}</span>
            <span class="char-pill ${len > 24 ? 'over' : ''}">${len}/24</span>
          </div>
          <div class="sim-drawer-row-desc">${escapeHtml(r.description || '')}</div>
        </div>
      `;
    });
  });

  document.getElementById('sim-drawer-rows').innerHTML = rowsHtml;
  document.getElementById('sim-list-drawer').classList.add('open');
}

function cerrarDrawerLista() {
  document.getElementById('sim-list-drawer')?.classList.remove('open');
}

async function resetearSimulador() {
  const waId = document.getElementById('sim-wa-id').value.trim() || '5493875123456';
  await apiFetch('/api/simulador/reset', {
    method: 'POST',
    body: JSON.stringify({ wa_id: waId }),
  });
  BotApp.simHistory = [];
  document.getElementById('sim-chat-messages').innerHTML = `
    <div style="text-align:center; padding:24px 14px; color:#64748b; font-size:12.5px;">
      Sesión reiniciada. Escribí <strong>Hola</strong> para probar el flujo desde cero.
    </div>`;
  document.getElementById('sim-fsm-pill').textContent = 'INICIO';
  document.getElementById('sim-socio-status').textContent = 'Sin validar (requiere DNI + MP)';
  document.getElementById('sim-meta-payload').textContent = '// Sesión reiniciada.';
  cerrarDrawerLista();
}

function formatWhatsAppText(txt) {
  let s = escapeHtml(txt || '');
  s = s.replace(/\*([^*]+)\*/g, '<strong>$1</strong>');
  s = s.replace(/_([^_]+)_/g, '<em>$1</em>');
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
  return s;
}

// =====================================================================
// 3. DERIVACIONES Y TICKETS
// =====================================================================

async function cargarTickets() {
  const params = new URLSearchParams();
  const q = document.getElementById('filter-ticket-q')?.value.trim();
  const sector = document.getElementById('filter-ticket-sector')?.value;
  const estado = document.getElementById('filter-ticket-estado')?.value;
  const prioridad = document.getElementById('filter-ticket-prioridad')?.value;
  if (q) params.append('busqueda', q);
  if (sector) params.append('sector', sector);
  if (estado) params.append('estado', estado);
  if (prioridad) params.append('prioridad', prioridad);

  const res = await apiFetch(`/api/tickets?${params.toString()}`);
  if (!res.ok) return;
  const data = await res.json();
  const tbody = document.getElementById('tbody-tickets');

  if (!data.tickets.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="text-center py-4 text-muted">No se encontraron expedientes con esos filtros.</td></tr>';
    return;
  }

  tbody.innerHTML = data.tickets.map(t => `
    <tr>
      <td><strong><code>${escapeHtml(t.expediente)}</code></strong><br><small class="text-muted">${escapeHtml(t.creado_en)}</small></td>
      <td>
        <strong>${escapeHtml(t.nombre_contacto)}</strong><br>
        <small class="text-muted">DNI: ${escapeHtml(t.dni_informado || '-')} | MP: ${escapeHtml(t.matricula_informada || '-')}</small>
      </td>
      <td>
        <strong>${escapeHtml(t.sector_label)}</strong><br>
        <small class="text-muted">${escapeHtml(t.opcion_origen)}</small>
      </td>
      <td><span class="badge badge-${t.prioridad.toLowerCase()}">${escapeHtml(t.prioridad)}</span></td>
      <td style="max-width:240px; font-size:12.5px;">${escapeHtml(t.motivo)}</td>
      <td>
        ${t.ventana_24h_activa
          ? `<span class="badge badge-acepto">⚡ ${escapeHtml(t.tiempo_restante_24h)}</span>`
          : `<span class="badge badge-failed">🔒 Cerrada (UTILITY)</span>`}
      </td>
      <td>
        <span class="badge ${t.estado === 'RESUELTO' ? 'badge-resuelto' : 'badge-sent'}">${escapeHtml(t.estado)}</span>
        ${t.metodo_notificacion ? `<br><small class="text-muted">${escapeHtml(t.metodo_notificacion)}</small>` : ''}
      </td>
      <td>
        ${t.estado !== 'RESUELTO'
          ? `<button class="btn btn-whatsapp btn-sm" onclick="abrirModalResolver(${t.id}, '${escapeHtml(t.expediente)}', ${t.ventana_24h_activa})">
               <i class="fas fa-check"></i> Resolver
             </button>`
          : `<span class="text-muted" style="font-size:11.5px;">Notificado</span>`}
      </td>
    </tr>
  `).join('');
}

function abrirModalResolver(id, exp, ventanaActiva) {
  document.getElementById('res-ticket-id').value = id;
  document.getElementById('modal-res-titulo').textContent = `Resolver Expediente ${exp}`;
  document.getElementById('res-detalle-texto').value = '';
  const aviso = document.getElementById('res-ventana-aviso');
  if (ventanaActiva) {
    aviso.className = 'badge badge-acepto';
    aviso.innerHTML = '⚡ <strong>Ventana 24h Activa:</strong> Se enviará la resolución por texto directo y se disparará la encuesta de 3 botones.';
  } else {
    aviso.className = 'badge badge-failed';
    aviso.innerHTML = '🔒 <strong>Ventana 24h Cerrada (&gt;24h):</strong> Cumpliendo Meta, se notificará usando la <strong>Plantilla Oficial UTILITY</strong> aprobada (sin texto libre ni encuesta paga).';
  }
  abrirModal('modal-resolver-ticket');
}

async function confirmarResolucionTicket() {
  const id = document.getElementById('res-ticket-id').value;
  const detalle = document.getElementById('res-detalle-texto').value.trim();
  if (!detalle) { alert('Ingresá el detalle de resolución.'); return; }

  const res = await apiFetch(`/api/tickets/${id}/resolver`, {
    method: 'POST',
    body: JSON.stringify({ resolucion_detalle: detalle }),
  });
  const data = await res.json();
  if (res.ok) {
    alert(`Expediente ${data.expediente} resuelto.\nMétodo Meta utilizado: ${data.metodo}`);
    cerrarModal('modal-resolver-ticket');
    cargarTickets();
    cargarDashboard();
  } else {
    alert(data.detail || 'Error al resolver expediente');
  }
}

// =====================================================================
// 4. CONVERSACIONES
// =====================================================================

async function cargarConversaciones() {
  const res = await apiFetch('/api/conversaciones');
  if (!res.ok) return;
  const data = await res.json();
  const list = document.getElementById('lista-sesiones-bot');
  if (!data.conversaciones.length) {
    list.innerHTML = '<p class="text-center text-muted py-4">Aún no hay sesiones registradas.</p>';
    return;
  }

  list.innerHTML = data.conversaciones.map(c => `
    <div class="chat-inbox-item" onclick="verDetalleConversacion('${escapeHtml(c.wa_id)}')">
      <div class="chat-inbox-avatar ${c.identidad_verificada ? 'avatar-doctor' : ''}">
        ${escapeHtml((c.nombre || 'CM').slice(0, 2).toUpperCase())}
      </div>
      <div class="chat-inbox-info">
        <div class="chat-inbox-top-row">
          <span class="chat-inbox-name">${escapeHtml(c.nombre)}</span>
          <span class="chat-inbox-date">${escapeHtml(c.ultima_fecha)}</span>
        </div>
        <div class="chat-inbox-meta-row">
          ${c.identidad_verificada ? `<span class="badge badge-acepto" style="font-size:10px;">MP ${escapeHtml(c.matricula)}</span>` : `<span class="badge badge-sent" style="font-size:10px;">Sin validar</span>`}
          <span class="text-muted" style="font-size:10.5px;">${escapeHtml(c.estado_fsm)}</span>
        </div>
        <div class="chat-inbox-preview-row">
          <span class="chat-inbox-snippet">${escapeHtml(c.ultimo_mensaje)}</span>
        </div>
      </div>
    </div>
  `).join('');
}

async function verDetalleConversacion(waId) {
  const res = await apiFetch(`/api/conversaciones/${encodeURIComponent(waId)}`);
  if (!res.ok) return;
  const data = await res.json();

  document.getElementById('conv-detalle-header').innerHTML = `
    <div>
      <strong>${escapeHtml(data.nombre)}</strong> <small class="text-muted">+${escapeHtml(data.wa_id)}</small>
      <div style="font-size:11.5px; color:var(--text-muted);">
        Estado FSM: <code>${escapeHtml(data.estado_fsm)}</code>
        ${data.socio ? ` • DNI ${escapeHtml(data.socio.dni)} • MP ${escapeHtml(data.socio.matricula)}` : ''}
      </div>
    </div>
    <div>
      ${data.ventana_24h_activa
        ? `<span class="badge badge-acepto">⚡ Ventana 24h: ${escapeHtml(data.tiempo_restante_24h)}</span>`
        : `<span class="badge badge-failed">🔒 Ventana Cerrada</span>`}
    </div>
  `;

  const box = document.getElementById('conv-detalle-mensajes');
  box.innerHTML = (data.mensajes || []).map(m => `
    <div class="sim-msg-row ${m.direccion === 'ENTRANTE' ? 'incoming' : 'outgoing'}" style="margin-bottom:10px;">
      <div class="sim-bubble">
        <small style="font-weight:700; color:var(--primary);">${m.direccion === 'ENTRANTE' ? 'Socio' : (m.enviado_por_bot ? '🤖 Bot CMS' : '👤 Operador')}</small><br>
        ${formatWhatsAppText(m.texto)}
        <div class="sim-bubble-time">${escapeHtml(m.creado_en)} • ${escapeHtml(m.tipo)}</div>
      </div>
    </div>
  `).join('');
  box.scrollTop = box.scrollHeight;
}

// =====================================================================
// 5. FLUJOS, CONTENIDOS Y OBRAS SOCIALES
// =====================================================================

async function cargarFlujos() {
  const res = await apiFetch('/api/flujos');
  if (!res.ok) return;
  const data = await res.json();
  BotApp.contenidosCache = data.contenidos || [];

  // Obras sociales
  document.getElementById('tbody-obras-sociales').innerHTML = (data.obras_sociales || []).map(o => `
    <tr>
      <td><strong><code>${escapeHtml(o.codigo)}</code></strong></td>
      <td>${escapeHtml(o.nombre)}</td>
      <td><span class="badge ${o.estado === 'ACTIVA' ? 'badge-acepto' : (o.estado === 'SUSPENDIDA' ? 'badge-failed' : 'badge-sent')}">${escapeHtml(o.estado)}</span></td>
      <td style="font-size:12.5px;">${escapeHtml(o.modalidad_trabajo)}</td>
      <td style="font-size:12.5px;">${escapeHtml(o.observaciones)}</td>
      <td><code>${escapeHtml(o.fecha_vigencia)}</code></td>
    </tr>
  `).join('');

  // Contenidos
  document.getElementById('tbody-contenidos').innerHTML = BotApp.contenidosCache.map(c => `
    <tr>
      <td><span class="badge badge-read">${escapeHtml(c.seccion)}</span></td>
      <td><strong>${escapeHtml(c.titulo)}</strong></td>
      <td style="max-width:340px; font-size:12px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(c.texto)}</td>
      <td>${escapeHtml(c.fecha_vigencia || '-')}</td>
      <td>
        <button class="btn btn-secondary btn-sm" onclick="abrirEditarContenido(${c.id})">
          <i class="fas fa-edit"></i> Editar
        </button>
      </td>
    </tr>
  `).join('');

  // Árbol de 8 menús y 41 submenús
  document.getElementById('contenedor-arbol-flujos').innerHTML = (data.menu_principal || []).map(op => `
    <div class="flow-accordion-card">
      <div class="flow-accordion-head">
        <div>
          <strong>${escapeHtml(op.full_title)}</strong>
          <div style="font-size:12px; color:var(--text-muted); margin-top:2px;">Regla: ${escapeHtml(op.regla_bot)}</div>
        </div>
        <div style="display:flex; gap:8px; align-items:center;">
          <span class="char-pill">${op.title.length}/24 chars Meta</span>
          <span class="badge badge-read">${op.submenus.length} subopciones</span>
        </div>
      </div>
      <div class="flow-submenu-grid">
        ${op.submenus.map(sub => `
          <div class="flow-sub-item">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
              <strong style="font-size:12.5px;">${escapeHtml(sub.title)}</strong>
              <span class="char-pill">${sub.title.length}/24</span>
            </div>
            <div style="font-size:11.5px; color:var(--text-muted); margin-top:4px;">${escapeHtml(sub.description)}</div>
            <div style="margin-top:6px;"><span class="badge badge-normal" style="font-size:10px;">Sector: ${escapeHtml(sub.sector)}</span></div>
          </div>
        `).join('')}
      </div>
    </div>
  `).join('');
}

function abrirEditarContenido(id) {
  const c = BotApp.contenidosCache.find(x => x.id === id);
  if (!c) return;
  document.getElementById('edit-cont-id').value = c.id;
  document.getElementById('modal-cont-titulo').textContent = `Editar: ${c.titulo}`;
  document.getElementById('edit-cont-vigencia').value = c.fecha_vigencia || '';
  document.getElementById('edit-cont-texto').value = c.texto;
  abrirModal('modal-editar-contenido');
}

async function guardarContenido() {
  const id = document.getElementById('edit-cont-id').value;
  const res = await apiFetch(`/api/contenidos/${id}`, {
    method: 'PUT',
    body: JSON.stringify({
      texto: document.getElementById('edit-cont-texto').value,
      fecha_vigencia: document.getElementById('edit-cont-vigencia').value || null,
    }),
  });
  if (res.ok) {
    cerrarModal('modal-editar-contenido');
    cargarFlujos();
  }
}

async function guardarObraSocial() {
  const res = await apiFetch('/api/obras-sociales', {
    method: 'POST',
    body: JSON.stringify({
      codigo: document.getElementById('os-codigo').value,
      nombre: document.getElementById('os-nombre').value,
      estado: document.getElementById('os-estado').value,
      modalidad_trabajo: document.getElementById('os-modalidad').value,
      observaciones: document.getElementById('os-obs').value,
      fecha_vigencia: document.getElementById('os-vigencia').value || undefined,
    }),
  });
  if (res.ok) {
    cerrarModal('modal-obra-social');
    cargarFlujos();
  } else {
    const d = await res.json();
    alert(d.detail || 'Error al guardar Obra Social');
  }
}

// =====================================================================
// 6. PADRÓN DE SOCIOS
// =====================================================================

async function cargarSocios() {
  const q = document.getElementById('input-busqueda-socios')?.value.trim() || '';
  const res = await apiFetch(`/api/socios?busqueda=${encodeURIComponent(q)}`);
  if (!res.ok) return;
  const data = await res.json();
  document.getElementById('tbody-socios').innerHTML = (data.socios || []).map(s => `
    <tr>
      <td><strong>${escapeHtml(s.nombre_completo)}</strong><br><small class="text-muted">${escapeHtml(s.email)}</small></td>
      <td><code>${escapeHtml(s.dni)}</code></td>
      <td><strong>MP ${escapeHtml(s.matricula)}</strong></td>
      <td><span class="badge badge-acepto">${escapeHtml(s.estado_afiliacion)}</span> <small>${escapeHtml(s.categoria)}</small></td>
      <td>$${Number(s.saldo_pendiente).toLocaleString('es-AR')}</td>
      <td>$${Number(s.monto_ultima_liquidacion).toLocaleString('es-AR')}<br><small class="text-muted">${escapeHtml(s.ultimo_periodo_facturado)}</small></td>
      <td style="font-size:12px;">${escapeHtml(s.tramite_pendiente || '-')}</td>
    </tr>
  `).join('');
}

async function guardarSocio() {
  const res = await apiFetch('/api/socios', {
    method: 'POST',
    body: JSON.stringify({
      dni: document.getElementById('soc-dni').value,
      matricula: document.getElementById('soc-mat').value,
      nombre_completo: document.getElementById('soc-nombre').value,
      email: document.getElementById('soc-email').value,
      telefono_normalizado: document.getElementById('soc-tel').value,
      saldo_pendiente: document.getElementById('soc-saldo').value,
    }),
  });
  if (res.ok) {
    cerrarModal('modal-nuevo-socio');
    cargarSocios();
  } else {
    const d = await res.json();
    alert(d.detail || 'Error al guardar socio');
  }
}

// =====================================================================
// 7. SEGURIDAD DE APIs, KEYS, USUARIOS Y AUDITORÍA (ADMIN)
// =====================================================================

async function cargarSeguridad() {
  if (BotApp.user?.rol !== 'ADMIN') return;
  const [resSec, resUsr] = await Promise.all([
    apiFetch('/api/seguridad/keys'),
    apiFetch('/api/usuarios'),
  ]);
  if (!resSec.ok) return;
  const data = await resSec.json();
  const st = data.seguridad_estado;
  const op = data.bot_operacion || {};

  const chkReal = document.getElementById('cfg-modo-real');
  const chkLb = document.getElementById('cfg-lista-blanca-activa');
  const txtLb = document.getElementById('cfg-lista-blanca-numeros');
  const badgeOp = document.getElementById('badge-modo-operacion');
  if (chkReal) chkReal.checked = !op.modo_dry_run_meta;
  if (chkLb) chkLb.checked = !!op.lista_blanca_activa;
  if (txtLb) txtLb.value = op.lista_blanca_numeros || '';
  if (badgeOp) {
    if (!op.modo_dry_run_meta && op.lista_blanca_activa) {
      badgeOp.className = 'badge badge-acepto';
      badgeOp.textContent = `REAL + Lista Blanca (${op.lista_blanca_total || 0} nros)`;
    } else if (!op.modo_dry_run_meta) {
      badgeOp.className = 'badge badge-alta';
      badgeOp.textContent = 'PRODUCCIÓN REAL (Todos)';
    } else {
      badgeOp.className = 'badge badge-sent';
      badgeOp.textContent = 'Simulación (Dry-Run)';
    }
  }

  document.getElementById('grid-estado-seguridad').innerHTML = `
    <div class="sec-pill-card">
      <div class="sec-pill-icon"><i class="fas fa-signature"></i></div>
      <div><strong>HMAC-SHA256 Meta</strong><br><small class="text-muted">${st.hmac_meta_configurado ? 'Activo (X-Hub-Signature-256)' : 'Configurar META_APP_SECRET'}</small></div>
    </div>
    <div class="sec-pill-card">
      <div class="sec-pill-icon"><i class="fas fa-id-badge"></i></div>
      <div><strong>JWT ${escapeHtml(st.jwt_algoritmo)}</strong><br><small class="text-muted">Expiración: ${st.jwt_ttl_minutos} min</small></div>
    </div>
    <div class="sec-pill-card">
      <div class="sec-pill-icon"><i class="fas fa-tachometer-alt"></i></div>
      <div><strong>Rate Limiting</strong><br><small class="text-muted">Login ${escapeHtml(st.rate_limit_login)} • WH ${escapeHtml(st.rate_limit_webhook)}</small></div>
    </div>
    <div class="sec-pill-card">
      <div class="sec-pill-icon"><i class="fas fa-lock"></i></div>
      <div><strong>OWASP + CSRF</strong><br><small class="text-muted">CSP, NoSniff, HttpOnly activos</small></div>
    </div>
  `;

  document.getElementById('tbody-apikeys').innerHTML = (data.api_keys || []).map(k => `
    <tr>
      <td><strong>${escapeHtml(k.nombre)}</strong></td>
      <td><code>${escapeHtml(k.prefijo)}…</code></td>
      <td><span class="badge badge-read">${escapeHtml(k.scope)}</span></td>
      <td><span class="badge ${k.vigente ? 'badge-acepto' : 'badge-failed'}">${k.vigente ? 'ACTIVA' : 'REVOCADA'}</span></td>
      <td>${escapeHtml(k.expira_en)}</td>
      <td style="font-size:12px;">${escapeHtml(k.ultimo_uso)}</td>
      <td>
        ${k.vigente ? `<button class="btn btn-secondary btn-sm" onclick="revocarApiKey(${k.id})">Revocar</button>` : '-'}
      </td>
    </tr>
  `).join('') || '<tr><td colspan="7" class="text-center py-3 text-muted">No hay API Keys generadas.</td></tr>';

  document.getElementById('tbody-auditoria').innerHTML = (data.auditoria || []).map(l => `
    <tr>
      <td style="font-size:11.5px;">${escapeHtml(l.fecha)}</td>
      <td><strong>${escapeHtml(l.metodo)}</strong></td>
      <td><code>${escapeHtml(l.ruta)}</code></td>
      <td><span class="badge badge-normal">${escapeHtml(l.auth_tipo)}</span></td>
      <td>${escapeHtml(l.usuario)}</td>
      <td style="font-size:11.5px;">${escapeHtml(l.ip_origen)}</td>
      <td><span class="badge ${l.status_code < 400 ? 'badge-acepto' : 'badge-failed'}">${l.status_code}</span></td>
      <td style="font-size:11.5px;">${escapeHtml(l.detalle)}</td>
    </tr>
  `).join('');

  if (resUsr.ok) {
    const du = await resUsr.json();
    document.getElementById('tbody-usuarios').innerHTML = (du.usuarios || []).map(u => `
      <tr>
        <td><strong>${escapeHtml(u.username)}</strong></td>
        <td>${escapeHtml(u.nombre)}</td>
        <td>${escapeHtml(u.email)}</td>
        <td><span class="badge badge-read">${escapeHtml(u.rol)}</span></td>
        <td><span class="badge ${u.activo ? 'badge-acepto' : 'badge-failed'}">${u.activo ? 'ACTIVO' : 'INACTIVO'}</span></td>
        <td style="font-size:12px;">${escapeHtml(u.ultimo_acceso)}</td>
        <td>
          <button class="btn btn-secondary btn-sm" onclick="abrirCambiarPasswordUsuario(${u.id}, '${escapeHtml(u.username)}')">
            <i class="fas fa-key"></i> Cambiar Clave
          </button>
        </td>
      </tr>
    `).join('');
  }
}

async function generarApiKey() {
  const res = await apiFetch('/api/seguridad/keys', {
    method: 'POST',
    body: JSON.stringify({
      nombre: document.getElementById('ak-nombre').value,
      scope: document.getElementById('ak-scope').value,
      dias_vigencia: document.getElementById('ak-dias').value,
    }),
  });
  const data = await res.json();
  if (res.ok) {
    const box = document.getElementById('ak-resultado-box');
    box.style.display = 'block';
    box.textContent = `X-API-Key: ${data.api_key}\n\n(${data.aviso})`;
    cargarSeguridad();
  } else {
    alert(data.detail || 'Error generando API Key');
  }
}

async function guardarConfigBotOperacion() {
  const modoReal = document.getElementById('cfg-modo-real')?.checked || false;
  const lbActiva = document.getElementById('cfg-lista-blanca-activa')?.checked || false;
  const lbNumeros = document.getElementById('cfg-lista-blanca-numeros')?.value || '';

  const res = await apiFetch('/api/configuracion', {
    method: 'PUT',
    body: JSON.stringify({
      modo_dry_run_meta: !modoReal,
      lista_blanca_activa: lbActiva,
      lista_blanca_numeros: lbNumeros,
    }),
  });
  const data = await res.json();
  if (res.ok) {
    alert(
      `Configuración guardada.\n` +
      `• Envío Meta: ${data.modo_dry_run_meta ? 'Simulación (Dry-Run)' : 'REAL'}\n` +
      `• Lista Blanca: ${data.lista_blanca_activa ? `ACTIVA (${data.lista_blanca_total} números)` : 'Desactivada (responde a todos)'}`
    );
    cargarSeguridad();
  } else {
    alert(data.detail || 'Error al guardar configuración');
  }
}

async function revocarApiKey(id) {
  if (!confirm('¿Revocar esta API Key inmediatamente?')) return;
  const res = await apiFetch(`/api/seguridad/keys/${id}/revocar`, { method: 'POST' });
  if (res.ok) cargarSeguridad();
}

async function crearUsuario() {
  const res = await apiFetch('/api/usuarios', {
    method: 'POST',
    body: JSON.stringify({
      username: document.getElementById('nu-username').value,
      nombre: document.getElementById('nu-nombre').value,
      email: document.getElementById('nu-email').value,
      rol: document.getElementById('nu-rol').value,
      password: document.getElementById('nu-password').value,
    }),
  });
  const data = await res.json();
  if (res.ok) {
    cerrarModal('modal-nuevo-usuario');
    cargarSeguridad();
  } else {
    alert(data.detail || 'Error al crear operador');
  }
}

function abrirCambiarMiPassword() {
  document.getElementById('pwd-target-user-id').value = '';
  document.getElementById('modal-pwd-titulo').textContent = 'Cambiar Mi Contraseña';
  document.getElementById('wrap-pwd-actual').style.display = 'block';
  document.getElementById('pwd-actual').value = '';
  document.getElementById('pwd-nueva').value = '';
  document.getElementById('pwd-confirm').value = '';
  document.getElementById('pwd-error-msg').style.display = 'none';
  abrirModal('modal-cambiar-password');
}

function abrirCambiarPasswordUsuario(userId, username) {
  document.getElementById('pwd-target-user-id').value = String(userId);
  document.getElementById('modal-pwd-titulo').textContent = `Cambiar Contraseña de "${username}"`;
  document.getElementById('wrap-pwd-actual').style.display = 'none';
  document.getElementById('pwd-actual').value = '';
  document.getElementById('pwd-nueva').value = '';
  document.getElementById('pwd-confirm').value = '';
  document.getElementById('pwd-error-msg').style.display = 'none';
  abrirModal('modal-cambiar-password');
}

async function guardarCambioPassword() {
  const targetId = document.getElementById('pwd-target-user-id').value.trim();
  const actual = document.getElementById('pwd-actual').value;
  const nueva = document.getElementById('pwd-nueva').value;
  const confirmVal = document.getElementById('pwd-confirm').value;
  const errEl = document.getElementById('pwd-error-msg');
  errEl.style.display = 'none';

  if (nueva.length < 8) {
    errEl.textContent = 'La nueva contraseña debe tener al menos 8 caracteres.';
    errEl.style.display = 'block';
    return;
  }
  if (nueva !== confirmVal) {
    errEl.textContent = 'La nueva contraseña y la confirmación no coinciden.';
    errEl.style.display = 'block';
    return;
  }

  const url = targetId ? `/api/usuarios/${targetId}/password` : '/api/auth/cambiar-password';
  const body = targetId
    ? { password_nueva: nueva, password_confirmacion: confirmVal }
    : { password_actual: actual, password_nueva: nueva, password_confirmacion: confirmVal };

  const res = await apiFetch(url, { method: 'POST', body: JSON.stringify(body) });
  const data = await res.json();
  if (res.ok) {
    if (data.access_token) {
      sessionStorage.setItem('cms_jwt_access', data.access_token);
      sessionStorage.setItem('cms_jwt_refresh', data.refresh_token || '');
    }
    alert(data.detail || 'Contraseña actualizada correctamente.');
    cerrarModal('modal-cambiar-password');
    if (BotApp.activeTab === 'seguridad') cargarSeguridad();
  } else {
    errEl.textContent = data.detail || 'No se pudo actualizar la contraseña.';
    errEl.style.display = 'block';
  }
}
