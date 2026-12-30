// Texts that leave their place: await spill(page, rootSelector, skipSelector)
// rootSelector: where to look (a panel, a dialog, the main area). skipSelector (optional): what is inside it is left out, so the list
// behind an open panel can be measured apart from the panel.
//   spill         a text outside its cell, or outside the card or button it stands in, that no ancestor clips: `by` in px
//   cut           a text that is clipped with no ellipsis, in a cell or anywhere else; words kept for screen readers are left out
//   wrap          a cell with more lines than one, or text hidden below its box
//   overlapPairs  two texts drawn over each other: [text, text, px]
//   scrollers     boxes that scroll sideways, and how many px they hide (`page` is the page itself)
//   hidden        texts that are not drawn, so not measured; printed too
// Also the row heights (counted per cell: divide by the column count) and the header widths.
import { atWidth, tell } from './browser.mjs';
import { inPage } from './in-page.mjs';

const measure = (lib, rootSelector, skipSelector) => {
  const { css, up, within, closest, rootOf, elements, texts, shown, flows, scrolls, hides, bring, keep, holders, visiblePart, elided, lines: linesOf, boxFor, boxOf, opaque, stack } = lib;
  const root = rootOf(rootSelector);
  const skip = skipSelector ? rootOf(skipSelector) : null;
  const mine = (e) => !(skip && within(e, skip)) && shown(e);
  const CELL = 'td,th,[role="cell"],[role="gridcell"],[role="rowheader"],[role="columnheader"]';
  const out = { tabs: [], selected: null, rows: {}, spill: [], cut: [], wrap: [], overlapPairs: [], scrollers: [], headW: [], hidden: [], cells: 0, texts: 0 };
  for (const t of elements(root, '[role="tab"]')) {
    out.tabs.push(t.textContent.trim());
    if (t.getAttribute('aria-selected') === 'true') out.selected = t.textContent.trim();
  }
  for (const n of texts(root)) if (!shown(n.parentElement) && !(skip && within(n.parentElement, skip))) out.hidden.push({ text: n.textContent.trim().slice(0, 40), box: boxOf(n.parentElement.getBoundingClientRect()) });
  const clipper = (el, stop) => {
    for (let e = el; e && e !== up(stop); e = up(e)) {
      const s = css(e);
      if (!flows(s) && (s.overflowX !== 'visible' || s.overflowY !== 'visible')) return e;
    }
    return null;
  };
  const outside = (b, c) => Math.round(Math.max(b.right - c.right, c.left - b.left, b.bottom - c.bottom, c.top - b.top));
  const all = texts(root).filter((n) => mine(n.parentElement)).map((n) => ({ n, el: n.parentElement, text: n.textContent.trim().slice(0, 40), cell: closest(n.parentElement, CELL) }));

  for (const cell of elements(root, CELL)) {
    if (!mine(cell)) continue;
    const c = boxFor(cell);
    if (c.right - c.left === 0 || c.bottom - c.top === 0) continue;
    out.cells++;
    const row = closest(cell, 'tr,[role="row"]');
    if (row) {
      const h = Math.round(boxFor(row).bottom - boxFor(row).top);
      out.rows[h] = (out.rows[h] ?? 0) + 1;
    }
    const lines = [];
    for (const t of all.filter((x) => x.cell === cell)) {
      const clip = clipper(t.el, cell);
      for (const b of linesOf(t.n)) {
        out.texts++;
        lines.push([b.top, b.bottom]);
        if (!clip && outside(b, c) > 1) out.spill.push({ text: t.text, by: outside(b, c) });
      }
      if (clip && clip.scrollWidth > clip.clientWidth + 1 && css(clip).textOverflow !== 'ellipsis')
        out.cut.push({ text: t.text, over: clip.scrollWidth - clip.clientWidth, el: clip.tagName });
      if (clip && clip.scrollHeight > clip.clientHeight + 2) out.wrap.push({ text: t.text, hiddenPx: clip.scrollHeight - clip.clientHeight });
    }
    // lines are boxes that share no height: a smaller badge on the same line overlaps it and counts as the same line
    lines.sort((a, b) => a[0] - b[0]);
    let count = 0;
    let bottom = -Infinity;
    for (const [top, bot] of lines) {
      if (top >= bottom - 1) count++;
      bottom = Math.max(bottom, bot);
    }
    if (count > 1) out.wrap.push({ text: cell.textContent.trim().slice(0, 40), lines: count, cellH: Math.round(c.bottom - c.top) });
  }

  // outside tables: the nearest ancestor that draws a box (a border or a ground) is the text's place
  for (const t of all) {
    if (t.cell) continue;
    out.texts++;
    for (let e = t.el; e && e !== root && e !== document.body; e = up(e)) {
      const s = css(e);
      const edge = ['Top', 'Right', 'Bottom', 'Left'].filter((k) => parseFloat(s[`border${k}Width`]) > 0 && s[`border${k}Style`] !== 'none').length > 1;
      if (flows(s) || (!edge && !opaque(e))) continue;
      const c = e.getBoundingClientRect();
      const by = Math.max(0, ...linesOf(t.n).map((b) => visiblePart(t.el, b, true)).filter(Boolean).map((b) => outside(b, c)));
      if (by > 1) out.spill.push({ text: t.text, by, from: e.tagName });
      break;
    }
  }

  // outside tables: a text part of which is seen and part of which a box hides for good; one wholly hidden is a closed panel
  for (const t of all) {
    if (t.cell || elided(t.el)) continue;
    const ls = linesOf(t.n);
    if (!ls.some((b) => visiblePart(t.el, b, true))) continue;
    let [x, y] = [true, true];
    for (const [e, s] of holders(t.el, true).list) {
      const c = e.getBoundingClientRect();
      const over = Math.round(Math.max(0, ...ls.map((b) => Math.max(x && hides(s.overflowX) ? Math.max(b.right - c.right, c.left - b.left) : 0, y && hides(s.overflowY) ? Math.max(b.bottom - c.bottom, c.top - b.top) : 0))));
      if (over > 2) {
        out.cut.push({ text: t.text, over, el: e.tagName });
        break;
      }
      [x, y] = [x && !scrolls(s.overflowX), y && !scrolls(s.overflowY)];
    }
  }

  // two texts over each other, by the part of each that is seen
  const boxes = (t) => linesOf(t.n).map((b) => visiblePart(t.el, b, true)).filter(Boolean);
  const meet = (p, q) => {
    const m = { left: Math.max(p.left, q.left), right: Math.min(p.right, q.right), top: Math.max(p.top, q.top), bottom: Math.min(p.bottom, q.bottom) };
    return m.right - m.left > 1 && m.bottom - m.top > 2 ? m : null;
  };
  const overlap = (a, b) => {
    for (const p of boxes(a)) for (const q of boxes(b)) if (meet(p, q)) return meet(p, q);
    return null;
  };
  // the upper one stands on a ground of its own (a sticky cell, a menu, a dialog): the lower one is covered there, not mixed with it
  const covered = (a, b, m) => {
    const at = stack((m.left + m.right) / 2, (m.top + m.bottom) / 2);
    const [i, j] = [a, b].map((t) => at.findIndex((e) => e === t.el || within(e, t.el)));
    if (i < 0 || j < 0) return at.some((e) => opaque(e) && within(a.el, e) !== within(b.el, e));
    const [lower, last] = i < j ? [b.el, j] : [a.el, i];
    return at.slice(0, last).some((e) => opaque(e) && !within(lower, e));
  };
  const place = all.map((t) => ({ t, rs: boxes(t) })).filter((x) => x.rs.length);
  const back = keep();
  for (let i = 0; i < place.length; i++)
    for (let j = i + 1; j < place.length; j++) {
      if (!place[i].rs.some((p) => place[j].rs.some((q) => meet(p, q)))) continue;
      const [a, b] = [place[i].t, place[j].t];
      let m = overlap(a, b);
      if (m && (m.top < 0 || m.left < 0 || m.bottom > innerHeight || m.right > innerWidth)) {
        bring(a.el);
        m = overlap(a, b);
      }
      if (m && !covered(a, b, m)) out.overlapPairs.push([a.text, b.text, Math.round(m.right - m.left)]);
    }
  back();

  for (const h of elements(root, '[role="columnheader"],th')) {
    const r = h.getBoundingClientRect();
    out.headW.push([h.textContent.trim().slice(0, 12), Math.round(r.width), Math.round(r.height)]);
  }
  const wide = document.scrollingElement;
  if (wide.scrollWidth > wide.clientWidth + 1) out.scrollers.push({ el: 'page', hidden: wide.scrollWidth - wide.clientWidth });
  for (const e of [root, ...elements(root, '*')])
    if (e !== document.body && scrolls(css(e).overflowX) && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0 && mine(e))
      out.scrollers.push({ el: e.getAttribute('aria-label') || e.className.toString().slice(0, 40) || e.tagName, hidden: e.scrollWidth - e.clientWidth, box: boxOf(e.getBoundingClientRect()) });
  return out;
};
export default async (page, root = 'body', skip = null) => {
  await atWidth(page);
  const out = await page.evaluate(inPage(measure, root, skip));
  tell('spill', { hidden: out.hidden });
  return out;
};
