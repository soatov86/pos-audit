/* Savdo terminali — umumiy JS freymvork (internetsiz ishlaydi) */
'use strict';

const POS = (() => {
  // Tarjima yordamchisi: i18n.js keyin yuklanadi, shuning uchun T()
  // chaqiruv vaqtida window.t ni izlaydi (UZ rejimida matn o'zgarmaydi).
  const T = (s) => (window.t ? window.t(s) : s);
  const CSRF = () => document.querySelector('meta[name=csrf]').content;

  /* ---------------------------------------------------------------- API */
  async function api(path, opts = {}) {
    const o = {
      method: opts.method || 'GET',
      headers: { 'X-CSRF-Token': CSRF() },
      credentials: 'same-origin',
    };
    if (opts.body !== undefined) {
      o.headers['Content-Type'] = 'application/json';
      o.body = JSON.stringify(opts.body);
    }
    const res = await fetch(path, o);
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      const msg = (data && data.error) ? data.error : `Xato: ${res.status}`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  /* --------------------------------------------------------- formatlash */
  /* Kasr ajratgichi tildan bog'liq: o'zbek/rus adabiy normasida vergul,
     ingliz tilida nuqta. Butun qism ajratgichi — nobreak bo'sh joy. */
  const DEC = () => ((window.BOOT && window.BOOT.lang) === 'en' ? '.' : ',');
  const NBSP = '\u00a0';

  const nf = (n, d = 2) => {
    const v = Number(n || 0);
    const s = v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
    const [int, frac] = s.split('.');
    return int.replace(/,/g, NBSP) + (frac ? DEC() + frac : '');
  };
  const money = (n) => nf(n, 2).replace(new RegExp('\\' + DEC() + '00$'), '');
  const money2 = (n) => nf(n, 2);
  const num = (n) => {
    const v = Number(n || 0);
    if (Number.isInteger(v)) return String(v);
    return String(Math.round(v * 1000) / 1000).replace('.', DEC());
  };

  /* Formatlangan satrni qaytadan songa aylantirish. Inputda "1 234,56"
     (yoki "1,234.56") bo'lishi mumkin — oddiy parseFloat 1 qaytargan bo'lardi,
     shuning uchun qaysi belgi KECHIKI bo'lsa o'sha kasr ajratgichi deb olinadi. */
  const parseNum = (v) => {
    if (typeof v === 'number') return Number.isFinite(v) ? v : 0;
    let s = String(v === null || v === undefined ? '' : v).replace(/[^\d.,+\-]/g, '');
    if (!s) return 0;
    const dot = s.lastIndexOf('.');
    const comma = s.lastIndexOf(',');
    if (dot >= 0 && comma >= 0) {
      s = comma > dot ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '');
    } else if (comma >= 0) {
      s = s.replace(',', '.');
    }
    const n = parseFloat(s);
    return Number.isFinite(n) ? n : 0;
  };

  /* O'lchov birligi ham tarjima qilinadi (dona → шт / pcs). */
  const unit = (u) => T(String(u === null || u === undefined ? '' : u));
  const esc = (s) => String(s === null || s === undefined ? '' : s)
    .replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const dt = (s) => (s || '').slice(0, 16);
  const today = () => new Date().toISOString().slice(0, 10);
  const monthStart = () => today().slice(0, 8) + '01';
  const daysAgo = (k) => new Date(Date.now() - k * 864e5).toISOString().slice(0, 10);
  const debounce = (fn, ms = 250) => {
    let t;
    return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  };

  /* --------------------------------------------------------------- toast */
  function toast(msg, type = 'ok', ms = 3200) {
    let box = document.querySelector('.toasts');
    if (!box) {
      box = document.createElement('div');
      box.className = 'toasts';
      document.body.appendChild(box);
    }
    const el = document.createElement('div');
    el.className = 'toast ' + type;
    // Xavfsizlik: toast MATN sifatida ko'rsatiladi. Server xatosi (e.message)
    // ichida HTML bo'lsa ham u escape qilinadi — aks holda XSS. Ataylab HTML
    // (masalan <b> bilan) yuboriladigan chaqiruvchilar {html: ...} object
    // beradi; u o'zgarishsiz qoladi (chaqiruvchi o'zi esc() qilgan).
    if (msg && typeof msg === 'object' && 'html' in msg) {
      el.innerHTML = msg.html;
    } else {
      el.textContent = T(String(msg === null || msg === undefined ? '' : msg));
    }
    box.appendChild(el);
    setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 300); }, ms);
  }

  /* ----------------------------------------------------------- modalform */
  function modal({ title, body, footer, wide, onClose }) {
    const wrap = document.createElement('div');
    wrap.className = 'modal-wrap';
    wrap.innerHTML = `<div class="modal ${wide ? 'wide' : ''}">
      <div class="modal-head"><h3>${esc(T(title || ''))}</h3><button class="x" data-close>&times;</button></div>
      <div class="modal-body"></div>
      <div class="modal-foot"></div></div>`;
    const mb = wrap.querySelector('.modal-body');
    const mf = wrap.querySelector('.modal-foot');
    if (typeof body === 'string') mb.innerHTML = body; else if (body) mb.appendChild(body);
    const close = () => { wrap.classList.remove('show'); setTimeout(() => wrap.remove(), 150); onClose && onClose(); };
    wrap.addEventListener('click', (e) => { if (e.target === wrap || e.target.hasAttribute('data-close')) close(); });
    document.body.appendChild(wrap);
    requestAnimationFrame(() => wrap.classList.add('show'));
    return { root: wrap, body: mb, foot: mf, close, setTitle: (t) => { wrap.querySelector('h3').textContent = t; } };
  }

  function confirmDlg(msg, title = 'Tasdiqlash') {
    return new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (!done) { done = true; resolve(v); } };
      const m = modal({ title, body: `<p class="muted-line">${msg}</p>`, onClose: () => finish(false) });
      m.foot.innerHTML = `<button class="btn" data-close>${esc(T('Bekor'))}</button>
        <button class="btn danger" id="cf-ok">${esc(T('Ha, davom et'))}</button>`;
      m.foot.querySelector('#cf-ok').onclick = () => { finish(true); m.close(); };
      m.foot.querySelector('[data-close]').onclick = () => { finish(false); m.close(); };
    });
  }

  function promptNum(label, value = 0, hint = '') {
    return new Promise((resolve) => {
      const m = modal({
        title: label,
        body: `<div class="fld"><label>${esc(label)}</label>
          <input type="number" step="0.01" id="pn" value="${value}">
          ${hint ? `<small class="hint">${hint}</small>` : ''}</div>`,
      });
      m.foot.innerHTML = `<button class="btn" data-close>${esc(T('Bekor'))}</button><button class="btn primary" id="pn-ok">OK</button>`;
      const inp = m.body.querySelector('#pn');
      const ok = () => { resolve(parseNum(inp.value)); m.close(); };
      m.foot.querySelector('#pn-ok').onclick = ok;
      m.foot.querySelector('[data-close]').onclick = () => m.close();
      inp.onkeydown = (e) => { if (e.key === 'Enter') ok(); };
      setTimeout(() => { inp.focus(); inp.select(); }, 60);
    });
  }

  const FIELDS = {
    text: (f, v) => `<input type="text" name="${f.name}" value="${esc(v)}" ${f.readonly ? 'readonly' : ''}
       placeholder="${esc(T(f.ph || ''))}" ${f.required ? 'required' : ''}>`,
    number: (f, v) => `<input type="number" name="${f.name}" step="${f.step || 'any'}" value="${esc(v)}"
       ${f.readonly ? 'readonly' : ''}>`,
    date: (f, v) => `<input type="date" name="${f.name}" value="${esc(v)}">`,
    datetime: (f, v) => `<input type="datetime-local" name="${f.name}" value="${esc(v)}">`,
    password: (f, v) => `<input type="password" name="${f.name}" value="" placeholder="${esc(T(f.ph || ''))}" autocomplete="new-password">`,
    pin: (f, v) => `<input type="text" name="${f.name}" value="${esc(v)}" inputmode="numeric" placeholder="${esc(T(f.ph || '4-6 raqam'))}">`,
    textarea: (f, v) => `<textarea name="${f.name}" rows="${f.rows || 3}">${esc(v)}</textarea>`,
    checkbox: (f, v) => `<label class="chk"><input type="checkbox" name="${f.name}" ${v ? 'checked' : ''}> ${esc(T(f.checkLabel || ''))}</label>`,
    // select option va chip matnlari ham tarjima qilinadi (rol, status, holat
    // ro'yxatlari shu yerda chiziladi)
    select: (f, v) => `<select name="${f.name}" ${f.multiple ? 'multiple' : ''}>
        ${f.multiple ? '' : `<option value="">${esc(T(f.empty || '— tanlang —'))}</option>`}
        ${(f.options || []).map((o) => `<option value="${esc(o.value)}" ${String(o.value) === String(v) ? 'selected' : ''}>${esc(T(o.label))}</option>`).join('')}
      </select>`,
    multiselect: (f, v) => `<div class="chips" data-multi="${f.name}">${(f.options || []).map((o) =>
      `<label class="chip ${((v || []).map(String)).includes(String(o.value)) ? 'on' : ''}">
        <input type="checkbox" value="${esc(o.value)}" hidden>${esc(T(o.label))}</label>`).join('')}</div>`,
    money: (f, v) => `<input type="number" step="0.001" name="${f.name}" value="${esc(v)}">`,
  };

  async function formModal({ title, fields, values = {}, wide, submitText = 'Saqlash' }) {
    const opts = {};
    for (const f of fields) {
      if (f.api) {
        const data = await api(f.api);
        const arr = Array.isArray(data) ? data : (data.items || []);
        // API oddiy satrlar massivini qaytarsa (masalan /api/units) —
        // qiymat va yorliq shu satrning o'zi.
        f.options = arr.map((r) => (typeof r === 'string' || typeof r === 'number')
          ? { value: r, label: String(r) }
          : { value: r[f.valueKey || 'id'], label: r[f.labelKey || 'name'] });
      }
    }
    const html = `<div class="form-grid ${wide ? 'g3' : ''}">${fields.map((f) => {
      if (f.type === 'section') return `<div class="form-section">${esc(T(f.label))}</div>`;
      const v = values[f.name] !== undefined ? values[f.name] : (f.default !== undefined ? f.default : '');
      return `<div class="fld ${f.full ? 'full' : ''} ${f.type === 'checkbox' ? 'fld-chk' : ''}">
        ${f.type === 'checkbox' ? '' : `<label>${esc(T(f.label))}${f.required ? ' *' : ''}</label>`}
        ${(FIELDS[f.type] || FIELDS.text)(f, v)}
        ${f.hint ? `<small class="hint">${T(f.hint)}</small>` : ''}</div>`;
    }).join('')}</div>`;
    return new Promise((resolve) => {
      const m = modal({ title, body: html, wide });
      m.foot.innerHTML = `<button class="btn" data-close>${esc(T('Bekor'))}</button>
        <button class="btn primary" id="fm-ok">${esc(T(submitText))}</button>`;
      m.foot.querySelector('[data-close]').onclick = () => m.close();
      m.body.querySelectorAll('.chip').forEach((ch) => ch.onclick = () => {
        ch.classList.toggle('on');
        ch.querySelector('input').checked = ch.classList.contains('on');
      });
      let done = false;
      const submit = () => {
        const out = {};
        for (const f of fields) {
          if (f.type === 'section') continue;
          if (f.type === 'multiselect') {
            out[f.name] = [...m.body.querySelectorAll(`[data-multi="${f.name}"] input:checked`)].map((i) => i.value);
          } else if (f.type === 'checkbox') {
            const el = m.body.querySelector(`[name="${f.name}"]`);
            out[f.name] = el ? el.checked : false;
          } else {
            const el = m.body.querySelector(`[name="${f.name}"]`);
            if (el) out[f.name] = el.value;
          }
          if (f.required && (out[f.name] === '' || out[f.name] === null)) {
            toast(`«${f.label}» bo'lishi shart`, 'err');
            return;
          }
          if ((f.type === 'number' || f.type === 'money') && out[f.name] !== '') out[f.name] = parseNum(out[f.name]);
        }
        done = true;
        resolve(out);
        m.close();
      };
      m.foot.querySelector('#fm-ok').onclick = submit;
      m.onClose = () => { if (!done) resolve(null); };
      m.body.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.tagName !== 'TEXTAREA') submit(); });
      setTimeout(() => { const f = m.body.querySelector('input,select,textarea'); if (f) f.focus(); }, 60);
    });
  }

  /* --------------------------------------------------------------- jadval
     Sarlavha va bo'sh holat matni T() orqali o'tadi: barcha jadvallar
     shu bitta funksiya orqali chizilgani uchun tarjima ham shu yerda qoplanadi. */
  function table(columns, rows, opts = {}) {
    const head = columns.map((c) => `<th data-k="${c.key}" class="${c.align === 'right' ? 'ta-r' : ''}">${esc(T(c.label))}${opts.sortKey === c.key ? (opts.sortDir < 0 ? ' ▼' : ' ▲') : ''}</th>`).join('');
    const frow = opts.filters ? `<tr class="filter-row">${columns.map((c) => {
      const f = opts.filters[c.key];
      if (!f) return '<th></th>';
      if (f.type === 'select') {
        const cur = f.value || '';
        return `<th><select class="col-filter" data-k="${c.key}"><option value="">${esc(T('Barchasi'))}</option>${(f.options || []).map((o) => `<option value="${esc(o.value)}"${String(o.value) === String(cur) ? ' selected' : ''}>${esc(T(o.label))}</option>`).join('')}</select></th>`;
      }
      if (f.type === 'date') {
        return `<th><input class="col-filter" data-k="${c.key}" type="date" value="${esc(f.value || '')}" placeholder="${esc(T(f.ph || 'Sana'))}"></th>`;
      }
      return `<th><input class="col-filter" data-k="${c.key}" type="text" inputmode="numeric" value="${esc(f.value || '')}" placeholder="${esc(T(f.ph || 'Filtrlash'))}"></th>`;
    }).join('')}</tr>` : '';
    const body = rows.length ? rows.map((r, i) => `<tr data-i="${i}">${columns.map((c) => {
      // Xavfsizlik: render natijasi STANDART holda escape qilinadi — shunda
      // mahsulot/mijoz/aksiya nomi kabi foydalanuvchi ma'lumoti XSS qilib
      // chiqmaydi. Agar render ataylab ishonchli HTML (tugma, yorliq) qurayotgan
      // bo'lsa, ustun `raw: true` bilan belgilanadi va natija o'zgartirilmaydi.
      let v;
      if (c.render) { v = c.render(r, i, rows); if (!c.raw) v = esc(v); }
      else { v = esc(r[c.key]); }
      return `<td class="${c.align === 'right' ? 'ta-r' : ''} ${c.cls || ''}">${v}</td>`;
    }).join('')}</tr>`).join('')
      : `<tr><td colspan="${columns.length}" class="empty">${esc(T(opts.empty || 'Maʼlumot yoʻq'))}</td></tr>`;
    return `<table class="grid"><thead><tr>${head}</tr>${frow}</thead><tbody>${body}</tbody></table>`;
  }

  function bindSort(el, cb) {
    el.querySelectorAll('th[data-k]').forEach((th) => {
      th.onclick = () => cb(th.dataset.k);
    });
  }

  /* -------------------------------------------------------------- grafiklar */
  const PALETTE = ['#2f6df6', '#12b886', '#f59f00', '#e8590c', '#9c36b5', '#1098ad', '#e64980', '#495057'];

  function chart(canvas, cfg) {
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const W = canvas.clientWidth || 600, H = canvas.clientHeight || 260;
    canvas.width = W * dpr; canvas.height = H * dpr;
    const c = canvas.getContext('2d');
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, W, H);
    const labels = cfg.labels || [];
    const series = (cfg.series || []).filter((s) => s && s.data);
    const type = cfg.type || 'bar';
    const pad = { l: 58, r: 12, t: 14, b: 30 };
    const maxOf = () => {
      let mx = 0;
      series.forEach((s) => s.data.forEach((v) => { mx = Math.max(mx, Number(v) || 0); }));
      return mx || 1;
    };

    if (type === 'pie' || type === 'doughnut') {
      const data = series[0] ? series[0].data : [];
      const total = data.reduce((a, b) => a + (Number(b) || 0), 0) || 1;
      const cx = W * 0.34, cy = H / 2, R = Math.min(W * 0.3, H / 2 - 10);
      let a0 = -Math.PI / 2;
      data.forEach((v, i) => {
        const a1 = a0 + (Number(v) || 0) / total * Math.PI * 2;
        c.beginPath(); c.moveTo(cx, cy); c.arc(cx, cy, R, a0, a1); c.closePath();
        c.fillStyle = PALETTE[i % PALETTE.length]; c.fill();
        a0 = a1;
      });
      if (type === 'doughnut') {
        c.globalCompositeOperation = 'destination-out';
        c.beginPath(); c.arc(cx, cy, R * 0.55, 0, Math.PI * 2); c.fill();
        c.globalCompositeOperation = 'source-over';
      }
      c.font = '12px system-ui, sans-serif'; c.textAlign = 'left'; c.textBaseline = 'middle';
      labels.slice(0, 8).forEach((l, i) => {
        const y = 18 + i * 20;
        c.fillStyle = PALETTE[i % PALETTE.length]; c.fillRect(W * 0.66, y - 5, 10, 10);
        c.fillStyle = '#495057';
        const pct = Math.round((Number(data[i]) || 0) / total * 100);
        c.fillText(`${String(l).slice(0, 18)} — ${pct}%`, W * 0.66 + 16, y);
      });
      return;
    }

    const mx = maxOf();
    const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
    c.strokeStyle = '#e9ecef'; c.lineWidth = 1;
    c.font = '11px system-ui, sans-serif'; c.fillStyle = '#868e96'; c.textAlign = 'right';
    for (let i = 0; i <= 4; i++) {
      const y = pad.t + ph - (ph * i / 4);
      c.beginPath(); c.moveTo(pad.l, y); c.lineTo(W - pad.r, y); c.stroke();
      c.fillText(short(mx * i / 4), pad.l - 6, y + 3);
    }
    const n = Math.max(labels.length, 1);
    if (type === 'line') {
      series.forEach((s, si) => {
        c.beginPath(); c.lineWidth = 2; c.strokeStyle = s.color || PALETTE[si % PALETTE.length];
        s.data.forEach((v, i) => {
          const x = pad.l + (pw / n) * (i + 0.5);
          const y = pad.t + ph - (Number(v) || 0) / mx * ph;
          i ? c.lineTo(x, y) : c.moveTo(x, y);
        });
        c.stroke();
        c.fillStyle = s.color || PALETTE[si % PALETTE.length];
        s.data.forEach((v, i) => {
          const x = pad.l + (pw / n) * (i + 0.5);
          const y = pad.t + ph - (Number(v) || 0) / mx * ph;
          c.beginPath(); c.arc(x, y, 2.5, 0, Math.PI * 2); c.fill();
        });
      });
    } else {
      const bw = Math.max(4, (pw / n) * 0.62 / series.length);
      series.forEach((s, si) => {
        c.fillStyle = s.color || PALETTE[si % PALETTE.length];
        s.data.forEach((v, i) => {
          const x = pad.l + (pw / n) * (i + 0.5) - (bw * series.length) / 2 + bw * si;
          const h = (Number(v) || 0) / mx * ph;
          c.fillRect(x, pad.t + ph - h, bw, h);
        });
      });
    }
    c.fillStyle = '#868e96'; c.textAlign = 'center';
    const step = Math.ceil(n / Math.max(4, Math.floor(pw / 62)));
    labels.forEach((l, i) => {
      if (i % step) return;
      const x = pad.l + (pw / n) * (i + 0.5);
      c.fillText(String(l), x, H - pad.b + 14);
    });
  }

  function short(v) {
    v = Number(v) || 0;
    if (Math.abs(v) >= 1e9) return (v / 1e9).toFixed(1) + ' mlrd';
    if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + ' mln';
    if (Math.abs(v) >= 1e3) return Math.round(v / 1e3) + ' ming';
    return String(Math.round(v));
  }

  /* ------------------------------------------------------------- eksport */
  function download(name, text, mime = 'text/csv;charset=utf-8') {
    const blob = new Blob([text], { type: mime });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  function toCSV(rows, headers) {
    if (!rows.length) return '';
    const keys = headers || Object.keys(rows[0]);
    const esc2 = (v) => {
      const s = v === null || v === undefined ? '' : String(v);
      return /[;"\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    return '\ufeff' + [keys.join(';')].concat(rows.map((r) => keys.map((k) => esc2(r[k])).join(';'))).join('\n');
  }

  function printHTML(html, title = 'Chek') {
    const w = window.open('', '_blank', 'width=380,height=640');
    if (!w) { toast('Brauzer yangi oynani blokladi', 'err'); return; }
    w.document.write(`<html><head><title>${esc(title)}</title>
      <style>body{font-family:'Courier New',monospace;font-size:12px;width:280px;margin:8px auto}
      h4{text-align:center;margin:4px 0}table{width:100%;border-collapse:collapse}
      td{padding:1px 0;vertical-align:top}.r{text-align:right}hr{border:none;border-top:1px dashed #000}
      .muted{color:#333;font-size:11px}</style></head><body>${html}<script>setTimeout(()=>window.print(),250)<\/script></body></html>`);
    w.document.close();
  }

  /* --------------------------------------------------------- sirt (state) */
  const store = {
    get(k, d = null) { try { const v = localStorage.getItem('pos.' + k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem('pos.' + k, JSON.stringify(v)); } catch (e) { } },
    del(k) { try { localStorage.removeItem('pos.' + k); } catch (e) { } },
  };

  /* Ikonka: yagona chiziqli SVG to'plam (base.html dagi window.POS_ICONS).
     Dinamik quriladigan joylarda (CRUD tugmalari, jadval amallari) ham
     emoji emas, shu SVG ishlatiladi. */
  const icon = (name) => (window.POS_ICONS && window.POS_ICONS[name]) || '';

  /* ------------------------------------------------- Jonli jadval (filtr bilan) */
  /* POS.liveTable(el, columns, rows, opts) — el ichiga filtr bilan jadval chizadi.
     Har bir ustunga avtomatik filtr qatori qo'shiladi.
     Matn — qism moslik; son — prefix/aniq/oraliq/taqqoslash (Panel.applyColFilters
     bilan bir xil mantiq).
     opts: { empty, onRow, after, filters (mavjud holat) } */
  function liveTable(el, columns, rows, opts = {}) {
    if (!el) return;
    const filters = {};
    columns.forEach((c) => {
      if (c.noFilter) return;
      // Son ustunini aniqlash: `type: 'number'` yoki o'ng tekislash + birinchi
      // qatorda son. Bo'sh ro'yxatda rows[0] yo'q — shuning uchun faqat
      // o'ng tekislash asosida son deb olinadi (aks holda son ustuniga matn
      // filtri kiritilardi).
      const isNum = c.type === 'number' || (c.align === 'right' && (rows.length === 0 || typeof rows[0]?.[c.key] === 'number'));
      const isDate = c.type === 'date' || /_at$|^date$/.test(c.key);
      filters[c.key] = { value: '', type: isDate ? 'date' : (isNum ? 'number' : 'text') };
    });
    function matchNum(v, s) {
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
    function matchDate(v, s) {
      // Sana filtri: «2026» → yil, «2026-12» → oy, «2026-12-11» → kun
      const sv = String(v).slice(0, 10);
      if (s.length === 4) return sv.startsWith(s);
      if (s.length === 7) return sv.startsWith(s);
      return sv === s;
    }
    function draw() {
      const active = Object.entries(filters).filter(([, f]) => f.value !== '');
      let filtered = rows;
      if (active.length) {
        filtered = rows.filter((r) => active.every(([k, f]) => {
          const v = r[k];
          if (v === null || v === undefined) return false;
          if (f.type === 'number') return matchNum(v, String(f.value).trim());
          if (f.type === 'date') return matchDate(v, String(f.value).trim());
          return String(v).toLowerCase().includes(String(f.value).toLowerCase());
        }));
      }
      el.innerHTML = POS.table(columns, filtered, { empty: opts.empty, filters });
      el.querySelectorAll('.col-filter').forEach((inp) => {
        const k = inp.dataset.k;
        const ev = inp.tagName === 'SELECT' ? 'change' : 'input';
        inp.addEventListener(ev, () => { filters[k].value = inp.value; draw(); });
      });
      if (opts.onRow) {
        el.querySelectorAll('tbody tr').forEach((tr, i) => {
          if (!filtered[i]) return;
          tr.classList.add('clickable');
          tr.onclick = () => opts.onRow(filtered[i]);
        });
      }
      if (opts.after) opts.after(filtered);
    }
    draw();
  }

  return { api, money, money2, num, parseNum, unit, esc, dt, today, monthStart, daysAgo, debounce, toast, modal,
    confirmDlg, promptNum, formModal, table, bindSort, chart, download, toCSV, printHTML, store, icon, liveTable,
    BOOT: window.BOOT || null };
})();

window.POS = POS;

/* -------------------------------------------------------------------- sarlavha: umumiy ishga tushirish */
document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-logout]');
  if (t) {
    e.preventDefault();
    if (document.querySelector('.modal-wrap.show')) return;   // tasdiq oynasi allaqachon ochiq
    POS.confirmDlg(window.t ? window.t('Chiqishni tasdiqlaysizmi?') : 'Chiqishni tasdiqlaysizmi?',
                   window.t ? window.t('Chiqish') : 'Chiqish')
      .then((ok) => { if (ok) window.location = '/logout'; });
  }
});

