// The browser of the repository under review: its own Playwright, looked up from the current directory (these scripts live in the
// plugin, where a bare import would find nothing). Anything missing is one line on stderr and rc 69, never an empty result.
import { createRequire } from 'node:module';
import { inPage } from './in-page.mjs';

export function stop(line, code = 69) {
  console.error(`design-review: ${line}`);
  process.exit(code);
}

export function playwright(dir = process.cwd()) {
  const require = createRequire(`${dir}/package.json`);
  for (const name of ['@playwright/test', 'playwright', 'playwright-core']) {
    let path;
    try {
      path = require.resolve(name);
    } catch {
      continue; // not a dependency here: try the next name
    }
    return require(path);
  }
  return stop(`no Playwright for Node can be loaded from ${dir}: run this in the package that has it (nothing is installed for you)`);
}

export async function launch(options) {
  const { chromium } = playwright();
  try {
    return await chromium.launch(options);
  } catch (e) {
    const said = String(e.message).split('\n').map((l) => l.trim());
    const why = said.find((l) => /shared librar|doesn't exist|missing dependencies/i.test(l)) ?? said[0];
    return stop(`the browser of this repository's Playwright does not start: ${why.slice(0, 300)}`);
  }
}

// the px a scroll bar takes from the layout, or `scrollbar-gutter` keeps free for one, on the page or in a box that scrolls in it.
// `innerWidth` and `clientWidth` do not show it on the page itself: its root element does, without the page's own style for it
const PLAIN = 'position:static;display:block;float:none;width:auto;min-width:0;max-width:none;margin:0;zoom:1;transform:none;transition:none;'.replaceAll(';', '!important;');
const barRoom = (page, width) =>
  page.evaluate(
    inPage((lib, plain, width) => {
      const { css, dress, elements, flows, scrolls } = lib;
      const undress = dress(`:root{${plain}}`);
      const root = width - document.documentElement.getBoundingClientRect().width;
      undress();
      const boxes = [document.body, ...elements(document.body, '*')].filter((e) => e instanceof HTMLElement && !flows(css(e)) && scrolls(css(e).overflowY));
      const inside = boxes.map((e) => e.offsetWidth - e.clientWidth - parseFloat(css(e).borderLeftWidth) - parseFloat(css(e).borderRightWidth));
      return Math.round(Math.max(root, ...inside));
    }, PLAIN, width),
  );
/** Throws when a scroll bar takes room from the layout: a text that wraps only there would be a false finding. */
export async function atWidth(page) {
  const size = page.viewportSize();
  const room = size ? await barRoom(page, size.width) : 0;
  if (room > 1) throw new Error(`design-review: a scroll bar leaves a layout of ${size.width - room} px in a window of ${size.width} px: call fullWidth(page) first`);
}
/** Gives the page the room its scroll bars take or keep free, as on a phone. For the document shown now: call it after each load. */
export async function fullWidth(page) {
  await page.evaluate(inPage((lib) => void lib.dress('*{scrollbar-width:none!important}')));
  await atWidth(page);
}

/** What a measure left out, one line a kind on stderr: how many, and where. `kinds`: { kind: [{ text, box }] } */
export function tell(measure, kinds) {
  for (const [kind, list] of Object.entries(kinds)) {
    if (!list.length) continue;
    const places = list.slice(0, 20).map(({ text, box }) => `"${text.replace(/\s+/g, ' ')}" ${box?.[2] ? `at ${box}` : 'not drawn'}`);
    console.error(`${measure} skipped, ${kind}: ${list.length}: ${places.join('; ')}${list.length > 20 ? `; and ${list.length - 20} more` : ''}`);
  }
}
