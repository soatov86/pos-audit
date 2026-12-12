/* Savdo terminali (POS) — interfeys mantiqi */
'use strict';

const S = {
  boot: null,
  cats: [],
  prods: [],
  cat: 0,
  q: '',
  cart: [],            // {product_id, name, sku, qty, price, discount, note, track, stock}
  customer: null,
  discountPercent: 0,
  method: 'cash',
  payments: [],        // {method, amount, tip}
  tender: 0,
  preview: null,
  mode: 'sale',        // sale | return | exchange
  returnSrc: null,
  heldId: null,
  lastSale: null,
};

const $ = (s) => document.querySelector(s);
const money = POS.money;
/* Ikonka: yagona chiziqli SVG to'plam (base.html dagi window.POS_ICONS).
   Dinamik quriladigan joylarda (to'lov tugmalari, kategoriya, pauza) ham
   emoji emas, shu SVG ishlatiladi. */
const icon = (name) => (window.POS_ICONS && window.POS_ICONS[name]) || '';
/* Valyuta nomi tildan bog'liq (so'm / UZS / сум) — server BOOT orqali beradi.
   Matn ichida qo'lda "so'm" yozilmaydi: aks holda boshqa tilda o'zbekcha
   qoladi. */
const cur = () => (window.BOOT && window.BOOT.money) || "so'm";

/* ================================ yuklash ================================ */
async function boot() {
  try {
    S.boot = await POS.api('/api/bootstrap');
  } catch (e) {
    POS.toast(e.message || "Serverga ulanib bo'lmadi", 'err', 6000);
    return;
  }
  S.cats = S.boot.categories;
  renderCats();
  await loadProducts();
  restoreCart();
  renderCart();
  // Savatcha localStorage'dan tiklangan bo'lsa, jami/chegirma/soliq ham
  // serverdan qayta hisoblanadi — aks holda qatorlar ko'rinib, summalar 0 qoladi.
  await updatePreview();
  refreshHeld();
  updateShiftButton();
  $('#pm-bonus').style.display = S.boot.settings.loyalty_value > 0 ? '' : 'none';
  $('#q').focus();
}

async function loadProducts() {
  const p = new URLSearchParams({ limit: 400, search: S.q });
  if (S.cat) p.set('category_id', S.cat);
  let data;
  try {
    data = await POS.api('/api/products?' + p);
  } catch (e) { POS.toast(e.message, 'err'); return; }
  S.prods = data.items;
  renderGrid();
}

/* ================================ katalog ================================ */
function renderCats() {
  const box = $('#cats');
  box.innerHTML = `<button class="pos-cat ${S.cat === 0 ? 'on' : ''}" data-c="0">${t('Barchasi')}</button>` +
    S.cats.map((c) => `<button class="pos-cat ${S.cat === c.id ? 'on' : ''}" data-c="${c.id}">
      <span style="width:8px;height:8px;border-radius:50%;background:${POS.esc(c.color)};display:inline-block"></span>
      ${POS.esc(t(c.name))}</button>`).join('') +
    `<button class="pos-cat" data-c="-1">${icon('wrench')} ${t('Xizmatlar')}</button>`;
  box.querySelectorAll('.pos-cat').forEach((b) => b.onclick = () => {
    const v = parseInt(b.dataset.c, 10);
    S.cat = v === -1 ? -1 : v;
    box.querySelectorAll('.pos-cat').forEach((x) => x.classList.remove('on'));
    b.classList.add('on');
    loadProducts();
  });
}

function renderGrid() {
  const grid = $('#grid');
  let items = S.prods;
  if (S.cat === -1) items = items.filter((p) => p.is_service);
  grid.innerHTML = items.map((p) => {
    const st = p.is_service ? '' : stockBadge(p);
    return `<div class="ptile ${p.is_service ? 'svc' : ''}" data-id="${p.id}">
      ${st}<div class="nm">${POS.esc(t(p.name))}</div>
      <div class="sk">${POS.esc(p.sku)}${p.variant_label ? ' · ' + POS.esc(p.variant_label) : ''}</div>
      <div class="pr">${money(p.price)}</div>
      ${p.is_service ? `<div class="badge">${t('xizmat')}</div>` : ''}
    </div>`;
  }).join('') || `<div class="cart-empty">${t('Hech narsa topilmadi')}</div>`;
  grid.querySelectorAll('.ptile').forEach((t) => t.onclick = () => addProduct(parseInt(t.dataset.id, 10)));
}

function stockBadge(p) {
  const q = p.stock_here !== undefined ? p.stock_here : p.stock;
  if (!p.track_stock) return '';
  if (q <= 0) return `<span class="st no">${t('tugagan')}</span>`;
  if (q <= p.min_stock) return `<span class="st low">${POS.num(q)}</span>`;
  return `<span class="st">${POS.num(q)}</span>`;
}

/* ================================ savatcha ================================ */
function addProduct(id, qty = 1) {
  const p = S.prods.find((x) => x.id === id);
  if (!p) return;
  const line = S.cart.find((l) => l.product_id === id);
  if (line) line.qty = round3(line.qty + qty);
  else S.cart.push({
    product_id: id, name: p.name, sku: p.sku, qty: qty, price: p.price, discount: 0,
    note: '', track: p.track_stock && !p.is_service, stock: p.stock_here ?? p.stock,
    min: p.min_stock,
  });
  afterCartChange();
}

function addCustom() {
  POS.formModal({
    title: t("Qo'lda mahsulot / xizmat qo'shish"),
    fields: [
      { name: 'name', label: t('Nomi'), required: true, full: true },
      { name: 'price', label: t('Narxi (so\'m)'), type: 'money', required: true },
      { name: 'qty', label: t('Miqdor'), type: 'number', default: 1, step: '0.001' },
    ],
  }).then((v) => {
    if (!v) return;
    S.cart.push({
      product_id: null, custom: true, name: v.name, sku: '', qty: POS.parseNum(v.qty) || 1,
      price: POS.parseNum(v.price), discount: 0, note: '', track: false, stock: 0, min: 0,
    });
    afterCartChange();
  });
}

async function scan(code) {
  try {
    const p = await POS.api('/api/products/scan/' + encodeURIComponent(code));
    addProduct(p.id);
    POS.toast(t('{0} qo\'shildi').replace('{0}', POS.esc(p.name)), 'ok', 1400);
  } catch (e) {
    POS.toast(POS.esc(e.message), 'err');
    const add = await POS.confirmDlg(`${POS.esc(e.message)}.<br>${t('Buni qo\'lda narxli mahsulot sifatida qo\'shamizmi?')}`);
    if (add) {
      S.cart.push({
        product_id: null, custom: true, name: t('Shttrix') + ' ' + code, sku: code, qty: 1,
        price: 0, discount: 0, note: '', track: false, stock: 0, min: 0,
      });
      afterCartChange();
    }
  }
}

function round3(v) { return Math.round(v * 1000) / 1000; }

function afterCartChange() {
  saveCart();
  renderCart();
  updatePreview();
}

function renderCart() {
  const box = $('#cart');
  if (!S.cart.length) {
    box.innerHTML = `<div class="cart-empty">${t('Savatcha boʻsh.')}<br>${t('Mahsulotni tanlang yoki shttrixni skanerlang.')}</div>`;
  } else {
    box.innerHTML = S.cart.map((l, i) => `
      <div class="citem" data-i="${i}">
        <div>
          <div class="cn">${POS.esc(t(l.name))}</div>
          <div class="cs">${POS.esc(l.sku || '')}${l.price ? ' · ' + t(money(l.price) + ' ' + cur()) : ''}
            ${l.promo ? ' · <b style="color:#9c36b5">' + POS.esc(t(l.promo)) + '</b>' : ''}</div>
          <div class="ctl">
            <button data-act="dec">−</button>
            <input class="mono" data-act="qty" value="${POS.num(l.qty)}">
            <button data-act="inc">+</button>
            <button data-act="price" title="${t('Narxni o\'zgartirish')}" ${canPrice() ? '' : 'disabled'}>₸</button>
            <button data-act="line-dis" title="${t('Qator chegirmasi')}">%</button>
            <button class="del" data-act="del" title="${t('O\'chirish')}">${icon('trash')}</button>
          </div>
        </div>
        <div class="cp mono" data-total="${i}">${money(l.lineTotal !== undefined ? l.lineTotal : l.qty * l.price)}</div>
      </div>`).join('');
    box.querySelectorAll('.citem').forEach((el) => {
      const i = parseInt(el.dataset.i, 10);
      el.querySelectorAll('[data-act]').forEach((b) => {
        const act = b.dataset.act;
        if (act === 'inc') b.onclick = () => { S.cart[i].qty = round3(S.cart[i].qty + 1); afterCartChange(); };
        if (act === 'dec') b.onclick = () => {
          S.cart[i].qty = round3(S.cart[i].qty - 1);
          if (S.cart[i].qty <= 0) S.cart.splice(i, 1);
          afterCartChange();
        };
        if (act === 'del') b.onclick = () => { S.cart.splice(i, 1); afterCartChange(); };
        if (act === 'qty') b.onchange = () => {
          const v = POS.parseNum(b.value);
          if (v <= 0) S.cart.splice(i, 1); else S.cart[i].qty = round3(v);
          afterCartChange();
        };
        if (act === 'price') b.onclick = () => editPrice(i);
        if (act === 'line-dis') b.onclick = () => lineDiscount(i);
      });
    });
  }
  $('#who').innerHTML = S.customer
    ? `${t('Mijoz')}: <b>${POS.esc(S.customer.name)}</b> · ${S.customer.points || 0} ${t('ball')}`
    : t('Mijoz: chakana');
  $('#cart-title').textContent = S.mode === 'sale' ? t('Savatcha')
    : (S.mode === 'return' ? t('Qaytarish') : t('Almashirish')) + (S.returnSrc ? ` · ${S.returnSrc.number}` : '');
}

function canPrice() { return S.boot.user.perms.includes('price.override') || S.boot.user.perms.includes('*'); }

async function editPrice(i) {
  if (!canPrice()) { POS.toast(t('Narxni o\'zgartirish uchun ruxsat yo\'q'), 'err'); return; }
  const v = await POS.promptNum(t('Yangi narx (so\'m)'), S.cart[i].price);
  S.cart[i].price = Math.max(0, v);
  afterCartChange();
}

async function lineDiscount(i) {
  const line = S.cart[i];
  const gross = line.qty * line.price;
  const v = await POS.promptNum('Qator chegirmasi (so\'m)', line.discount || 0,
    t(`Maksimum: ${money(gross)} so'm`));
  S.cart[i].discount = Math.max(0, Math.min(v, gross));
  afterCartChange();
}

function payload() {
  return {
    items: S.cart.map((l) => ({
      product_id: l.product_id, name: l.name, sku: l.sku, qty: l.qty, price: l.price,
      discount: l.discount, note: l.note, custom: !!l.custom,
    })),
    customer_id: S.customer ? S.customer.id : null,
    discount_percent: S.discountPercent,
    use_promotions: S.mode === 'sale',
    kind: S.mode,
    original_sale_id: S.returnSrc ? S.returnSrc.id : null,
    allow_price: canPrice(),
  };
}

async function updatePreview() {
  if (!S.cart.length) {
    S.preview = null;
    setSums({ subtotal: 0, discount_total: 0, tax_total: 0, total: 0, promotions: [] });
    S.cart.forEach((l) => { l.lineTotal = 0; l.promo = ''; });
    renderCart();
    // Bo'sh savatchada ham qaytimni qayta hisoblash kerak: aks holda
    // "Savatchani tozalash"dan keyin eski qaytim summasi ko'rinib qoladi.
    updateChange();
    return;
  }
  try {
    const p = await POS.api('/api/preview', { method: 'POST', body: payload() });
    S.preview = p;
    S.cart.forEach((l, i) => {
      const pl = p.lines[i];
      if (pl) { l.lineTotal = pl.total; l.promo = pl.promo; }
    });
    renderCart();
    setSums(p);
    updateChange();
  } catch (e) {
    POS.toast(POS.esc(e.message), 'err');
  }
}

function setSums(p) {
  $('#s-sub').textContent = money(p.subtotal);
  $('#s-dis').textContent = '−' + money(p.discount_total);
  const inc = S.boot.settings.tax_included;
  $('#s-tax-label').textContent = inc
    ? t(`Soliq (${S.boot.settings.tax_percent}% ichida)`) : t('Soliq');
  $('#s-tax').textContent = money(p.tax_total);
  $('#s-total').textContent = money(p.total);
  const pr = (p.promotions || []).map((x) => t(x.name)).join(', ');
  $('#s-promo-row').style.display = pr ? '' : 'none';
  $('#s-promo').innerHTML = pr ? `${icon('target')} ${POS.esc(pr)}` : '';
}

function totalDue() { return S.preview ? S.preview.total : 0; }

function updateChange() {
  // Eslatma: S.method hech qachon 'bonus' da qolmaydi — useBonus() har doim
  // setMethod('cash') chaqiradi (ball S.payments ga yoziladi). Shart zaxira
  // sifatida saqlangan: bonus to'lov maydoniga qo'shilmasligi kerak.
  const paid = paidTotal() + (S.method === 'bonus' ? 0 : (S.tender || 0));
  const due = totalDue();
  const change = Math.max(0, paid - due);
  $('#s-change').textContent = money(change);
  $('#s-change').className = 'mono ' + (change > 0 ? 'neg' : '');
}

function paidTotal() { return S.payments.reduce((a, p) => a + (Number(p.amount) || 0), 0); }

/* ================================ saqlash ================================ */
function saveCart() {
  POS.store.set('cart.' + S.boot.user.id, {
    cart: S.cart, customer: S.customer, discountPercent: S.discountPercent,
    mode: S.mode, returnSrc: S.returnSrc, heldId: S.heldId,
  });
}
function restoreCart() {
  const d = POS.store.get('cart.' + S.boot.user.id);
  if (d && Array.isArray(d.cart)) {
    S.cart = d.cart; S.customer = d.customer; S.discountPercent = d.discountPercent || 0;
    S.mode = d.mode || 'sale'; S.returnSrc = d.returnSrc || null;
    // Saqlangan savatcha boshqa tilda yozilgan bo'lishi mumkin: promo nomi
    // serverdan kelgan xom matn edi, tiklashda qaytadan tarjima qilinadi.
    S.cart.forEach((l) => { if (l.promo) l.promo = t(l.promo); });
  }
}
function clearCart(silent) {
  S.cart = []; S.customer = null; S.discountPercent = 0; S.payments = []; S.tender = 0;
  S.mode = 'sale'; S.returnSrc = null; S.heldId = null;
  $('#tender').value = '';
  POS.store.del('cart.' + S.boot.user.id);
  renderCart(); updatePreview();
  if (!silent) { $('#q').focus(); }
}

/* ================================ mijoz ================================ */
async function pickCustomer() {
  const m = POS.modal({ title: t('Mijozni tanlash') });
  m.body.innerHTML = `<div class="toolbar"><input id="cs" class="grow" placeholder="${t('Ism, telefon yoki karta raqami')}">
      <button class="btn" id="c-new">${icon('plus')} ${t('Yangi mijoz')}</button></div>
    <div id="cres" class="scroll-x"></div>`;
  m.foot.innerHTML = `<button class="btn" id="c-none">${t('Chakana savdo')}</button><button class="btn" data-close>${t('Bekor')}</button>`;
  const run = async () => {
    let list;
    try {
      list = await POS.api('/api/customers?search=' + encodeURIComponent($('#cs').value) + '&limit=40');
    } catch (e) { POS.toast(e.message, 'err'); return; }
    $('#cres').innerHTML = POS.table([
      { key: 'name', label: t('Ism') },
      { key: 'phone', label: t('Telefon') },
      { key: 'card_number', label: t('Karta') },
      { key: 'points', label: t('Ball'), align: 'right' },
      { key: 'discount_percent', label: t('Chegirma %'), align: 'right' },
    ], list);
    $('#cres').querySelectorAll('tbody tr').forEach((tr, i) => {
      if (!list[i]) return;   // bo'sh natijadagi «Ma'lumot yo'q» satri
      tr.classList.add('clickable');
      tr.onclick = () => { setCustomer(list[i]); m.close(); };
    });
  };
  $('#cs').oninput = POS.debounce(run, 220);
  $('#c-none').onclick = () => { S.customer = null; renderCart(); updatePreview(); m.close(); };
  $('#c-new').onclick = async () => {
    const v = await POS.formModal({
      title: t('Yangi mijoz'),
      fields: [
        { name: 'name', label: t('F.I.Sh.'), required: true, full: true },
        { name: 'phone', label: t('Telefon') }, { name: 'email', label: 'Email' },
        { name: 'card_number', label: t('Mijoz karta raqami') },
        { name: 'discount_percent', label: t('Doimiy chegirma %'), type: 'number' },
        { name: 'note', label: t('Izoh'), type: 'textarea', full: true },
      ],
    });
    if (!v) return;
    try {
      const r = await POS.api('/api/customers', { method: 'POST', body: v });
      setCustomer({ id: r.id, ...v, points: 0 });
      m.close();
    } catch (e) { POS.toast(e.message, 'err', 5000); }
  };
  run();
  setTimeout(() => $('#cs').focus(), 80);
}

function setCustomer(c) {
  S.customer = c;
  POS.toast({ html: t('Mijoz: {0} · {1} ball').replace('{0}', `<b>${POS.esc(c.name)}</b>`).replace('{1}', c.points || 0) }, 'ok', 1800);
  renderCart(); updatePreview();
}

/* ================================ chegirma ================================ */
async function globalDiscount() {
  const v = await POS.promptNum(t('Umumiy chegirma (%)'), S.discountPercent,
    t('Mijozning doimiy chegirmasi avtomatik qo\'shiladi'));
  S.discountPercent = Math.max(0, Math.min(100, v));
  updatePreview();
}

/* ================================ to'lov ================================ */
function setMethod(m) {
  S.method = m;
  document.querySelectorAll('.pm').forEach((b) => b.classList.toggle('on', b.dataset.m === m));
  $('#pay-extra').style.display = m === 'bonus' ? 'none' : '';
  if (m === 'bonus') useBonus(); else updateChange();
}

async function useBonus() {
  if (!S.customer) { POS.toast(t('Ballar uchun mijozni tanlang (F4)'), 'warn'); setMethod('cash'); return; }
  let cust;
  try {
    cust = await POS.api('/api/customers/' + S.customer.id);
  } catch (e) { POS.toast(e.message, 'err'); setMethod('cash'); return; }
  S.customer = cust;
  const val = S.boot.settings.loyalty_value;
  const maxByPoints = cust.points * val;
  const due = Math.max(0, totalDue() - paidTotal());
  const use = Math.min(maxByPoints, due);
  if (use <= 0) { POS.toast(t('Ishlatish uchun ball yetarli emas'), 'warn'); setMethod('cash'); return; }
  S.payments.push({ method: 'bonus', amount: Math.round(use * 1000) / 1000, tip: 0 });
  // Ball qo'shilgach naqd/naqdsiz to'lov maydoni QOLGAN summaga tushiriladi,
  // aks holda tender (masalan "Aniq" tugmasi bilan to'ldirilgan) ball bilan birga
  // ishlanadi va mijozga asossiz qaytim hisoblanadi.
  S.tender = Math.max(0, Math.round((totalDue() - paidTotal()) * 1000) / 1000);
  const tt = $('#tt');
  if (tt) tt.value = POS.money2(S.tender);
  const td = $('#tender');
  if (td) td.value = POS.money2(S.tender);
  POS.toast(t('{0} ga {1} ball yechildi').replace('{0}', money(use)).replace('{1}', Math.round(use / val)), 'ok');
  setMethod('cash');
  renderCart();
  updateChange();
}

function quickCash(v) {
  const due = Math.max(0, totalDue() - paidTotal());
  if (v === 'exact') S.tender = due;
  else if (v === 'rest') S.tender = due;
  else S.tender = POS.parseNum($('#tender').value) + v;
  $('#tender').value = POS.money2(S.tender);
  updateChange();
}

async function openPayment() {
  if (!S.cart.length) { POS.toast(t('Savatcha bo\'sh'), 'warn'); return; }
  await updatePreview();
  const due = totalDue();
  if (S.mode === 'sale') {
    S.payments = []; S.tender = due;
    $('#tender').value = POS.money2(due);
    updateChange();
    await payAndClose();
  } else {
    await payAndClose();
  }
}

/* To'lov/qaytarish oynasi. Rejim (sale/return/exchange) S.mode dan olinadi —
   tashqaridan parametr berilmaydi (avval { payKind } yuborilardi, funksiya
   uni qabul qilmagani uchun jim tekshirilmay qolardi). */
async function payAndClose() {
  const due = totalDue();
  const isReturn = S.mode !== 'sale';
  const m = POS.modal({ title: isReturn ? t('Qaytarishni rasmiylashtirish') : t('To\'lov'), wide: false });
  const render = () => {
    const paid = paidTotal();
    m.body.innerHTML = `
      <div class="sumrow big"><span>${isReturn ? t('Qaytariladi') : t('To\'lanadi')}</span><span class="mono">${money(due)}</span></div>
      ${S.payments.length ? `<div class="panel mb"><div class="pb">
        ${S.payments.map((p, i) => `<div class="sumrow"><span>${methodName(p.method)} ${p.tip ? `(${t('Uchuncha')} ${money(p.tip)})` : ''}</span>
          <span class="mono">${money(p.amount)} <button class="btn sm ghost" data-rm="${i}">${icon('x')}</button></span></div>`).join('')}
      </div></div>` : ''}
      <div class="pay-methods">
        ${isReturn ? `<button class="pm on" data-m="${S.payments[0] ? S.payments[0].method : (S.returnPayMethod || 'cash')}">
            ${methodName(isReturn ? (S.payments[0] ? S.payments[0].method : (S.returnPayMethod || 'cash')) : 'cash')}</button>`
        : ['cash', 'card', 'transfer', 'bonus'].map((x) =>
          `<button class="pm ${S.method === x ? 'on' : ''}" data-m="${x}">${methodName(x)}</button>`).join('')}
      </div>
      ${isReturn ? '' : `
      <div class="fld"><label>${t('To\'lov summasi')}</label>
        <input id="tt" class="mono" value="${POS.money2(S.tender)}" style="font-size:18px"></div>
      <div class="pos-kbd">
        <button data-c="500">500</button><button data-c="1000">1 000</button><button data-c="2000">2 000</button>
        <button data-c="5000">5 000</button><button data-c="10000">10 000</button><button data-c="20000">20 000</button>
        <button data-c="50000">50 000</button><button data-c="exact">${t('Aniq')}</button>
        <button class="wide" data-tip="-1">− ${t('uchuncha')}</button><button class="wide" data-tip="1">+ ${t('uchuncha')}</button>
      </div>
      <div class="sumrow mt"><span>${t('Qaytim')}</span><span class="mono" id="ch">${money(Math.max(0, S.tender + paid - due))}</span></div>`}
      ${S.customer && !isReturn ? `<div class="hint mt">${t('Mijoz:')}&nbsp;${POS.esc(S.customer.name)} · ${S.customer.points || 0} ${t('Ball')}</div>` : ''}
      <div class="fld mt"><label>${t('Hujjat izohi')}</label><input id="note" placeholder="${t('ixtiyoriy')}"></div>`;
    m.body.querySelectorAll('[data-m]').forEach((b) => b.onclick = () => {
      if (isReturn) { S.returnPayMethod = b.dataset.m; render(); return; }
      if (b.dataset.m === 'bonus') { useBonus(); render(); return; }
      setMethod(b.dataset.m); render();
    });
    m.body.querySelectorAll('[data-rm]').forEach((b) => b.onclick = () => {
      S.payments.splice(parseInt(b.dataset.rm, 10), 1); render();
    });
    m.body.querySelectorAll('[data-c]').forEach((b) => b.onclick = () => {
      const v = b.dataset.c;
      if (v === 'exact') S.tender = Math.max(0, due - paidTotal());
      else S.tender = POS.parseNum($('#tt').value) + POS.parseNum(v);
      $('#tt').value = POS.money2(S.tender);
      $('#ch').textContent = money(Math.max(0, S.tender + paidTotal() - due));
    });
    m.body.querySelectorAll('[data-tip]').forEach((b) => b.onclick = () => {
      const step = Number(S.boot.settings.cash_round) || 500;
      S.tip = (S.tip || 0) + Number(b.dataset.tip) * step;
      S.tip = Math.max(0, S.tip);
      /* Matn butunligicha yig'ilsa ("− uchuncha 100") lug'atda shunday kalit
         yo'q va DOM tarjimasi uni topa olmaydi, tugma o'zbekcha qolardi.
         Shuning uchun belgi bilan so'z birga — "+ uchuncha" kaliti orqali
         olinadi (unda summa qismi yo'q), summa oxiriga qo'shiladi. */
      const sign = Number(b.dataset.tip) > 0 ? '+' : '−';
      b.textContent = t(`${sign} uchuncha`) + ' ' + money(S.tip);
    });
    const tt = $('#tt');
    if (tt) tt.oninput = () => {
      S.tender = POS.parseNum(tt.value);
      $('#ch').textContent = money(Math.max(0, S.tender + paidTotal() - due));
    };
  };
  render();
  m.foot.innerHTML = `<button class="btn" data-close>${t('Bekor')}</button>
    ${isReturn ? '' : `<button class="btn" id="split">${icon('plus')} ${t('Bo\'lib to\'lash')}</button>`}
    <button class="btn ok" id="do-pay">${isReturn ? t('Qaytarishni tasdiqlash') : t('To\'lovni qabul qilish')}</button>`;
  const sp = m.foot.querySelector('#split');
  if (sp) sp.onclick = () => {
    const amt = Math.min(S.tender, Math.max(0, due - paidTotal()));
    if (amt <= 0) return;
    S.payments.push({ method: S.method, amount: Math.round(amt * 1000) / 1000, tip: 0 });
    S.tender = Math.max(0, Math.round((S.tender - amt) * 1000) / 1000);
    render();
  };
  m.foot.querySelector('#do-pay').onclick = async () => {
    const btn = m.foot.querySelector('#do-pay');
    btn.disabled = true;
    try {
      const body = payload();
      const note = m.body.querySelector('#note');
      if (note && note.value) body.note = note.value;
      const paid = paidTotal();
      if (S.mode === 'sale') {
        const left = Math.max(0, Math.round((due - paid - S.tender) * 1000) / 1000);
        body.payments = S.payments.slice();
        if (S.tender > 0) body.payments.push({ method: S.method, amount: S.tender, tip: S.tip || 0 });
        if (left > 0.0001) throw new Error(t(`To'lov yetarli emas: yana {0} kerak`).replace('{0}', money(left)));
      } else {
        body.payments = [{ method: S.returnPayMethod || 'cash', amount: due, tip: 0 }];
      }
      if (S.heldId) body.held_id = S.heldId;
      const res = await POS.api('/api/sales', { method: 'POST', body });
      S.lastSale = res;
      S.tip = 0;
      m.close();
      clearCart(true);
      showReceipt(res, true);
      refreshHeld();
    } catch (e) {
      btn.disabled = false;
      POS.toast(POS.esc(e.message), 'err', 5000);
    }
  };
}

function methodName(x) {
  // Tarjima lug'atidan olinadi (avval hardcoded o'zbekcha edi — RU/EN tilida
  // chekda «Naqd», «Karta» bo'lib qolardi). Ikonka — yagona SVG to'plam
  // (window.POS_ICONS, base.html dan); chekda ikonka chiqmaydi (printText).
  const ico = { cash: 'cash', card: 'card', transfer: 'bank', bonus: 'star',
    credit: 'scroll', voucher: 'tag' }[x] || '';
  const label = { cash: 'Naqd', card: 'Karta', transfer: 'O\'tkazma', bonus: 'Ballar',
    credit: 'Krediti', voucher: 'Sertifikat' }[x];
  return label ? `${icon(ico)} ${t(label)}` : x;
}
function methodNameText(x) {
  const label = { cash: 'Naqd', card: 'Karta', transfer: 'O\'tkazma', bonus: 'Ballar',
    credit: 'Krediti', voucher: 'Sertifikat' }[x];
  return label ? t(label) : x;
}

/* ================================ chek ================================ */
function receiptHTML(r) {
  const st = S.boot.settings;
  const loc = r.location || {};
  return `<div class="receipt">
    <h4>${POS.esc(st.company_name)}</h4>
    <div class="ctr">${POS.esc(loc.name || '')}<br>${POS.esc(st.company_address)}<br>${t('Tel')}: ${POS.esc(st.company_phone)}</div>
    <hr>
    <div>${POS.esc(r.number)} · ${POS.esc(r.created_at)}</div>
    <div>${POS.esc(t(r.kind === 'sale' ? 'SOTUV' : r.kind === 'return' ? 'QAYTARISH' : 'ALMASHIRISH'))}
      · ${POS.esc((r.user || {}).name || '')}</div>
    ${r.customer ? `<div>${t('Mijoz:')}&nbsp;${POS.esc(r.customer.name)} ${r.customer.phone ? '(' + POS.esc(r.customer.phone) + ')' : ''}</div>` : ''}
    <hr>
    <table>${r.items.map((i) => `<tr><td colspan="2">${POS.esc(t(i.name))}</td></tr>
      <tr><td>${POS.num(i.qty)} × ${money(i.price)}</td><td class="r">${money(i.total)}</td></tr>
      ${i.discount ? `<tr><td class="mut">${t('chegirma')}</td><td class="r">−${money(i.discount)}</td></tr>` : ''}`).join('')}
    </table>
    <hr>
    <table>
      <tr><td>${t('Mahsulotlar')}</td><td class="r">${money(r.subtotal)}</td></tr>
      ${r.discount_total ? `<tr><td>${t('Chegirma')}</td><td class="r">−${money(r.discount_total)}</td></tr>` : ''}
      <tr><td>${t('Soliq')}</td><td class="r">${money(r.tax_total)}</td></tr>
      ${r.tip ? `<tr><td>${t('Uchuncha')}</td><td class="r">${money(r.tip)}</td></tr>` : ''}
      <tr><td><b>${t('JAMI')}</b></td><td class="r"><b>${money(r.total)}</b></td></tr>
      ${r.payments.map((p) => `<tr><td>${methodNameText(p.method)}</td><td class="r">${money(p.amount)}</td></tr>`).join('')}
      ${r.change ? `<tr><td>${t('Qaytim')}</td><td class="r">${money(r.change)}</td></tr>` : ''}
    </table>
    <hr>
    ${r.points_earned ? `<div>${t('Ballar qo‘shildi')}: +${r.points_earned}</div>` : ''}
    ${r.points_redeemed ? `<div>${t('Ballar yechildi')}: −${r.points_redeemed}</div>` : ''}
    ${r.points_left !== undefined && r.customer ? `<div>${t('Qoldiq ball')}: ${r.points_left}</div>` : ''}
    <div class="ctr mt">${POS.esc(st.receipt_footer)}<br>${POS.esc(st.company_tax_id ? 'STIR ' + st.company_tax_id : '')}</div>
  </div>`;
}

function showReceipt(r, autoPrint) {
  const html = receiptHTML(r);
  const m = POS.modal({ title: t('Chek') + ' ' + r.number, body: html });
  m.foot.innerHTML = `<button class="btn" data-close>${t('Yopish')}</button>
    <button class="btn" id="pr">${icon('printer')} ${t('Chop etish')}</button>
    <button class="btn primary" id="again">${t('Keyingi savdo')}</button>`;
  m.foot.querySelector('#pr').onclick = () => POS.printHTML(html, t('Chek') + ' ' + r.number);
  m.foot.querySelector('#again').onclick = () => { m.close(); $('#q').focus(); };
  if (autoPrint && POS.store.get('autoprint', false)) POS.printHTML(html, t('Chek') + ' ' + r.number);
  if (autoPrint) {
    const cb = document.createElement('label');
    cb.className = 'chk';
    cb.innerHTML = `<input type="checkbox" id="ap" ${POS.store.get('autoprint', false) ? 'checked' : ''}> ${t('avtomatik chop etish')}`;
    m.foot.prepend(cb);
    cb.querySelector('#ap').onchange = (e) => POS.store.set('autoprint', e.target.checked);
  }
}

/* ================================ pauza ================================ */
async function holdSale() {
  if (!S.cart.length) return;
  const name = S.customer ? S.customer.name : (t('Savdo #') + (S.cart.length));
  try {
    await POS.api('/api/held', { method: 'POST', body: { name, payload: payload() } });
  } catch (e) { POS.toast(e.message, 'err'); return; }
  POS.toast(t('Savdo pauzaga qo\'yildi'), 'ok');
  clearCart();
  refreshHeld();
}

async function refreshHeld() {
  let list;
  try {
    list = await POS.api('/api/held');
  } catch (e) { return; }   // tarmoq uzilganda panel bo'sh qoladi, xato shovqinsiz
  $('#held-count').textContent = list.length;
  const bar = $('#held-bar');
  if (!list.length) { bar.style.display = 'none'; return; }
  bar.style.display = '';
  bar.innerHTML = list.map((h) => `<div class="held" data-id="${h.id}">${icon('pause')} ${POS.esc(h.name)}
     <b>${h.items_count}</b> · ${POS.dt(h.created_at).slice(11)}</div>`).join('');
  bar.querySelectorAll('.held').forEach((el) => el.onclick = () => resumeHeld(parseInt(el.dataset.id, 10)));
}

async function resumeHeld(id) {
  let h;
  try {
    h = await POS.api('/api/held/' + id);
  } catch (e) { POS.toast(e.message, 'err'); return; }
  const p = h.payload;
  S.cart = (p.items || []).map((l) => ({
    product_id: l.product_id, name: l.name, sku: l.sku, qty: l.qty, price: l.price,
    discount: l.discount || 0, note: l.note || '', track: false, stock: 0, min: 0, custom: !!l.custom,
  }));
  S.discountPercent = p.discount_percent || 0;
  S.heldId = id;
  if (p.customer_id) {
    try { S.customer = await POS.api('/api/customers/' + p.customer_id); } catch (e) { S.customer = null; }
  }
  saveCart(); renderCart(); updatePreview();
  POS.toast(t('Pauza\'dagi savdo tiklandi'), 'ok', 1600);
}

/* ================================ qaytarish ================================ */
async function startReturn() {
  const m = POS.modal({ title: t('Qaytarish / almashirish uchun savdoni toping') });
  m.body.innerHTML = `<div class="toolbar"><input id="sq" class="grow" placeholder="${t('Chek raqami yoki mijoz')}">
      <button class="btn" id="sg">${t('Qidirish')}</button></div><div id="sr"></div>`;
  const run = async () => {
    const qv = $('#sq').value.trim();
    // Qidiruv SERVERDA bajariladi: avval `limit=200` olingan ro'yxat ustida
    // JS'da filtr qilinardi, shuning uchun 200 tadan eski chek (masalan
    // SO-2026-000520) umuman topilmasdi.
    const p = new URLSearchParams({ limit: '200' });
    if (qv) p.set('search', qv);
    let list;
    try {
      list = await POS.api('/api/sales?' + p);
      if (!list.length && !qv) list = await POS.api('/api/sales?limit=60&today=1');
    } catch (e) { POS.toast(e.message, 'err'); return; }
    $('#sr').innerHTML = POS.table([
      { key: 'number', label: t('Chek') }, { key: 'created_at', label: t('Vaqt'), render: (r) => POS.dt(r.created_at) },
      { key: 'user_name', label: t('Kassir') }, { key: 'customer_name', label: t('Mijoz') },
      { key: 'total', label: t('Summa'), align: 'right', render: (r) => money(r.total) },
    ], list);
    $('#sr').querySelectorAll('tbody tr').forEach((tr, i) => {
      // Bo'sh natijada POS.table bitta «Ma'lumot yo'q» satrini chizadi —
      // shunda list[i] undefined bo'lib, list[i].id TypeError berardi.
      if (!list[i]) return;
      tr.classList.add('clickable');
      tr.onclick = async () => {
        let cart;
        try {
          cart = await POS.api('/api/sales/' + list[i].id + '/cart');
        } catch (e) { POS.toast(e.message, 'err'); return; }
        if (!cart.items.filter((x) => x.qty > 0).length) { POS.toast(t('Bu savdo allaqachon qaytarilgan'), 'warn'); return; }
        S.mode = 'return';
        S.returnSrc = { id: cart.id, number: cart.number };
        S.cart = cart.items.filter((x) => x.qty > 0).map((x) => ({
          product_id: x.product_id, name: x.name, sku: x.sku, qty: x.qty, price: x.price,
          discount: 0, note: '', track: false, stock: 0, min: 0,
        }));
        if (cart.customer_id) { try { S.customer = await POS.api('/api/customers/' + cart.customer_id); } catch (e) { } }
        S.returnPayMethod = 'cash';
        saveCart(); renderCart(); updatePreview();
        m.close();
        POS.toast(t('Qaytarish rejimi — keraksiz qatorlarni o\'chiring yoki miqdorni kamaytiring'), 'warn', 5000);
      };
    });
  };
  $('#sg').onclick = run;
  $('#sq').onkeydown = (e) => { if (e.key === 'Enter') run(); };
  run();
}

/* ================================ savdolar ro'yxati ================================ */
async function openSales() {
  let list;
  try {
    list = await POS.api('/api/sales?today=1&limit=100');
  } catch (e) { POS.toast(e.message, 'err'); return; }
  const m = POS.modal({ title: t('Bugungi savdolaringiz'), wide: true });
  m.body.innerHTML = POS.table([
    { key: 'number', label: t('Chek') }, { key: 'kind', label: t('Turi') },
    { key: 'created_at', label: t('Vaqt'), render: (r) => POS.dt(r.created_at) },
    { key: 'customer_name', label: t('Mijoz') },
    { key: 'total', label: t('Summa'), align: 'right', render: (r) => money(r.total) },
    { key: 'id', label: '', raw: true, render: () => `<button class="btn sm">${t('Ko\'rish')}</button>` },
  ], list);
  m.body.querySelectorAll('tbody tr').forEach((tr, i) => {
    if (!list[i]) return;   // bo'sh natijadagi «Ma'lumot yo'q» satri
    tr.classList.add('clickable');
    tr.onclick = async () => {
      try {
        showReceipt(await POS.api('/api/sales/' + list[i].id), false);
      } catch (e) { POS.toast(e.message, 'err'); }
    };
  });
}

/* ================================ smena ================================ */
async function updateShiftButton() {
  let sh;
  try {
    sh = await POS.api('/api/shift/current');
  } catch (e) { return; }   // tarmoq uzilganda tugma oxirgi holatida qoladi
  // Matn butun tugun sifatida emas, qismlardan yig'iladi: shunda "Smena ochiq"
  // lug'atdagi kalitga aniq tushadi (orqasidan summa qo'shilsa kalit topilmaydi).
  $('#shift-state').textContent = sh
    ? `${(window.t || String)('Smena ochiq')} · ${money(sh.revenue)}`
    : (window.t || String)('Kassani ochish');
  $('#btn-shift').className = 'btn sm ' + (sh ? 'ok' : 'warn');
  S.shift = sh;
}

async function shiftDialog() {
  if (S.shift) {
    const rep = S.shift;
    const counts = {};
    const m = POS.modal({
      title: t('Smenani yopish (Z-hisobot)'),
      body: `<div class="panel"><div class="pb">
        <div class="sumrow"><span>${t('Sotuvlar (chek)')}</span><span class="mono">${rep.sales_count}</span></div>
        <div class="sumrow"><span>${t('Qaytarishlar')}</span><span class="mono">${rep.returns_count}</span></div>
        <div class="sumrow"><span>${t('Tushum')}</span><span class="mono">${money(rep.revenue)}</span></div>
        <div class="sumrow"><span>${t('Chegirmalar')}</span><span class="mono">${money(rep.discounts)}</span></div>
        <div class="sumrow"><span>${t('Tannarx')}</span><span class="mono">${money(rep.cost)}</span></div>
        <div class="sumrow"><span>${t('Yalpi foyda')}</span><span class="mono">${money(rep.profit)}</span></div>
        <hr style="border:none;border-top:1px solid var(--line);margin:8px 0">
        ${rep.payments.map((p) => `<div class="sumrow"><span>${methodName(p.method)}</span><span class="mono">${money(p.amount + p.tip)}</span></div>`).join('')}
        <div class="sumrow"><span>${t('Kutilayotgan naqd')}</span><span class="mono"><b>${money(rep.expected_cash)}</b></span></div>
      </div></div>
      <div class="form-grid mt">
        ${rep.payments.map((p) => `<div class="fld"><label>${methodName(p.method)} — ${t('sanoq')}</label>
          <input class="mono" data-cnt="${p.method}" value="${POS.money2(p.method === 'cash' ? rep.expected_cash : (p.amount + p.tip))}"></div>`).join('')}
        <div class="fld full"><label>${t('Izoh')}</label><input id="sh-note"></div>
      </div>`,
    });
    m.foot.innerHTML = `<button class="btn" data-close>${t('Bekor')}</button><button class="btn danger" id="cl">${t('Smenani yopish')}</button>`;
    m.foot.querySelector('#cl').onclick = async () => {
      for (const el of m.body.querySelectorAll('[data-cnt]')) counts[el.dataset.cnt] = POS.parseNum(el.value);
      let z;
      try {
        z = await POS.api('/api/shift/close', { method: 'POST', body: { counts, note: $('#sh-note').value } });
      } catch (e) { POS.toast(e.message, 'err', 5000); return; }
      m.close();
      POS.toast(`${t('Smena yopildi')}: ${money(z.difference)} ${t('so\u02bbm')}`, z.difference === 0 ? 'ok' : 'warn', 6000);
      updateShiftButton();
    };
  } else {
    const v = await POS.formModal({
      title: t('Kassani ochish'),
      fields: [{ name: 'opening_cash', label: t('Boshlang\'ich naqd (so\'m)'), type: 'money', default: 0 }],
      submitText: t('Smenani ochish'),
    });
    if (!v) return;
    try {
      await POS.api('/api/shift/open', { method: 'POST', body: v });
    } catch (e) { POS.toast(e.message, 'err', 5000); return; }
    POS.toast(t('Smena ochildi'), 'ok');
    updateShiftButton();
  }
}

/* ================================ klaviatura ================================ */
function bindKeys() {
  $('#q').oninput = POS.debounce(async () => { S.q = $('#q').value.trim(); await loadProducts(); }, 260);
  $('#q').onkeydown = async (e) => {
    if (e.key !== 'Enter') return;
    const v = $('#q').value.trim();
    if (!v) return;
    // Skaner rejimi yoki uzun/raqamli qator (artikul, shttrix) — tezkor qo'shish.
    // 6 belgidan qisqa qatorlar ataylab avtomatik qo'shilmaydi (tasodifiy
    // moslikning oldini olish) — ular pastdagi scan() ga tushadi.
    if (/^[\dA-Za-z\-]{6,}$/.test(v) || S.boot.settings.scan_mode === 'enter') {
      const exact = S.prods.filter((p) => p.barcode === v || p.sku.toLowerCase() === v.toLowerCase());
      if (exact.length === 1) { addProduct(exact[0].id); $('#q').value = ''; S.q = ''; loadProducts(); return; }
      await scan(v);
      $('#q').value = ''; S.q = ''; await loadProducts();
      return;
    }
    // Oddiy so'z bilan qidiruv: Enter SAVATGA MAHSULOT QO'SHMASIN — avval
    // ro'yxat filtrlangan holda ochiq qoladi (xato: har doim BIRINCHI
    // mahsulot avtomatik qo'shilar, kassir bilmagan holda chekka tushardi).
    if (S.prods.length === 1) { addProduct(S.prods[0].id); $('#q').value = ''; S.q = ''; await loadProducts(); return; }
    S.q = v;                       // filtr saqlanadi
    await loadProducts();
    const first = document.querySelector('#grid .ptile');
    if (first) first.focus ? first.focus() : null;
    POS.toast(t('Ro\'yxatdan mahsulotni tanlang'), 'ok', 2000);
  };
  $('#tender').oninput = (e) => { S.tender = POS.parseNum(e.target.value); updateChange(); };
  $('#btn-custom').onclick = addCustom;
  $('#btn-held').onclick = async () => {
    // Panel avval ochilmagan: `refreshHeld()` ro'yxat bo'sh bo'lsa
    // `display:none` qo'yib qo'yadi, shuning uchun tugma bosilganda hech
    // narsa ochilmasdi. Endi ro'yxat qaytadan olinadi va MAJBURIY ochiladi.
    await refreshHeld();
    const b = $('#held-bar');
    const empty = !b.querySelector('.held');
    b.style.display = '';
    if (empty) b.innerHTML = `<div class="cart-empty">${t('Pauza\'dagi savdolar yo\'q')}</div>`;
  };
  $('#btn-sales').onclick = openSales;
  $('#btn-customer').onclick = pickCustomer;
  $('#btn-discount').onclick = globalDiscount;
  $('#btn-return').onclick = startReturn;
  $('#btn-clear').onclick = async () => {
    if (S.mode !== 'sale') { clearCart(); return; }   // qaytarish rejimi — tasdiq keraksiz
    if (await POS.confirmDlg(t('Savatcha tozalanadi. Rozimisiz?'))) clearCart();
  };
  $('#btn-pay').onclick = openPayment;
  $('#btn-shift').onclick = shiftDialog;
  document.querySelectorAll('.pm').forEach((b) => b.onclick = () => setMethod(b.dataset.m));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'F2') { e.preventDefault(); $('#q').focus(); $('#q').select(); }
    if (e.key === 'F4') { e.preventDefault(); pickCustomer(); }
    if (e.key === 'F6') { e.preventDefault(); globalDiscount(); }
    if (e.key === 'F8') { e.preventDefault(); holdSale(); }
    if (e.key === 'F9') { e.preventDefault(); openPayment(); }
    if (e.key === 'F7') { e.preventDefault(); startReturn(); }
    if (e.key === 'Escape' && !document.querySelector('.modal-wrap.show')) {
      clearCart();
    }
  });
}

boot().then(bindKeys).catch((e) => POS.toast(POS.esc(e.message), 'err', 6000));
