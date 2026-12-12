/* Tillar (uz/en/ru) + yorug'/qorong'u mavza.
   Lug'at /locale.js orqali keladi (window.I18N). Kalit — o'zbekcha original,
   shuning uchun tarjima bo'lmasa matn o'zbekcha qoladi (hech narsa buzilmaydi). */
(function () {
  'use strict';

  const D = (window.I18N && window.I18N.dict) || {};
  const LANG = (window.I18N && window.I18N.lang) || 'uz';
  const MONEY = (window.BOOT && window.BOOT.money) || "so'm";
  const APOS = '\u02bb\u02bc\u02be\u2018\u2019\u00b4`\u2032';

  function key(s) {
    let t = String(s).replace(/\s+/g, ' ').trim();
    for (const ch of APOS) t = t.split(ch).join("'");
    return t.toLowerCase();
  }

  // Tarjima qiymatlarini ham kalit qilib qo'shamiz: qayta-tarjima idempotent bo'lsin
  const MAP = Object.create(null);
  // Faqat kalitlar (qiymatlar emas) — andoza guruhlarini tarjima qilishda
  // ishlatiladi. Mahsulot/mijoz nomi tasodifan biror tarjimaga to'g'ri
  // kelmasligi uchun aynan LUG'AT KALITI bo'lgan qismlar o'zgaradi.
  const KEYS = Object.create(null);
  for (const k in D) {
    const v = D[k];
    if (v && typeof v === 'object') { MAP[k] = v; continue; }  // @plural|... formalar
    if (typeof v !== 'string' || !v.trim()) continue;
    MAP[k] = v;
    MAP[key(v)] = v;
    KEYS[k] = v;
  }

  /* JS tomonidan yig'iladigan dinamik xabarlar uchun andozalar (`${...}`
     aralash matnlar) — serverdagi `server_patterns` bilan BIR XIL, lug'at
     faylidan keladi (`/locale/xx.js` ichida). Shunda bir andozani ikki
     marta yozish talab qilinmaydi. */
  const PATTERNS = LANG === 'uz' ? [] : ((window.I18N && window.I18N.patterns) || [])
    .map((p) => {
      try { return [new RegExp(p.re), p.tpl]; } catch (e) { return null; }
    })
    .filter(Boolean);

  // Andoza shabloni %s yoki {0} ko'rinishida bo'lishi mumkin (server bilan bir xil).
  // Guruh qiymatlari ham tarjima qilinadi: "💵 Naqd — sanoq" kabi iboralarda
  // to'lov turi o'zbekcha qolmasligi uchun. XAVFSIZLIK: faqat lug'atda ANIQ
  // kalit bo'lgan qismlar o'zgaradi — mahsulot/mijoz nomlari buzilmaydi.
  function gtr(v) {
    const s = String(v ?? '');
    if (!s.trim()) return s;
    return KEYS[key(s)] || s;
  }

  function fill(tpl, groups) {
    const gs = groups.map(gtr);
    if (tpl.indexOf('%s') >= 0) {
      let i = 0;
      return tpl.replace(/%s/g, () => String(gs[i++] ?? ''));
    }
    return tpl.replace(/\{(\d+)\}/g, (m, n) => String(gs[Number(n)] ?? ''));
  }

  function t(text) {
    if (text === null || text === undefined) return text;
    const s = String(text);
    if (!s.trim() || LANG === 'uz') return s;
    // Server yuboradigan kodli belgilar: "@discount_pct|5%" → "Discount 5%"
    const dm = s.match(/^@([a-z_]+)\|(.*)$/);
    if (dm) {
      const tpl = MAP[key('@' + dm[1])];
      if (tpl) return tpl.replace('{0}', dm[2]);
    }
    const hit = MAP[key(s)];
    if (hit) return hit;
    const core = s.trim();
    for (const [rx, tpl] of PATTERNS) {
      const m = core.match(rx);
      if (m && m[0] === core) return fill(tpl, m.slice(1));
    }
    return s;
  }

  /* --- so'm -> UZS/сум: raqam qatnashgan, lug'atda topilmagan tugunlarda --- */
  function moneyFix(s) {
    if (LANG === 'uz' || !/\d/.test(s) || !/so['\u02bb\u2019]m/.test(s)) return s;
    return s.replace(/so['\u02bb\u2019]m/g, MONEY);
  }

  /* Butun matn lug'atda topilmasa, ichidagi ALOHIDA so'zlarni sinab ko'ramiz.
     Bu dinamik/ma'lumot satrlari uchun kerak: "📍 Markaziy do'kon",
     "0,46 dona", "12-09 10:06 · 3 dona". Faqat lug'atda ANIQ bo'lgan qismlar
     almashtiriladi, qolgani (mahsulot nomi, raqam) o'zgarishsiz qoladi. */
  /* Faqat lug'atda ANIQ mavjud bo'lgan qisqa so'zlar (o'lchov birliklari) va
     uzunroq frazalar almashtiriladi. Ko'p ma'noli qisqa so'zlar (savdo, ombor,
     karta) mahsulot va mijoz NOMLARIDA uchraydi — ular ro'yxatga kiritilmagan,
     shuning uchun nomlar buzilmaydi. */
  // Bo'sh: «dona», «smena» kabi qisqa so'zlar mahsulot nomlarida ham bor
  // («Salfetka (100 dona)»), shuning uchun ular shu yerda emas, aniq
  // render'lar ichida t() bilan tarjima qilinadi.
  const SAFE_WORDS = new Set([]);

  const escRx = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  // Bitta birlashtirilgan regex: har bir tugun uchun yuzlab alohida regex
  // ishga tushirmaslik uchun (katta jadvallar sekinlashmasin).
  const PHRASE_RX = (() => {
    const keys = Object.keys(MAP).filter((k) => k.includes(' ') && k.length >= 10)
      .sort((a, b) => b.length - a.length).slice(0, 250);
    if (!keys.length) return null;
    const byKey = new Map(keys.map((k) => [k, MAP[k]]));
    return {
      rx: new RegExp('(?<![\\w\u0400-\u04FF])(' + keys.map(escRx).join('|') + ')(?![\\w\u0400-\u04FF])', 'gi'),
      map: byKey,
    };
  })();

  const WORD_CACHE = new Map();
  function wordFallback(s) {
    if (WORD_CACHE.has(s)) return WORD_CACHE.get(s);
    let out = s;
    if (PHRASE_RX) {
      out = out.replace(PHRASE_RX.rx, (m) => PHRASE_RX.map.get(key(m)) || m);
    }
    out = out.replace(/[A-Za-z\u0400-\u04FF][A-Za-z\u0400-\u04FF'’\u02bb-]{1,40}/g, (w) => {
      const k = key(w);
      return SAFE_WORDS.has(k) && MAP[k] ? MAP[k] : w;
    });
    WORD_CACHE.set(s, out);
    return out;
  }

  /* Boshidagi piktogramma (emoji) ajratiladi: "💾 Saqlash" DOM'da BITTA matn
     tuguni — lug'atda "Saqlash" bor, lekin butun satr topilmaydi va tugma
     o'zbekcha qolardi. Shu sababli avval belgi, so'ng qolgan matn qilinadi. */
  const ICON_RX = /^[\u2190-\u2BFF\uFE0F\u200D\u{1F000}-\u{1FAFF}\u{1F1E6}-\u{1F1FF}\u00A0]+/u;

  function stripIcon(core) {
    const m = core.match(ICON_RX);
    if (!m) return null;
    const rest = core.slice(m[0].length).trim();
    return rest.length >= 2 ? { icon: m[0], rest: rest } : null;
  }

  // Tarjimada matn boshi/oxiridagi bo'sh joy va satr uzishlar SAQLANADI,
  // aks holda "Smena <b>SM-…</b>" "ShiftSM-…" bo'lib yopishib qoladi.
  function tr(textContent) {
    const core = textContent.trim();
    let hit = t(core);
    if (hit === core) {
      const sp = stripIcon(core);
      if (sp) {
        const h2 = t(sp.rest);
        if (h2 !== sp.rest) hit = sp.icon + ' ' + h2;
      }
    }
    let out;
    if (hit !== core) {
      const lead = textContent.match(/^\s*/)[0];
      const trail = textContent.match(/\s*$/)[0];
      out = lead + hit + trail;
    } else {
      const wf = wordFallback(core);
      if (wf !== core) {
        const lead = textContent.match(/^\s*/)[0];
        const trail = textContent.match(/\s*$/)[0];
        out = lead + wf + trail;
      } else {
        out = moneyFix(textContent);
      }
    }
    return out;
  }

  const SKIP = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TEXTAREA: 1, CODE: 1, PRE: 1, CANVAS: 1 };
  const ATTRS = ['placeholder', 'title', 'alt', 'aria-label'];

  function walk(node) {
    if (!node || SKIP[node.nodeName]) return;
    if (node.nodeType === 3) {                       // matn tuguni
      const src = node.nodeValue;
      if (!src || !src.trim()) return;
      const out = tr(src);
      if (out !== src) node.nodeValue = out;
      return;
    }
    if (node.nodeType !== 1) return;
    if (node.id === 'receipt' || node.classList?.contains('receipt')) return;  // chek — original
    for (const a of ATTRS) {
      const v = node.getAttribute && node.getAttribute(a);
      if (v && v.trim()) {
        const out = tr(v);
        if (out !== v) node.setAttribute(a, out);
      }
    }
    let child = node.firstChild;
    while (child) { walk(child); child = child.nextSibling; }
  }

  function translateAll(root) { if (LANG !== 'uz') walk(root || document.body); }

  /* --- mavzu (yorug'/qorong'u) --- */
  function setTheme(name, persist) {
    const v = name === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', v);
    if (window.BOOT) window.BOOT.theme = v;
    if (persist !== false) {
      document.cookie = 'pos_theme=' + v + ';path=/;max-age=' + 365 * 24 * 3600 + ';samesite=Lax';
    }
    document.querySelectorAll('#btn-theme .ico').forEach((el) => {
      // Ikonka endi SVG (emoji emas): ikki variant JSON blokda saqlanadi.
      const svg = el.querySelector('svg');
      if (!svg || !el.dataset.themeIcons) return;
      const set = JSON.parse(el.dataset.themeIcons);
      svg.outerHTML = v === 'dark' ? set.moon : set.sun;
    });
    try { localStorage.setItem('pos_theme', v); } catch (e) { /* kesh yo'q bo'lsa */ }
    document.dispatchEvent(new CustomEvent('pos:theme', { detail: v }));
  }

  /* Native dialoglar DOM orqali tarjima qilinmaydi — shuning uchun
     alert/confirm markazda tarjima qilinadi (matn topilmasa o'zgarishsiz). */
  if (LANG !== 'uz') {
    const _alert = window.alert.bind(window);
    const _confirm = window.confirm.bind(window);
    window.alert = (m) => _alert(t(m));
    window.confirm = (m) => _confirm(t(m));
  }

  /* Ko'plik formasi: rus tilida "1 чеков" emas, "1 чек" / "2 чека" / "5 чеков"
     bo'lishi kerak. Kalitlar lug'atda "@plural|<birlik>" ko'rinishida saqlanadi:
       "@plural|chek": { "one": "чек", "few": "чека", "many": "чеков" }
     boshqa tillarda oddiy t() kaliti ishlatiladi ("@plural|chek" -> "receipts"). */
  function ruPluralForm(n, forms) {
    const m10 = Math.abs(n) % 10, m100 = Math.abs(n) % 100;
    if (m10 === 1 && m100 !== 11) return forms.one;
    if (m10 >= 2 && m10 <= 4 && !(m100 >= 12 && m100 <= 14)) return forms.few;
    return forms.many;
  }

  function tp(text, n) {
    // Tilni DOM'dan olamiz: sahifa rus tilida, lekin brauzerda eski `lang`
    // cookie tufayli /locale/ru.js yuklanmagan bo'lishi mumkin — shunda
    // LANG='uz' va MAP bo'sh. Bunday holda @plural formalarini o'zimiz
    // yuklab, ru plural qoidasini qo'llaymiz.
    const pageLang = (document.documentElement.getAttribute('lang') || LANG).toLowerCase();
    if (pageLang === 'uz') return t(text);
    const k = key('@plural|' + text);
    const v = MAP[k];
    if (v && typeof v === 'object') return ruPluralForm(Number(n) || 0, v);
    if (v) return v;
    if (pageLang !== LANG) {
      // Lug'at yuklanmagan: /locale/<pageLang>.js ni bir marta yuklab olamiz.
      loadMissingLocale(pageLang);
    }
    return t(text);
  }

  // /locale/xx.js yuklanmagan bo'lsa — bir marta dinamik yuklab, @plural
  // formalarini MAPga qo'shamiz (keyingi chaqiruvlar birinchi urinishda
  // to'g'ri bo'ladi; ayni paytdagisi oddiy t() bilan tarjima qilinadi).
  let missingLocaleReq = false;
  function loadMissingLocale(lang) {
    if (missingLocaleReq || !/^(en|ru)$/.test(lang)) return;
    missingLocaleReq = true;
    const s = document.createElement('script');
    s.src = '/locale/' + lang + '.js';
    s.onload = () => {
      const D2 = (window.I18N && window.I18N.dict) || {};
      for (const k in D2) {
        const v = D2[k];
        if (v && typeof v === 'object') MAP[k] = v;
      }
      document.dispatchEvent(new CustomEvent('pos:locale-ready', { detail: lang }));
    };
    document.head.appendChild(s);
  }

  window.t = t;
  window.tp = tp;
  window.POS_I18N = { t, tp, translateAll, setTheme, lang: LANG, money: MONEY };

  /* Dinamik kontent (savatcha, jadvallar, modallar) tarjimasi.
     DIQQAT: bu kuzatuvchi DOMContentLoaded KUTMAY, fayl yuklanishi bilanoq
     ulanadi. Sabab: pos.js kabi sahifa skriptlari `block scripts` ichida
     shu fayldan keyin keladi va DOM'ni DOMContentLoaded'gacha bo'lgan
     oraliqda chizadi. Kuzatuvchi kech ulansa, o'sha birinchi render
     tarjimasiz qolardi (sahifadan-sahifaga o'zgarib turadigan "ba'zan
     tarjima bo'lmaydi" holati shu edi). */
  function startObserver() {
    if (LANG === 'uz' || !window.MutationObserver || window.__POS_I18N_MO) return;
    window.__POS_I18N_MO = true;
    let queued = false;
    const queue = new Set();
    const flush = () => {
      queued = false;
      for (const n of queue) if (n.isConnected) walk(n);
      queue.clear();
    };
    const mo = new MutationObserver((muts) => {
      for (const m of muts) {
        if (m.type === 'attributes') { walk(m.target); continue; }
        if (m.type === 'childList') m.addedNodes.forEach((n) => queue.add(n));
        else if (m.type === 'characterData' && m.target) queue.add(m.target);
      }
      if (!queued) { queued = true; requestAnimationFrame(flush); }
    });
    mo.observe(document.body, {
      childList: true, subtree: true, characterData: true,
      attributes: true, attributeFilter: ATTRS,
    });
  }

  /* Sahifa skriptlari (pos.js, panels.js) o'z kontentini chizib bo'lgach
     qayta tarjima qilish uchun ochiq tugma. */
  window.POS_I18N.refresh = () => { translateAll(document.body); };

  if (document.body) {
    translateAll(document.body);
    startObserver();
  }

  document.addEventListener('DOMContentLoaded', () => {
    const saved = (() => {
      try { return localStorage.getItem('pos_theme'); } catch (e) { return null; }
    })();
    const boot = (window.BOOT && window.BOOT.theme) || 'light';
    setTheme(saved && saved !== boot ? saved : boot, false);

    const btn = document.getElementById('btn-theme');
    if (btn) btn.addEventListener('click', (e) => {
      e.preventDefault();
      setTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
    });

    translateAll(document.body);
    startObserver();
  });
})();
