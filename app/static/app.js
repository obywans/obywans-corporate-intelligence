const $ = id => document.getElementById(id);
let token = sessionStorage.getItem('token'), me = null, invId = null;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function toast(t) { const m = $('msg'); m.textContent = t; m.style.display = 'block'; setTimeout(() => m.style.display = 'none', 5000); }
async function api(path, opts = {}) {
  const h = {...(opts.headers || {})}; if (token) h.Authorization = 'Bearer ' + token;
  if (opts.json) { h['Content-Type'] = 'application/json'; opts.body = JSON.stringify(opts.json); }
  const r = await fetch('/api' + path, {...opts, headers: h});
  const ct = r.headers.get('content-type') || '';
  const body = ct.includes('json') ? await r.json() : await r.text();
  if (!r.ok) { const d = body.detail; const m = typeof d === 'string' ? d : JSON.stringify(d); toast(r.status + ': ' + m); throw new Error(m); }
  return body;
}
const ids = s => s.split(',').map(x => parseInt(x)).filter(Number.isFinite);
const tbl = (el, head, rows) => $(el).innerHTML = '<tr>' + head.map(h => '<th>' + h + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('');
const tag = (v) => '<span class="tag ' + esc(v) + '">' + esc(v) + '</span>';
const canWrite = () => me && ['analyst', 'admin'].includes(me.role);
function applyRole() { document.querySelectorAll('.writer').forEach(e => e.classList.toggle('hide', !canWrite())); }

async function start() {
  try { me = await api('/auth/me'); } catch { token = null; sessionStorage.removeItem('token'); return; }
  $('login').classList.add('hide'); $('app').classList.remove('hide'); $('who').textContent = me.email + ' (' + me.role + ')';
  applyRole(); showList();
}
$('btnLogin').onclick = async () => {
  try { const r = await api('/auth/login', {method: 'POST', json: {email: $('email').value, password: $('pw').value}});
    token = r.access_token; sessionStorage.setItem('token', token); start(); } catch {}
};
async function showList() {
  invId = null; $('detailView').classList.add('hide'); $('listView').classList.remove('hide');
  const rows = await api('/investigations');
  tbl('invTable', ['ID', 'Title', 'Status', ''], rows.map(i => [i.id, esc(i.title), tag(i.status), '<button class="sec" data-open="' + i.id + '">Open</button>']));
  document.querySelectorAll('[data-open]').forEach(b => b.onclick = () => openInv(+b.dataset.open));
}
$('btnNew').onclick = async () => { const t = $('newTitle').value.trim(); if (!t) return; await api('/investigations', {method: 'POST', json: {title: t}}); $('newTitle').value = ''; showList(); };
$('btnBack').onclick = showList;
async function openInv(id) {
  invId = id; $('listView').classList.add('hide'); $('detailView').classList.remove('hide');
  const inv = await api('/investigations/' + id); $('invTitle').textContent = '#' + inv.id + ' ' + inv.title;
  refresh();
}
async function refresh() {
  const p = '/investigations/' + invId;
  const [claims, ev, risks, docs, reports, audit] = await Promise.all(['/claims', '/evidence', '/risks', '/documents', '/reports', '/audit'].map(s => api(p + s)));
  const evRefs = es => es.map(e => 'E' + e.id).join(', ') || '<span class="mut">none</span>';
  tbl('claims', ['ID', 'Status', 'Claim', 'Evidence'], claims.map(c => [c.id, tag(c.status), esc(c.text), evRefs(c.evidence)]));
  tbl('evidence', ['ID', 'Source', 'Reference', 'Retrieved', 'Data date'], ev.map(e => ['E' + e.id, esc(e.source), esc(e.reference), esc(e.retrieved_at.slice(0, 16)), esc((e.data_date || 'unknown').slice(0, 10))]));
  tbl('risks', ['ID', 'Severity', 'Category', 'Description', 'Evidence'], risks.map(r => [r.id, tag(r.severity), esc(r.category), esc(r.description), evRefs(r.evidence)]));
  tbl('docs', ['ID', 'File', 'SHA-256', 'Chars'], docs.map(d => [d.id, esc(d.filename), esc(d.sha256.slice(0, 16)), d.chars]));
  tbl('reports', ['Version', 'Status', 'AI', 'Created', ''], reports.map(r => [r.version, tag(r.status), esc(r.ai_status), esc(r.created_at.slice(0, 16)),
    '<button class="sec" data-view="' + r.id + '">View</button> ' + (canWrite() && r.status === 'draft' ? '<button data-appr="' + r.id + '">Approve</button>' : '')]));
  tbl('audit', ['When', 'Action', 'Object', 'User'], audit.map(a => [esc(a.created_at.slice(0, 19)), esc(a.action), esc(a.object_type + ' ' + (a.object_id ?? '')), a.user_id ?? '']));
  document.querySelectorAll('[data-view]').forEach(b => b.onclick = async () => { const f = $('reportView'); f.srcdoc = await api('/reports/' + b.dataset.view + '/html'); f.classList.remove('hide'); });
  document.querySelectorAll('[data-appr]').forEach(b => b.onclick = async () => { await api('/reports/' + b.dataset.appr + '/approve', {method: 'POST'}); toast('Report approved'); refresh(); });
  applyRole();
}
$('btnSearch').onclick = async () => {
  const r = await api('/gleif/search?name=' + encodeURIComponent($('gleifQ').value));
  $('gleifRes').innerHTML = r.map(x => esc(x.name) + ' (' + esc(x.country) + ') ' + esc(x.lei)).join('<br>') || 'No results';
};
$('btnIngest').onclick = async () => {
  const q = $('gleifQ').value.trim(); const body = /^[A-Za-z0-9]{20}$/.test(q) ? {lei: q} : {name: q};
  const r = await api('/investigations/' + invId + '/ingest/gleif', {method: 'POST', json: body}); toast('Ingested ' + r.name + ', new claims: ' + r.new_claims); refresh();
};
$('btnReg').onclick = async () => {
  const r = await api('/investigations/' + invId + '/ingest/registry', {method: 'POST', json: {country: $('regCountry').value, registration_id: $('regId').value}});
  toast(r.found ? 'Ingested ' + r.name + ', new claims: ' + r.new_claims : 'No registry record, claims: ' + r.new_claims); refresh();
};
$('btnClaim').onclick = async () => { await api('/investigations/' + invId + '/claims', {method: 'POST', json: {text: $('claimText').value, status: $('claimStatus').value, evidence_ids: ids($('claimEv').value)}}); $('claimText').value = ''; refresh(); };
$('btnEv').onclick = async () => { const d = $('evDate').value; await api('/investigations/' + invId + '/evidence', {method: 'POST', json: {source: $('evSrc').value, reference: $('evRef').value, data_date: d ? d + 'T00:00:00Z' : null}}); refresh(); };
$('btnRisk').onclick = async () => { await api('/investigations/' + invId + '/risks', {method: 'POST', json: {category: $('riskCat').value, severity: $('riskSev').value, description: $('riskDesc').value, evidence_ids: ids($('riskEv').value)}}); refresh(); };
$('btnDoc').onclick = async () => { const f = $('docFile').files[0]; if (!f) return; const fd = new FormData(); fd.append('file', f); await api('/investigations/' + invId + '/documents', {method: 'POST', body: fd}); refresh(); };
$('btnReport').onclick = async () => { await api('/investigations/' + invId + '/reports', {method: 'POST'}); refresh(); };
$('btnEnt').onclick = async () => { const r = await api('/entities/search?q=' + encodeURIComponent($('entQ').value));
  tbl('ents', ['ID', 'Name', 'Country', 'LEI', 'Score', 'Decision'], r.map(c => [c.entity.id, esc(c.entity.name), esc(c.entity.country), esc(c.entity.lei), c.score, esc(c.decision)])); };
if (token) start();
