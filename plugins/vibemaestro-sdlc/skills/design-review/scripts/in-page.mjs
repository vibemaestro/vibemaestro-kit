// What the measures share inside the page. A page function cannot import, so `inPage` sends this one's source along with it:
//   await page.evaluateHandle(inPage(fn, a, b))   runs fn(lib, a, b) in the page
export const inPage = (fn, ...args) => `(${fn})((${lib})(), ${args.map((a) => JSON.stringify(a ?? null)).join()})`;

function lib() {
  const css = (e, part) => getComputedStyle(e, part);
  // the parent as it is drawn: the slot of a web component, or the component itself above its shadow root
  const up = (e) => e.assignedSlot ?? e.parentElement ?? e.getRootNode().host ?? null;
  const within = (e, outer) => {
    for (; e; e = up(e)) if (e === outer) return true;
    return false;
  };
  const closest = (e, selector) => {
    for (; e; e = up(e)) if (e.matches(selector)) return e;
    return null;
  };
  const rootOf = (selector) => {
    const root = document.querySelector(selector);
    // never the whole page instead: a panel not open yet would read as the list behind it
    if (!root) throw new Error(`design-review: no element matches ${selector}`);
    return root;
  };
  /** Every node under `top`, open shadow roots included, in document order. */
  function* nodes(top) {
    for (const n of top.childNodes) {
      yield n;
      if (n.shadowRoot) yield* nodes(n.shadowRoot);
      yield* nodes(n);
    }
  }
  const elements = (top, selector) => [...nodes(top)].filter((n) => n.nodeType === 1 && n.matches(selector));
  const texts = (top) =>
    [...nodes(top)].filter(
      (n) => n.nodeType === 3 && n.textContent.trim() && n.parentElement && !n.parentElement.closest('script,style,noscript,option,textarea,title'),
    );
  // how words for screen readers are put out of sight
  const away = (e) => {
    const s = css(e);
    return /^inset\((50|100)%/.test(s.clipPath) || /^rect\((0|1)px,? (0|1)px,? (0|1)px,? (0|1)px\)$/.test(s.clip) || (s.overflowX !== 'visible' && s.display !== 'inline' && s.display !== 'contents' && e.offsetWidth <= 1 && e.offsetHeight <= 1);
  };
  // an element with display:contents has no box of its own: it is seen when its parent is
  const shown = (e) => {
    const seen = css(e).display === 'contents' ? css(e).visibility === 'visible' && (!up(e) || shown(up(e))) : e.checkVisibility({ visibilityProperty: true, opacityProperty: true });
    if (seen) for (let x = e; x; x = up(x)) if (away(x)) return false;
    return seen;
  };
  const flows = (s) => s.display === 'inline' || s.display === 'contents'; // overflow does not apply to an inline box
  /** The ancestors whose overflow applies to `el` (itself too with `own`), inside out; `fixed` when the viewport holds it. */
  const holders = (el, own) => {
    const list = [];
    const first = css(el);
    if (own && !flows(first)) list.push([el, first]);
    let position = first.position;
    for (let e = up(el); e && e !== document.body && e !== document.documentElement; e = up(e)) {
      const s = css(e);
      const moves = s.transform !== 'none' || s.filter !== 'none' || s.perspective !== 'none' || /paint|layout|strict|content/.test(s.contain);
      // an absolute or fixed box leaves the ancestors that do not hold it, and their overflow with them
      if ((position === 'fixed' && !moves) || (position === 'absolute' && s.position === 'static' && !moves)) continue;
      if (!flows(s)) list.push([e, s]);
      position = s.position;
    }
    return { list, fixed: position === 'fixed' };
  };
  const scrolls = (v) => v === 'auto' || v === 'scroll';
  const hides = (v) => v === 'hidden' || v === 'clip';
  /** Does the page itself refuse to scroll on this axis ('overflowX' or 'overflowY')? */
  const locked = (axis) => {
    const [h, b] = [document.documentElement, document.body].map((e) => css(e)[axis]);
    return hides(h) ? !scrolls(b) : h === 'visible' && hides(b);
  };
  /** Scrolls `el` to the middle as a person could: never a box that only hides, which scrollIntoView moves too. */
  const bring = (el) => {
    const { list, fixed } = holders(el, false);
    const by = (c, x, y) => {
      const b = el.getBoundingClientRect();
      return { left: x ? (b.left + b.right - c.left - c.right) / 2 : 0, top: y ? (b.top + b.bottom - c.top - c.bottom) / 2 : 0, behavior: 'instant' };
    };
    for (const [e, s] of list) if (scrolls(s.overflowX) || scrolls(s.overflowY)) e.scrollBy(by(e.getBoundingClientRect(), scrolls(s.overflowX), scrolls(s.overflowY)));
    if (fixed) return;
    const view = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
    const [x, y] = [!locked('overflowX'), !locked('overflowY')];
    document.body.scrollBy(by(view, x, y));
    scrollBy(by(view, x, y));
  };
  /** Remembers every scroll position; the function it returns puts them back. */
  const keep = () => {
    const at = elements(document, '*').filter((e) => e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight).map((e) => [e, e.scrollLeft, e.scrollTop]);
    return () => at.forEach(([e, left, top]) => (e.scrollLeft !== left || e.scrollTop !== top) && e.scrollTo({ left, top, behavior: 'instant' }));
  };
  /** The part of `box` that no ancestor hides now, or null. */
  const visiblePart = (el, box, own) => {
    const r = { left: box.left, right: box.right, top: box.top, bottom: box.bottom };
    for (const [e, s] of holders(el, own).list) {
      const c = e.getBoundingClientRect();
      if (s.overflowX !== 'visible') [r.left, r.right] = [Math.max(r.left, c.left), Math.min(r.right, c.right)];
      if (s.overflowY !== 'visible') [r.top, r.bottom] = [Math.max(r.top, c.top), Math.min(r.bottom, c.bottom)];
    }
    return r.right - r.left > 1 && r.bottom - r.top > 1 ? r : null;
  };
  /** Cut on purpose with "…": the text's element or an ancestor of it that does so now. */
  const elided = (el) => {
    for (let e = el; e && e !== document.body; e = up(e)) {
      const s = css(e);
      if (flows(s) || s.overflowX === 'visible') continue;
      if (s.textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 1) return e;
      if (s.webkitLineClamp !== 'none' && e.scrollHeight > e.clientHeight + 2) return e;
    }
    return null;
  };
  const rangeOf = (n) => {
    const r = document.createRange();
    r.selectNodeContents(n);
    return r;
  };
  /** The boxes of a text's lines, no higher than the line: a font's own box is higher and reaches into the next line. */
  const lines = (n) => {
    const h = parseFloat(css(n.parentElement).lineHeight); // NaN for `normal`
    return [...rangeOf(n).getClientRects()].filter((b) => b.width >= 1).map((b) => {
      const off = b.height > h ? (b.height - h) / 2 : 0;
      return { left: b.left, right: b.right, top: b.top + off, bottom: b.bottom - off };
    });
  };
  const around = (boxes) => ({ left: Math.min(...boxes.map((b) => b.left)), right: Math.max(...boxes.map((b) => b.right)), top: Math.min(...boxes.map((b) => b.top)), bottom: Math.max(...boxes.map((b) => b.bottom)) });
  /** The box of an element; of one with display:contents, the box around what is in it. */
  const boxFor = (e) => {
    if (css(e).display !== 'contents') return e.getBoundingClientRect();
    const inside = [...e.childNodes].flatMap((n) => (n.nodeType === 1 ? [boxFor(n)] : n.nodeType === 3 ? lines(n) : [])).filter((b) => b.right > b.left);
    return inside.length ? around(inside) : e.getBoundingClientRect();
  };
  /** The largest box of an element: a link over two lines has two, one round a block has empty ones too. */
  const largest = (e) => [...e.getClientRects()].sort((a, b) => b.width * b.height - a.width * a.height)[0] ?? null;
  const says = (e) => (e.getAttribute('aria-label') || e.innerText || e.placeholder || e.title || e.tagName).trim().slice(0, 40);
  /** The same, and a field with no words of its own goes by its label. */
  const calls = (e) => (says(e) === e.tagName && e.labels?.[0]?.innerText.trim().slice(0, 40)) || says(e);
  const boxOf = (b) => [b.left, b.top, b.right - b.left, b.bottom - b.top].map(Math.round);
  const draws = (none) => (e) => css(e).backgroundImage !== 'none' || !none.test(css(e).backgroundColor) || e.matches('img,video,canvas,iframe');
  const opaque = draws(/^(transparent|rgba\(.*, 0(\.\d+)?\)|.*\/ 0?(\.\d+)?\))$/); // hides what is under it
  const painted = draws(/^(transparent|rgba\(.*, 0\)|.*\/ 0\))$/); // a see-through shade counts too
  /** What the pointer would meet at a point, topmost first, through open shadow roots. */
  const stack = (x, y, from = document) => from.elementsFromPoint(x, y).flatMap((e) => (e.shadowRoot && e.shadowRoot !== from ? [...stack(x, y, e.shadowRoot).filter((s) => s !== e && within(s, e)), e] : [e]));
  /** Is nothing painted over `el` at this point? A layer that is faded out, or paints nothing, hides nothing: look under it. */
  const free = (el, x, y) => {
    for (const e of stack(x, y)) {
      if (within(el, e)) return true;
      if (!within(e, el) && painted(e) && shown(e)) return false;
    }
    return true;
  };
  /** Adds a style sheet, to open shadow roots too, and returns what takes it off. Built in script: a content security policy does not rule on it. */
  const dress = (text) => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(text);
    const roots = [document, ...elements(document, '*').map((e) => e.shadowRoot).filter(Boolean)];
    for (const r of roots) r.adoptedStyleSheets = [...r.adoptedStyleSheets, sheet];
    return () => {
      // the page's own transitions would fade the text back in, and the next picture catch it half way
      sheet.replaceSync('*,*::before,*::after,*::placeholder{transition:none!important}');
      void document.documentElement.offsetWidth;
      for (const r of roots) r.adoptedStyleSheets = r.adoptedStyleSheets.filter((x) => x !== sheet);
    };
  };
  /** Gives one element a style of ours, and returns what puts its own back, with no transition on the way. */
  const wear = (el, style) => {
    const [had, was] = [el.hasAttribute('style'), el.style.cssText];
    for (const [k, v] of Object.entries(style)) el.style.setProperty(k, v, 'important');
    return () => {
      el.style.cssText = was;
      el.style.setProperty('transition', 'none', 'important');
      void el.getBoundingClientRect();
      el.style.cssText = was;
      if (!had) el.removeAttribute('style');
    };
  };
  return { css, up, within, closest, rootOf, nodes, elements, texts, shown, flows, scrolls, hides, locked, bring, keep, holders, visiblePart, elided, rangeOf, lines, boxFor, largest, says, calls, boxOf, opaque, stack, free, dress, wear };
}
