/* Panelchalar uchun umumiy yordamchilar (CRUD jadval, hisobot, saralash) */
'use strict';

const Panel = (() => {
  const st = { key: null, dir: 1, rows: [], cols: [] };

  function sortRows(rows, key, dir) {
    if (!key) return rows;
    return rows.slice().sort((a, b) => {
      const x = a[key], y = b[key];
      if (typeof x === 'number' && typeof y === 'number') return (x - y) * dir;
      return String(x === null ? '' : x).localeCompare(String(y === null ? '' : y), 'uz') * dir;
    });
  }

  function render(el, cols, rows, opts = {}) {
    const rows2 = applyColFilters(rows, opts.filters);
    const rows3 = sortRows(rows2, st.key, st.dir);
    el.innerHTML = POS.table(cols, rows3, { sortKey: st.key, sortDir: st.dir, empty: opts.empty, filters: opts.filters });
    // data-i ni rows3 bo'yicha qayta belgilash (filtr/saralashdan keyin to'g'ri ishlashi uchun)
    el.querySelectorAll('tbody tr').forEach((tr, i) => { tr.dataset.i = i; });
    POS.bindSort(el, (k) => {
      if (st.key === k) st.dir = -st.dir; else { st.key = k; st.dir = 1; }
      render(el, cols, rows, opts);
    });
    if (opts.filters) bindColFilters(el, opts.filters, opts.onFilter);
    if (opts.onRow) {
      el.querySelectorAll('tbody tr').forEach((tr, i) => {
        if (!rows3[i]) return;
        tr.classList.add('clickable');
        tr.onclick = () => opts.onRow(rows3[i]);
      });
    }
    if (opts.after) opts.after(rows3);
  }

  /* Ustun filtrlari bo'yicha qatorlarni saralash (client-side).
     Matn ustunlari: qism moslik (case-insensitive).
     Son ustunlari: «2» → 2 dan boshlanadigan qiymatlar (prefix),
     «12000» → aniq moslik, «1000-5000» → oraliq, «>5000» / «<100» → taqqoslash. */
  function applyColFilters(rows, filters) {
    if (!filters) return rows;
    const active = Object.entries(filters).filter(([, f]) => f && f.value !== '' && f.value !== undefined);
    if (!active.length) return rows;
    return rows.filter((r) => active.every(([k, f]) => {
      const v = r[k];
      if (v === null || v === undefined) return false;
      if (f.type === 'number') {
        const s = String(f.value).trim();
        const rv = Number(v);
        if (isNaN(rv)) return false;
        // Oraliq: «1000-5000» — Number() tekshiruvidan OLDIN
        const range = s.match(/^(-?[\d.,]+)\s*-\s*(-?[\d.,]+)$/);
        if (range) {
          const lo = Number(range[1].replace(',', '.'));
          const hi = Number(range[2].replace(',', '.'));
          return rv >= Math.min(lo, hi) && rv <= Math.max(lo, hi);
        }
        // Taqqoslash: «>5000», «<100», «>=1000», «<=50» — Number() tekshiruvidan OLDIN
        const cmp = s.match(/^(>=|<=|>|<)\s*(-?[\d.,]+)$/);
        if (cmp) {
          const t = Number(cmp[2].replace(',', '.'));
          if (cmp[1] === '>') return rv > t;
          if (cmp[1] === '<') return rv < t;
          if (cmp[1] === '>=') return rv >= t;
          return rv <= t;
        }
        // Oddiy son: aniq moslik yoki prefix
        const n = Number(s);
        if (isNaN(n)) return false;
        if (String(v) === s) return true;
        return String(v).startsWith(s);
      }
      if (f.type === 'date') {
        // Sana filtri: «2026» → yil, «2026-12» → oy, «2026-12-11» → kun.
        // Qiymat ISO («2026-12-11T10:30:00») yoki «2026-12-11 10:30» bo'lishi mumkin.
        const s = String(f.value).trim();
        const sv = String(v).slice(0, 10);
        if (s.length === 4) return sv.startsWith(s);            // yil
        if (s.length === 7) return sv.startsWith(s);            // oy
        return sv === s;                                        // kun (aniq)
      }
      return String(v).toLowerCase().includes(String(f.value).toLowerCase());
    }));
  }

  /* Ustun filtrlari: input/select larni ulash. Qiymatlar opts.filters ichida
     saqlanadi (render qayta chaqirilganda saqlanib qoladi).
     Fokus: render el.innerHTML ni almashtirgani uchun fokus yo'qoladi —
     hodisa PAYTIDA (renderdan oldin) qaysi inputda ekani saqlanadi va
     keyingi renderda fokus + kursore pozitsiyasi tiklanadi. */
  let _pendingFocus = null;
  function bindColFilters(el, filters, cb) {
    el.querySelectorAll('.col-filter').forEach((inp) => {
      const k = inp.dataset.k;
      const f = filters[k];
      if (!f) return;
      const ev = (f.type === 'select' || f.type === 'date') ? 'change' : 'input';
      inp.addEventListener(ev, () => {
        f.value = inp.value;
        let pos = null;
        try { pos = inp.selectionStart; } catch (e) { }   // number inputda selectionStart yo'q
        _pendingFocus = { k, pos };
        if (cb) cb(k, inp.value);
      });
    });
    // Fokusni tiklash (renderdan keyin chaqiriladi)
    if (_pendingFocus) {
      const inp = el.querySelector(`.col-filter[data-k="${_pendingFocus.k}"]`);
      if (inp) {
        inp.focus();
        if (_pendingFocus.pos !== null && _pendingFocus.pos !== undefined) {
          try { inp.setSelectionRange(_pendingFocus.pos, _pendingFocus.pos); } catch (e) { }
        }
      }
      _pendingFocus = null;
    }
  }

  /* ------------------------------------------------------------- CRUD sahifa */
  async function crud(cfg) {
    const el = document.getElementById(cfg.mount || 'list');
    const toolbar = document.getElementById('toolbar');
    let extra = {};
    // Ustun filtrlari holati: { key: {value, type, options} } — sahifa davomida
    // saqlanadi (qayta yuklashda ham qiymatlar qoladi).
    const colFilters = cfg.colFilters || {};
    if (cfg.filters) {
      toolbar.innerHTML = cfg.filters.map((f, i) => {
        if (f.type === 'select') {
          // Option qiymat va matnlari API'dan keladi (kategoriya, supplier
          // nomlari) — XSS oldini olish uchun esc() qilinadi.
          return `<select data-f="${POS.esc(f.name)}" id="f-${POS.esc(f.name)}">${f.options.map((o) => `<option value="${POS.esc(o.value)}">${POS.esc(T(o.label))}</option>`).join('')}</select>`;
        }
        return `<input data-f="${POS.esc(f.name)}" placeholder="${POS.esc(T(f.label))}" id="f-${POS.esc(f.name)}">`;
      }).join('');
      toolbar.querySelectorAll('[data-f]').forEach((i) => {
        i.oninput = POS.debounce(() => load(), 250);
        i.onchange = () => load();
      });
    }
    async function load() {
      const p = new URLSearchParams();
      toolbar.querySelectorAll('[data-f]').forEach((i) => { if (i.value) p.set(i.dataset.f, i.value); });
      (cfg.params || []).forEach((k) => { if (extra[k]) p.set(k, extra[k]); });
      el.innerHTML = '<div class="empty">Yuklanmoqda…</div>';
      try {
        const data = await POS.api(cfg.url + (cfg.url.includes('?') ? '&' : '?') + p);
        st.rows = Array.isArray(data) ? data : (data.items || []);
        if (cfg.after) cfg.after(st.rows);
        // renderOpts — har safar yangi opts obyekt; onFilter rekuriv chaqiruvda
        // SAQLANADI (aks holda birinchi belgidan keyin filtrlar ishlamay qolardi).
        const renderOpts = () => ({
          onRow: cfg.onRow,
          filters: colFilters,
          onFilter: () => render(el, cfg.columns, st.rows, renderOpts()),
          after: (rows) => {
            cfg.data = rows;
            cfg._visible = rows;
            if (cfg.summary) {
              const box = document.getElementById('summary');
              if (box) box.innerHTML = cfg.summary(rows);
            }
          },
        });
        render(el, cfg.columns, st.rows, renderOpts());
      } catch (e) { el.innerHTML = `<div class="empty">${POS.esc(e.message)}</div>`; }
    }
    // `panel-reload` — sahifadagi boshqa skript panellarni yangilashi uchun
    // (masalan modal yopilgandan keyin). Listener bir marta biriktiriladi:
    // eski `load` almashtirilsa, avvalgi biri olib tashlanadi (aks holda
    // bir necha marta crud chaqirilganda load to'planib qolardi).
    if (cfg._reloadListener) document.removeEventListener('panel-reload', cfg._reloadListener);
    cfg._reloadListener = load;
    document.addEventListener('panel-reload', load);
    cfg.reload = load;
    if (cfg.create) {
      const btn = document.createElement('button');
      btn.className = 'btn primary';
      btn.innerHTML = cfg.createText || `${POS.icon('plus')} Qo\'shish`;
      btn.onclick = async () => {
        const fl = typeof cfg.create === 'function' ? cfg.create({}) : cfg.create;
        const v = await POS.formModal({ title: cfg.createText || 'Qo\'shish', fields: fl, wide: true });
        if (!v) return;
        try {
          await POS.api(cfg.saveUrl || cfg.url, { method: 'POST', body: v });
          POS.toast('Saqlandi', 'ok');
          load();
        } catch (e) { POS.toast(POS.esc(e.message), 'err', 5000); }
      };
      (cfg.toolbarEl ? document.getElementById(cfg.toolbarEl) : toolbar).appendChild(btn);
    }
    await load();
    return cfg;
  }

  async function editForm(cfg, row) {
    const fields = typeof cfg.create === 'function' ? cfg.create(row) : cfg.create;
    const v = await POS.formModal({
      title: cfg.editTitle || 'Tahrirlash', fields, values: row, wide: true,
    });
    if (!v) return;
    v.id = row.id;
    try {
      await POS.api(cfg.saveUrl || cfg.url, { method: 'POST', body: v });
      POS.toast('Saqlandi', 'ok');
      cfg.reload();
    } catch (e) { POS.toast(POS.esc(e.message), 'err', 5000); }
  }

  async function remove(cfg, row, label) {
    if (!await POS.confirmDlg(`«${POS.esc(label)}» o'chirilsinmi?`)) return;
    try {
      await POS.api((cfg.delUrl || cfg.url) + '/' + row.id, { method: 'DELETE' });
      POS.toast('O\'chirildi', 'ok');
      cfg.reload();
    } catch (e) { POS.toast(POS.esc(e.message), 'err', 5000); }
  }

  /* ------------------------------------------------------------- hisobot */
  function report(cfg) {
    const mount = document.getElementById('rep');
    const from = document.getElementById('from');
    const to = document.getElementById('to');
    const loc = document.getElementById('loc');
    const extra = document.getElementById('extra');
    from.value = cfg.from || POS.monthStart();
    to.value = POS.today();
    if (cfg.presets) {
      const box = document.getElementById('presets');
      if (box) {
        box.innerHTML = [['Bugun', 0], ['7 kun', 6], ['30 kun', 29], ['Bu oy', 'm']]
          .map(([l, k]) => `<button class="btn sm" data-p="${k}">${l}</button>`).join('');
        box.querySelectorAll('[data-p]').forEach((b) => b.onclick = () => {
          const k = b.dataset.p;
          if (k === 'm') { from.value = POS.monthStart(); } else { from.value = POS.daysAgo(Number(k)); }
          to.value = POS.today();
          load();
        });
      }
    }
    const colFilters = cfg.colFilters || {};
    async function load() {
      const p = new URLSearchParams({ from: from.value, to: to.value });
      if (loc && loc.value) p.set('location_id', loc.value);
      if (extra) extra.querySelectorAll('[data-x]').forEach((i) => { if (i.value) p.set(i.dataset.x, i.value); });
      mount.innerHTML = '<div class="empty">Yuklanmoqda…</div>';
      try {
        const res = await POS.api(`/api/reports/${cfg.name}?` + p);
        if (cfg.render) { cfg.render(res.data, mount); if (cfg.after) cfg.after(res.data); return; }
        const rows = Array.isArray(res.data) ? res.data : [res.data];
        if (cfg.after) cfg.after(rows);
        Panel.render(mount, cfg.columns, rows, {
          filters: colFilters,
          onFilter: () => Panel.render(mount, cfg.columns, rows, { filters: colFilters, after: (r) => { if (cfg.summary) { const box = document.getElementById('summary'); if (box) box.innerHTML = cfg.summary(r); } } }),
          after: (r) => {
            if (cfg.summary) { const box = document.getElementById('summary'); if (box) box.innerHTML = cfg.summary(r); }
          },
        });
        if (cfg.chart && Array.isArray(res.data)) {
          const c = document.getElementById('chart');
          if (c) POS.chart(c, cfg.chart(res.data));
        }
      } catch (e) { mount.innerHTML = `<div class="empty">${POS.esc(e.message)}</div>`; }
    }
    [from, to, loc].forEach((i) => { if (i) i.onchange = load; });
    if (extra) extra.querySelectorAll('[data-x]').forEach((i) => i.onchange = load);
    const ex = document.getElementById('csv');
    if (ex) ex.onclick = async () => {
      const p = new URLSearchParams({ from: from.value, to: to.value });
      if (loc && loc.value) p.set('location_id', loc.value);
      if (extra) extra.querySelectorAll('[data-x]').forEach((i) => { if (i.value) p.set(i.dataset.x, i.value); });
      const res = await fetch(`/api/export/${cfg.name}?` + p);
      if (!res.ok) { POS.toast('Eksportda xato', 'err'); return; }
      POS.download(`${cfg.name}_${from.value}_${to.value}.csv`, await res.text());
    };
    load();
    return { load };
  }

  // Tarjima: bu ro'yxatlar butun panel bo'ylab ishlatiladi, shuning uchun
  // qiymatlar t() orqali chiqadi (UZ rejimida o'zgarishsiz qoladi).
  const T = (s) => (window.t ? window.t(s) : s);

  function kpis(box, items) {
    // Qiymatlar ham esc() qilinadi: ular API ma'lumotiga (miqdor, nom)
    // bog'liq bo'lishi mumkin.
    document.getElementById(box).innerHTML = `<div class="cards">${items.map((i) =>
      `<div class="card ${i.cls || ''}"><div class="k">${POS.esc(T(i.k))}</div><div class="v">${POS.esc(i.v)}</div>
       ${i.s ? `<div class="s">${POS.esc(T(i.s))}</div>` : ''}</div>`).join('')}</div>`;
  }

  const METHOD = { cash: 'Naqd', card: 'Karta', transfer: 'O\'tkazma', bonus: 'Ballar', credit: 'Kredit', voucher: 'Sertifikat' };
  const STATUS = {
    draft: ['Qoralama', 'off'], sent: ['Yuborilgan', 'info'], partial: ['Qisman', 'warn'],
    received: ['Qabul qilingan', 'ok'], cancelled: ['Bekor qilingan', 'err'],
    open: ['Ochiq', 'ok'], closed: ['Yopilgan', 'off'], posted: ['Yopilgan', 'ok'],
  };
  const statusTag = (s) => {
    const v = STATUS[s] || [s, 'off'];
    return `<span class="tag ${v[1]}">${POS.esc(T(v[0]))}</span>`;
  };
  const kindTag = (k) => ({ sale: `<span class="tag ok">${POS.esc(T('Sotuv'))}</span>`,
    return: `<span class="tag err">${POS.esc(T('Qaytarish'))}</span>`,
    exchange: `<span class="tag warn">${POS.esc(T('Almashirish'))}</span>` }[k] || k);
  // To'lov turi yorlig'i (tarjimaga mos) — shablonlar Panel.METHOD o'rniga
  // shu funksiyani ham ishlatishi mumkin.
  const methodLabel = (m) => POS.esc(T(METHOD[m] || m));
  const methodText = (m) => T(METHOD[m] || m);

  return { crud, editForm, remove, report, kpis, render, METHOD, statusTag, kindTag,
           methodLabel, methodText };
})();

window.Panel = Panel;
