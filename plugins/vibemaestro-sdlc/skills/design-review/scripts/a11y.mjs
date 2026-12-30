// The accessibility measures of a design review. Each takes a Playwright page that already shows the screen, and a root selector
// (the dialog or panel when one is open, else 'body'); a selector that matches nothing throws. Levels: WCAG 2.1 and 2.2.
//   contrast(page, root)   1.4.3 AA   texts under their ratio; `unknown` = no single colour behind the text, look at the picture
//   unnamed(page, root)    4.1.2 A    controls the browser's accessibility tree gives no name
//   zoom200(page, root)    1.4.4 AA   the screen at half a desktop viewport, which is what 200 % zoom gives: what is lost there
//   reflow320(page, root)  1.4.10 AA  the same at 320 px: what is lost, and what scrolls sideways
//   targets(page, root)    2.5.8 AA   controls under 24 x 24 px with another one too near; `exempt` = in a sentence, or as the browser draws it
//   focusWalk(page, steps) 2.4.11 AA  where the focus is after each key or press, and whether it can be seen there
// What a measure left out it prints on stderr, one line a kind, and returns: `disabled`, `hidden`, `covered`, `unknown`, `iframes`.
// Open web components are read; a page inside an iframe is not: `iframes` counts them, so measure that page on its own.
// The functions without `page` are the arithmetic, kept apart so that they are tested without a browser.
import { atWidth, tell } from './browser.mjs';
import { inPage } from './in-page.mjs';

// The page is put back as it was found, scroll positions too, so the order of the measures does not matter.
const iframes = async (page, root, measure) => {
  const found = await page.locator(root).first().locator('iframe').evaluateAll((all) => all.map((e) => [e, e.getBoundingClientRect()]).map(([e, b]) => ({ text: (e.title || e.src).slice(0, 40), box: [b.left, b.top, b.width, b.height].map(Math.round) })));
  tell(measure, { iframes: found });
  return found.length;
};
// A phone context lays a page that is too wide out wider than its picture: every box would be read at the wrong place.
const flat = async (page) => {
  await atWidth(page);
  const [size, wide] = [page.viewportSize(), await page.evaluate(() => innerWidth)];
  if (size && size.width !== wide)
    throw new Error(`design-review: the page is ${wide} px wide on a phone of ${size.width} px (that is a finding of its own); measure in a context with hasTouch and without isMobile`);
};

// ── contrast ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
const over = (top, under) => top.slice(0, 3).map((c, i) => c * top[3] + under[i] * (1 - top[3]));
const mix = (o, x, under) => x.map((c, i) => c * o + under[i] * (1 - o));
const paint = (layers, i, under, ink) => {
  const own = over(layers[i].bg, under);
  const inside = i + 1 < layers.length ? paint(layers, i + 1, own, ink) : ink ? over(ink, own) : own;
  return mix(layers[i].opacity, inside, under);
};
const lum = (rgb) => {
  const [r, g, b] = rgb.map((c) => (c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};
/** 3 for large text (18 pt, or 14 pt bold: 24 px and 18.66 px), else 4.5. */
export const needed = (px, weight) => (px >= 24 || (px >= 18.66 && weight >= 700) ? 3 : 4.5);
/**
 * One text → its ratio, or null when it cannot be told. `ink`: the text's colour [r, g, b, alpha 0..1]; `behind`: the one colour
 * seen behind it on a picture without the text, null for none; `layers`: the grounds and opacities of its ancestors, from the page in.
 */
export const textRatio = ({ ink, layers, behind }) => {
  if (!behind || ink[3] === 0) return null;
  if (layers.every((l) => l.opacity === 1)) return ratio(over(ink, behind), behind);
  // a faded group: the ink is mixed with grounds the picture does not show apart, so the computed ground must agree with it
  const ground = paint(layers, 0, [255, 255, 255], null);
  if (ground.some((c, i) => Math.abs(c - behind[i]) > 6)) return null;
  return ratio(paint(layers, 0, [255, 255, 255], ink), ground);
};

const contrastIn = {
  start: (lib, rootSelector, noText) => {
    const { css, up, closest, rootOf, elements, texts, shown, lines, visiblePart, free, boxOf, bring, keep, dress } = lib;
    const root = rootOf(rootSelector);
    const g = new OffscreenCanvas(1, 1).getContext('2d', { willReadFrequently: true });
    const rgba = (colour) => {
      g.clearRect(0, 0, 1, 1);
      g.fillStyle = 'transparent';
      g.fillStyle = colour; // any CSS colour space: the browser turns it into sRGB
      g.fillRect(0, 0, 1, 1);
      const d = g.getImageData(0, 0, 1, 1).data;
      return [d[0], d[1], d[2], d[3] / 255];
    };
    const list = [];
    const skipped = { disabled: [], hidden: [] };
    const add = (el, text, boxes, s, field, faded = 1) => {
      const leave = (kind) => void skipped[kind].push({ text: text.trim().slice(0, 40), box: boxOf(el.getBoundingClientRect()) });
      if (!shown(el)) return leave('hidden');
      // text of an inactive control has no contrast requirement
      if (closest(el, ':disabled,[aria-disabled="true"],[inert]') || closest(el, 'label')?.control?.disabled) return leave('disabled');
      const layers = [{ bg: [0, 0, 0, 0], opacity: faded }];
      let odd = false;
      for (let e = el; e; e = up(e)) {
        const c = css(e);
        if (c.filter !== 'none' || c.mixBlendMode !== 'normal') odd = true;
        layers.unshift({ bg: rgba(c.backgroundColor), opacity: Number(c.opacity) });
      }
      const svg = el instanceof SVGElement;
      const ink = rgba(svg ? s.fill : s.webkitTextFillColor || s.color);
      if (svg) ink[3] *= Number(s.fillOpacity);
      list.push({ el, boxes, field, odd, ink, layers, text: text.trim().slice(0, 40), px: parseFloat(s.fontSize), weight: Number(s.fontWeight), state: '' });
    };
    for (const n of texts(root)) add(n.parentElement, n.textContent, () => lines(n), css(n.parentElement), false);
    // what a field shows is no text node
    const FIELD = 'textarea,select,input:not([type=checkbox],[type=radio],[type=range],[type=color],[type=file],[type=image],[type=hidden])';
    for (const el of elements(root, FIELD)) {
      const text = el.tagName === 'SELECT' ? (el.selectedOptions[0]?.text ?? '') : el.type === 'password' && el.value ? '(a password)' : el.value || el.placeholder;
      const hint = el.tagName !== 'SELECT' && !el.value;
      const s = css(el, hint ? '::placeholder' : null);
      if (text) add(el, text, () => [el.getBoundingClientRect()], s, true, hint ? Number(s.opacity) : 1);
    }
    // the words a style sheet writes have no box to read: named, so that someone looks
    const written = [];
    for (const el of elements(root, '*'))
      for (const at of ['::before', '::after']) {
        const said = css(el, at).content.match(/^"(.*[\p{L}\p{N}].*)"$/u);
        if (said && shown(el)) written.push({ text: said[1].slice(0, 40), box: boxOf(el.getBoundingClientRect()), why: `written by ${at}` });
      }
    // the parts of a text's lines that are on screen now and that nothing painted lies over; else why there are none
    const onScreen = (t) => {
      const seen = [];
      let why = 'hidden';
      for (const box of t.boxes()) {
        const b = visiblePart(t.el, box, !t.field);
        if (!b) continue;
        const a = { left: Math.max(b.left, 0), top: Math.max(b.top, 0), right: Math.min(b.right, innerWidth), bottom: Math.min(b.bottom, innerHeight) };
        if (a.right - a.left < 1 || a.bottom - a.top < 1) continue;
        if (free(t.el, (a.left + a.right) / 2, (a.top + a.bottom) / 2)) seen.push(a);
        else why = 'covered';
      }
      return seen.length ? seen : why;
    };
    // for the time of the measure no text is drawn, and nothing lets the pointer through, as a label over its field often does
    const undress = dress(`*{pointer-events:auto!important} ${noText}`);
    const scrolled = keep();
    const back = () => {
      undress();
      scrolled();
    };
    return { list, skipped, written, onScreen, boxOf, bring, back, batch: [], next: 0 };
  },
  // brings the next text into view and takes with it every other one that is there too; false when none is left
  next: (w) => {
    for (; w.next < w.list.length; w.next++) {
      const first = w.list[w.next];
      if (first.state) continue;
      let at = w.onScreen(first);
      if (typeof at === 'string') {
        w.bring(first.el);
        at = w.onScreen(first);
      }
      if (typeof at === 'string') {
        first.state = at;
        continue;
      }
      w.batch = w.list.slice(w.next).filter((t) => !t.state).map((t) => ({ t, at: w.onScreen(t) })).filter((x) => typeof x.at !== 'string');
      return true;
    }
    return false;
  },
  // the colour behind each text of the batch, off a picture of the screen without its texts
  read: async (w, base64) => {
    const picture = await createImageBitmap(new Blob([Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))]));
    const g = new OffscreenCanvas(picture.width, picture.height).getContext('2d', { willReadFrequently: true });
    g.drawImage(picture, 0, 0);
    for (const { t, at } of w.batch) {
      const count = new Map();
      let all = 0;
      for (const b of at) {
        const inset = t.field && b.bottom - b.top > 16 ? 4 : 0; // a field's box has its border in it
        const [x, y] = [Math.floor(b.left + inset), Math.floor(b.top + inset)];
        const d = g.getImageData(x, y, Math.max(1, Math.floor(b.right - inset) - x), Math.max(1, Math.floor(b.bottom - inset) - y)).data;
        for (let k = 0; k < d.length; k += 4, all++) {
          const key = (d[k] << 16) | (d[k + 1] << 8) | d[k + 2];
          count.set(key, (count.get(key) ?? 0) + 1);
        }
      }
      const rgb = (key) => [key >> 16, (key >> 8) & 255, key & 255];
      const most = rgb([...count].sort((a, b) => b[1] - a[1])[0][0]);
      let near = 0;
      for (const [key, n] of count) if (rgb(key).every((c, i) => Math.abs(c - most[i]) <= 8)) near += n;
      t.behind = !t.odd && near / all >= 0.8 ? most : null; // an image or a gradient has no one colour
      t.state = 'read';
    }
  },
  result: (w) => ({ ...w.skipped, written: w.written, list: w.list.map(({ el, boxes, text, ink, layers, behind, px, weight, state }) => ({ text, ink, layers, behind, px, weight, state, box: w.boxOf(boxes()[0] ?? el.getBoundingClientRect()) })) }),
};
const NO_TEXT = `*,*::before,*::after,*::placeholder{color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important;transition:none!important}
  text,tspan,textPath{fill:transparent!important;stroke:transparent!important}`;
export async function contrast(page, root = 'body') {
  await flat(page);
  const w = await page.evaluateHandle(inPage(contrastIn.start, root, NO_TEXT));
  try {
    while (await w.evaluate(contrastIn.next)) {
      const png = await page.screenshot({ animations: 'disabled', scale: 'css' });
      await w.evaluate(contrastIn.read, png.toString('base64'));
    }
  } finally {
    await w.evaluate((x) => x.back());
  }
  const { list, written, disabled, hidden } = await w.evaluate(contrastIn.result);
  await w.dispose();
  const left = (state) => list.filter((t) => t.state === state).map(({ text, box }) => ({ text, box }));
  const out = { measured: 0, fails: [], unknown: written, disabled, hidden: [...hidden, ...left('hidden')], covered: left('covered'), iframes: await iframes(page, root, 'contrast') };
  for (const t of list.filter((x) => x.state === 'read')) {
    const r = textRatio(t);
    if (r === null) out.unknown.push({ text: t.text, box: t.box, why: 'no single colour behind it' });
    else {
      out.measured++;
      const need = needed(t.px, t.weight);
      // rounded down: 4.499 is a failure and must not print as 4.5
      if (r < need) out.fails.push({ text: t.text, ratio: Math.floor(r * 100) / 100, need, px: t.px, weight: t.weight, box: t.box });
    }
  }
  tell('contrast', { disabled: out.disabled, hidden: out.hidden, covered: out.covered, unknown: out.unknown });
  return out;
}

// ── names ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
const ROLES = 'button|link|textbox|searchbox|combobox|checkbox|radio|switch|slider|spinbutton|menuitem|menuitemcheckbox|menuitemradio|tab|treeitem';
/** The controls of an ariaSnapshot text: role, its number among that role, and its name ('' for none). */
export function controls(snapshot) {
  const seen = {};
  const out = [];
  for (const line of snapshot.split('\n')) {
    const m = line.match(new RegExp(`^\\s*- '?(${ROLES})(?: "((?:[^"\\\\]|\\\\.)*)"| (/.+?/))?(?=[ :']|$)`));
    if (!m) continue;
    seen[m[1]] = (seen[m[1]] ?? -1) + 1;
    out.push({ role: m[1], nth: seen[m[1]], name: (m[2] ?? m[3] ?? '').trim() });
  }
  return out;
}
/** The controls of `before` that `after` has fewer of, as "role name", one entry for each that is missing. */
export function missing(before, after) {
  const left = after.map((c) => `${c.role} ${c.name}`);
  return before.map((c) => `${c.role} ${c.name}`).filter((c) => {
    const i = left.indexOf(c);
    if (i >= 0) left.splice(i, 1);
    return i < 0;
  });
}
const snapshotOf = async (page, root) => {
  const at = page.locator(root).first();
  if ((await at.count()) === 0) throw new Error(`design-review: no element matches ${root}`);
  if (typeof at.ariaSnapshot !== 'function') throw new Error('design-review: this Playwright has no ariaSnapshot (1.49 or newer has it)');
  return at.ariaSnapshot();
};
export async function unnamed(page, root = 'body') {
  const all = controls(await snapshotOf(page, root));
  const bare = [];
  for (const { role, nth, name } of all)
    if (!name) bare.push({ role, nth, box: await page.locator(root).first().getByRole(role).nth(nth).boundingBox().catch(() => null) });
  return { controls: all.length, unnamed: bare, iframes: await iframes(page, root, 'unnamed') };
}

// ── zoom ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
const zoomIn = {
  start: (lib, rootSelector) => {
    const { css, rootOf, elements, texts, shown, scrolls, hides, locked, keep, holders, elided, rangeOf, says, boxOf } = lib;
    const doc = document.scrollingElement;
    const LINE = 16; // a box that scrolls but shows less than a line of its content shows nothing
    // px of the box that no scrolling brings back: clipped by an ancestor that does not scroll, or off a page that does not
    const lost = (el, b, own) => {
      const { list, fixed } = holders(el, own);
      const rtl = css(document.documentElement).direction === 'rtl';
      const along = (overflow, start, end, size, scrolledBy, reversed) => {
        // `port`: once an ancestor scrolls the text into its own box, that box is what must be in sight
        let [by, port] = [0, null];
        const narrow = (from, to) => {
          port = [Math.max(port[0], from), Math.min(port[1], to)];
          if (port[1] - port[0] < LINE) by = Math.max(by, b[end] - b[start]);
        };
        for (const [e, s] of list) {
          const c = e.getBoundingClientRect();
          if (scrolls(s[overflow])) {
            port = [c[start], c[end]];
            narrow(...port);
          } else if (hides(s[overflow])) {
            if (port) narrow(c[start], c[end]);
            else by = Math.max(by, b[end] - c[end], c[start] - b[start]);
          }
        }
        const holds = fixed || locked(overflow);
        const [from, to] = [holds || reversed ? size : Infinity, holds || !reversed ? 0 : -Infinity]; // where the page ends for good
        const shift = holds ? 0 : scrolledBy;
        if (port) narrow(to - shift, from - shift);
        else by = Math.max(by, b[end] + shift - from, to - (b[start] + shift));
        return by;
      };
      return Math.round(Math.max(along('overflowX', 'left', 'right', innerWidth, doc.scrollLeft, rtl), along('overflowY', 'top', 'bottom', innerHeight, doc.scrollTop, false)));
    };
    const read = (skipped = []) => {
      const root = rootOf(rootSelector);
      const at = new Map();
      const add = (key, el, what, b, own) => {
        if (b.width <= 1 || b.height <= 1 || !shown(el)) return void skipped.push({ text: what.trim().slice(0, 40), box: boxOf(b) });
        at.set(key, { words: what.trim().replace(/\s+/g, ' '), text: key !== el, what: what.trim().slice(0, 40), by: lost(el, b, own), box: boxOf(b) });
      };
      for (const e of elements(root, 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button]')) add(e, e, says(e), e.getBoundingClientRect(), false);
      for (const n of texts(root)) {
        const dots = elided(n.parentElement); // the box that ends in "…" is what counts, not the letters behind it
        add(n, n.parentElement, n.textContent, (dots ?? rangeOf(n)).getBoundingClientRect(), !dots);
        if (dots && at.has(n)) at.get(n).dots = true;
      }
      return at;
    };
    const hidden = [];
    const full = read(hidden);
    // what is not whole now is not looked for later either
    for (const x of full.values()) if (x.by > 4) hidden.push({ text: x.what, box: x.box });
    const sideways = () => {
      const [html, body] = [document.documentElement, document.body];
      const inBody = css(html).overflowX !== 'visible' && scrolls(css(body).overflowX) ? body.scrollWidth - body.clientWidth : 0; // the body may be the box that scrolls
      return Math.max(inBody, locked('overflowX') ? 0 : doc.scrollWidth - doc.clientWidth);
    };
    // the root too: an open dialog is the root, and may be what scrolls
    const scrollers = () => [rootOf(rootSelector), ...elements(rootOf(rootSelector), '*')].filter((e) => e !== document.body && scrolls(css(e).overflowX) && e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1 && shown(e)).map((e) => ({ what: says(e), by: e.scrollWidth - e.clientWidth, box: boxOf(e.getBoundingClientRect()) }));
    return { read, full, hidden, back: keep(), sideways, scrollers };
  },
  compare: (w) => {
    const out = { cutOff: [], ellipsed: [], newAndCut: [], goneTexts: [], sideways: w.sideways(), scrollers: w.scrollers(), hidden: w.hidden };
    const after = w.read();
    for (const [key, now] of after) {
      const was = w.full.get(key);
      const item = { what: now.what, by: now.by, box: now.box };
      if (!was) now.by > 2 && out.newAndCut.push(item);
      else if (was.by <= 4 && now.by > was.by + 2) out.cutOff.push(item);
      else if (now.dots && !was.dots && was.by <= 4) out.ellipsed.push(item);
    }
    // by its words, for a page that draws itself again at another width
    const left = ` ${[...after.values()].map((x) => x.words).join(' ')} `;
    for (const [key, was] of w.full) if (was.text && was.by <= 4 && !after.has(key) && !left.includes(` ${was.words} `)) out.goneTexts.push({ what: was.what, box: was.box });
    return out;
  },
};
/**
 * Only what 100 % shows whole and 200 % does not, so a closed drawer or a skip link is no fault:
 * `cutOff` lost for good; `ellipsed` ends in "…" only at 200 %: can the whole be read elsewhere? `newAndCut` drawn only at 200 % and
 * not whole: a closed menu, or a fault; `gone` controls and `goneTexts` texts that are no longer there: fine when a menu or another
 * place gives them; `sideways` page scroll; `scrollers` boxes that scroll sideways: fine for a table, a map or a strip of tabs, not for text.
 */
export async function zoom200(page, root = 'body') {
  const size = page.viewportSize();
  if (!size || size.width < 960) throw new Error('design-review: zoom200 halves a desktop viewport: start from a width of 960 or more');
  return narrowed(page, root, 'zoom200', { width: Math.round(size.width / 2), height: Math.round(size.height / 2) });
}
/** The same lists at 320 px, against the screen as it is now. */
export async function reflow320(page, root = 'body') {
  const size = page.viewportSize();
  if (!size || size.width <= 320) throw new Error('design-review: reflow320 compares with a wider screen: start from more than 320 px');
  return narrowed(page, root, 'reflow320', { width: 320, height: size.height });
}
async function narrowed(page, root, measure, to) {
  await flat(page);
  const size = page.viewportSize();
  const settle = () => page.evaluate(() => new Promise((ok) => setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(ok)), 300)));
  const names = async () => controls(await snapshotOf(page, root));
  const before = await names();
  const w = await page.evaluateHandle(inPage(zoomIn.start, root));
  await page.setViewportSize(to);
  try {
    await settle();
    await atWidth(page); // a lower window may have grown a scroll bar
    const out = { ...(await w.evaluate(zoomIn.compare)), gone: missing(before, await names()), iframes: await iframes(page, root, measure) };
    tell(measure, { hidden: out.hidden });
    return out;
  } finally {
    await page.setViewportSize(size);
    await settle();
    await w.evaluate((x) => x.back());
    await w.dispose();
  }
}

// ── the size of what is pressed ── asked of the page point by point: a label, a picture in a link or a wider ::after take the press too
const targetsIn = (lib, rootSelector) => {
  const { css, up, closest, rootOf, elements, shown, bring, keep, locked, opaque, largest, calls, boxOf, wear } = lib;
  const PRESS = 'a[href],button,input:not([type=hidden]),select,textarea,summary,' + 'button,link,checkbox,radio,switch,tab,menuitem,menuitemcheckbox,menuitemradio,option,slider'.split(',').map((r) => `[role=${r}]`).join();
  const OFF = ':disabled,[aria-disabled="true"],[inert]';
  const LEAST = 24;
  const out = { targets: 0, small: [], exempt: [], disabled: [], hidden: [] };
  const item = (el) => ({ text: calls(el), box: boxOf(el.getBoundingClientRect()) });
  /** The control that takes a press at this point, or null. */
  const taker = (x, y) => {
    let e = document.elementFromPoint(x, y);
    while (e?.shadowRoot?.elementFromPoint(x, y) && e.shadowRoot.elementFromPoint(x, y) !== e) e = e.shadowRoot.elementFromPoint(x, y);
    const at = e && closest(e, `${PRESS},label`);
    return at?.matches('label') ? at.control : at;
  };
  // its own box, or its label's: a press there is a press on it. The label first when the control itself is not drawn
  const faces = (el) => (shown(el) ? [el, ...(el.labels ?? [])] : [...(el.labels ?? []), el]);
  const middles = (el) => faces(el).map((e) => ((b) => b && [(b.left + b.right) / 2, (b.top + b.bottom) / 2])(largest(e)));
  const pressed = (el) => middles(el).findIndex((m) => m && taker(...m) === el);
  // from the middle outwards, px by px, as far as the press still goes to `el`
  const reach = (el, x, y, dx, dy) => {
    let n = 0;
    while (n < LEAST && taker(x + dx * (n + 0.5), y + dy * (n + 0.5)) === el) n++;
    return n;
  };
  // a link in a sentence: the line holds it. Words of another block, or of other links, make no sentence
  const inSentence = (el) => {
    const s = css(el);
    // a button counts when it is drawn as words, with no ground or border of its own
    if (!s.display.startsWith('inline') || !(el.matches('a') || (!opaque(el) && !parseFloat(s.borderTopWidth)))) return false;
    const blockOf = (e) => {
      while (e && /^(inline|contents)$/.test(css(e).display)) e = up(e);
      return e;
    };
    const block = blockOf(up(el));
    return lib.texts(block).some((n) => /[\p{L}\p{N}]/u.test(n.data) && !closest(n.parentElement, PRESS) && blockOf(n.parentElement) === block);
  };
  // a control of the browser's own that no style sheet made larger or smaller
  const known = new Map(); // one answer for all that look the same: each question lays the page out again
  const asDrawn = (el) => {
    if (!el.matches('button,input,select,textarea,summary')) return false;
    const { width, height } = el.getBoundingClientRect();
    const look = [el.tagName, el.type, el.className, el.getAttribute('style'), width, height].join('|');
    if (!known.has(look)) known.set(look, unstyled(el, width, height));
    return known.get(look);
  };
  const unstyled = (el, width, height) => {
    const undo = wear(el, { all: 'revert' });
    const own = el.getBoundingClientRect();
    undo();
    return Math.abs(own.width - width) < 0.5 && Math.abs(own.height - height) < 0.5;
  };
  const all = elements(rootOf(rootSelector), PRESS).filter((el) => !closest(el, OFF) || void out.disabled.push(item(el)));
  // the places are read before anything is scrolled
  const small = all.filter((el) => ((b) => b.width < LEAST || b.height < LEAST)(el.getBoundingClientRect())).map((el) => ({ el, found: item(el), at: middles(el), boxes: faces(el).map((e) => boxOf(e.getBoundingClientRect())) }));
  const back = keep();
  const tight = [];
  for (const t of small) {
    const { el } = t;
    bring(el);
    let k = pressed(el);
    if (k < 0) {
      back(); // a strip that snaps may carry it away: put that back and scroll the page alone
      if (!locked('overflowY')) scrollBy({ top: el.getBoundingClientRect().top - innerHeight / 2, behavior: 'instant' });
      k = pressed(el);
    }
    if (k < 0) {
      out.hidden.push(t.found);
      continue;
    }
    const [x, y] = middles(el)[k];
    if (reach(el, x, y, -1, 0) + reach(el, x, y, 1, 0) >= LEAST && reach(el, x, y, 0, -1) + reach(el, x, y, 0, 1) >= LEAST) continue;
    t.middle = t.at[k];
    t.found.box = t.boxes[k];
    // a circle of 24 px on its middle must meet no other target
    for (const r of [6, 9, 11.9])
      for (let turn = 0; !t.near && turn < 24; turn++) {
        const at = taker(x + r * Math.cos((turn * Math.PI) / 12), y + r * Math.sin((turn * Math.PI) / 12));
        if (at && at !== el && !closest(at, OFF)) t.near = at;
      }
    tight.push(t);
  }
  for (const { el, found, middle: [x, y], near: met } of tight) {
    const near = met ?? tight.find((o) => o.el !== el && Math.hypot(o.middle[0] - x, o.middle[1] - y) < LEAST)?.el; // nor the circle of another small one
    if (!near) continue;
    if (inSentence(el) || asDrawn(el)) out.exempt.push(found);
    else out.small.push({ ...found, near: calls(near) });
  }
  back();
  out.targets = all.length - out.hidden.length;
  return out;
};
export async function targets(page, root = 'body') {
  await flat(page);
  const out = { ...(await page.evaluate(inPage(targetsIn, root))), iframes: await iframes(page, root, 'targets') };
  tell('targets', { disabled: out.disabled, hidden: out.hidden, exempt: out.exempt });
  return out;
}

// ── focus ── whether a control can be seen is asked of the picture: does a mark painted over the control show in it?
const focusIn = async (lib) => {
  const { shown, visiblePart, largest, calls, boxOf, wear } = lib;
  const read = () => {
    let el = document.activeElement ?? document.body;
    while (el.shadowRoot?.activeElement) el = el.shadowRoot.activeElement;
    // a tick box, a slider or a list hidden behind what is drawn for it: its label, else the box it stands in
    const drawn = !shown(el) && el.matches('input,select,[role=switch]') && [...(el.labels ?? []), el.parentElement].find((e) => e && shown(e));
    return { el, face: drawn || el, b: (drawn || el).getBoundingClientRect() };
  };
  // a sheet may still slide and a scroll still run: wait until the box holds still, about 1.5 s at most
  let now = read();
  for (let i = 0, still = 0; i < 90 && still < 6; i++) {
    await new Promise(requestAnimationFrame);
    const next = read();
    still = next.el === now.el && ['left', 'top', 'width', 'height'].every((k) => next.b[k] === now.b[k]) ? still + 1 : 0;
    now = next;
  }
  const { el, face, b } = now;
  const at = { what: calls(el), tag: el.tagName, box: boxOf(b), where: 'seen' };
  if (el === document.body || el === document.documentElement) return { at: { ...at, what: '', where: 'on the page body' } };
  if (!shown(face)) return { at: { ...at, where: 'not drawn' } };
  const v = visiblePart(face, b, false);
  const [x, y, right, bottom] = v ? [Math.max(v.left, 0), Math.max(v.top, 0), Math.min(v.right, innerWidth), Math.min(v.bottom, innerHeight)] : [0, 0, 0, 0];
  if (right - x < 1 || bottom - y < 1) return { at: { ...at, where: 'outside the visible part' } };
  // an outline as thick as half the control lies over all of it, its own content too; a field that draws nothing itself is marked as well
  const line = largest(face) ?? b;
  const thick = Math.max(1, Math.floor(Math.min(line.width, line.height) / 2));
  const mark = (colour) => wear(face, colour ? { outline: `${thick}px solid ${colour}`, 'outline-offset': `-${thick}px`, transition: 'none' } : { opacity: '0', transition: 'none' });
  return { at, clip: { x, y, width: right - x, height: bottom - y }, mark };
};
async function focusNow(page) {
  const w = await page.evaluateHandle(inPage(focusIn));
  const { at, clip } = await w.evaluate(({ at, clip }) => ({ at, clip }));
  if (clip) {
    const shot = async (colour) => {
      await w.evaluate((x, c) => void (x.back = x.mark(c)), colour);
      try {
        return (await page.screenshot({ clip, animations: 'disabled' })).toString('base64');
      } finally {
        await w.evaluate((x) => x.back());
      }
    };
    const marked = await shot('rgb(255 0 255)');
    // an outline does not reach every shape: before "covered" is said, fading the control out must change nothing either
    if (marked === (await shot('rgb(0 255 0)')) && (await shot()) === (await page.screenshot({ clip, animations: 'disabled' })).toString('base64')) at.where = 'covered';
  }
  await w.dispose();
  return at;
}
/**
 * `steps`: how many times Tab, or a list of keys ('Shift+Tab', 'Escape') and functions (page => a press). `unseen` holds the steps whose
 * control is outside the visible part of its sheet, dialog or window, under something else, or not drawn; each is printed.
 */
export async function focusWalk(page, steps) {
  const out = { steps: [], unseen: [] };
  for (const step of typeof steps === 'number' ? Array(steps).fill('Tab') : steps) {
    if (typeof step === 'string') await page.keyboard.press(step);
    else await step(page);
    let now;
    for (let tries = 0; !now; tries++)
      try {
        now = await focusNow(page);
      } catch (e) {
        if (tries > 5 || !/navigat|context was destroyed/i.test(e.message)) throw e;
        await page.waitForLoadState(); // the key opened another page, which may send on to a third: read the focus there
      }
    const at = { step: out.steps.length + 1, by: typeof step === 'string' ? step : 'a press', ...now };
    out.steps.push(at);
    if (at.where === 'seen' || at.where === 'on the page body') continue;
    out.unseen.push(at);
    console.error(`focusWalk: step ${at.step} (${at.by}): "${at.what.replace(/\s+/g, ' ')}" at ${at.box} is ${at.where}`);
  }
  return out;
}
