// The self-check of the measures, once per machine, from the package that has Playwright: node <this file>
// Each measure must go red on a bad page planted here and stay green on a clean one; a machine with no font fails at the first line.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { contrast, focusWalk, reflow320, targets, unnamed, zoom200 } from './a11y.mjs';
import { fullWidth, launch } from './browser.mjs';
import spill from './spill.mjs';

const b = await launch();
const p = await b.newPage({ viewport: { width: 1000, height: 600 } });
const show = (html) => p.setContent(`<!doctype html><title>check</title><body style="margin:0;background:#fff;font:14px sans-serif">${html}`);
const texts = (list) => list.map((x) => x.text);

const what = (list) => list.map((x) => x.what);
// what the measures print of the things they left out
const said = [];
console.error = (line) => said.push(line);
const heard = () => said.splice(0);

// ── spill ──
const row = (cell) => `<tr style="height:32px"><td style="height:32px;width:120px;max-width:120px">${cell}</td><td style="width:80px">12.000</td></tr>`;
const table = (id, cells) => `<table id="${id}" style="table-layout:fixed;width:200px;border-collapse:collapse;font:13px sans-serif">${cells.map(row).join('')}</table>`;
const dots = 'overflow:hidden;white-space:nowrap;text-overflow:ellipsis';
await show(
  // clean: an ellipsis cut, a short text, a smaller badge on the same line (one line, not a wrap)
  table('clean', [`<span style="display:block;${dots}">A very long name that is cut with an ellipsis</span>`, 'Short', 'Ab <span style="font-size:10px">X1</span>']) +
    table('bad', [
      '<span style="white-space:nowrap">A long name that runs out of its cell</span>',
      '<span style="display:block;overflow:hidden;white-space:nowrap">A long name clipped with no ellipsis</span>',
      'A long name that wraps onto two or three lines in a row of 32px',
    ]) +
    // an inline span's overflow:hidden clips nothing: its text still runs out of the cell
    table('inline', ['<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">A long name in an inline truncate span that runs on</span>']),
);
const clean = await spill(p, '#clean');
assert.ok(clean.texts > 0, 'no text is drawn: this machine has no font the browser can use, so no picture or measure means anything');
const quiet = (m) => [m.spill, m.cut, m.wrap, m.overlapPairs, m.scrollers];
assert.deepEqual(quiet(clean), [[], [], [], [], []], 'spill: the clean table');
const bad = await spill(p, '#bad');
for (const k of ['spill', 'cut', 'wrap', 'overlapPairs']) assert.ok(bad[k].length >= 1, `spill: ${k} is not seen`);
assert.ok((await spill(p, '#inline')).spill.length >= 1, 'spill: an inline span');
await assert.rejects(spill(p, '#nope'), /no element matches #nope/);
assert.equal((await spill(p, 'body', '#bad')).cut.length, 0, 'spill: skipSelector leaves the bad table out');
// clean outside tables: a cut name beside its amount, a hidden tooltip, a menu over the page, a sticky head over a row, a card
await show(`<div style="display:flex;width:200px"><span style="flex:1;${dots}">A very long customer name</span><span>12.000.000</span></div>
  <div style="position:relative"><span>Heading</span><span style="position:absolute;left:0;visibility:hidden">Hidden</span><span style="position:absolute;left:0;opacity:0">Faded</span></div>
  <div style="position:relative;height:60px"><p>Under the menu</p><ul style="position:absolute;top:0;left:0;margin:0;background:#fff;border:1px solid"><li>Menu entry one</li><li>Menu entry two</li></ul></div>
  <div style="height:60px;overflow:auto" id="roll"><table><thead><tr><th style="position:sticky;top:0;background:#eee">Head</th></tr></thead>${'<tr><td>Row text</td></tr>'.repeat(9)}</table></div>
  <div style="border:1px solid;width:150px;padding:8px"><h3>Card</h3><button>Go <i>&rarr;</i></button></div>`);
await p.evaluate(() => (document.querySelector('#roll').scrollTop = 30));
assert.deepEqual(quiet(await spill(p)), [[], [], [], [], []], 'spill: the clean page');
await show(`<div style="position:relative;height:40px"><h2 style="position:absolute;margin:0">Page title</h2><label style="position:absolute;left:20px">A label</label></div>
  <div style="border:1px solid;width:80px;white-space:nowrap">A text wider than its card</div><div style="overflow-x:auto;width:300px" class="wrap"><table style="width:900px"><tr><td>wide</td></tr></table></div>`);
const loose = await spill(p);
assert.deepEqual([loose.overlapPairs.map((x) => x.slice(0, 2)), texts(loose.spill), loose.scrollers.map((x) => [x.el, x.hidden])], [[['Page title', 'A label']], ['A text wider than its card'], [['wrap', 600]]], 'spill: the bad page');

// words for screen readers, large lines set tight, a hidden slide and a scrolled name are no fault
const sr = 'position:absolute;width:1px;height:1px;overflow:hidden;white-space:nowrap;clip-path:inset(50%)';
await show(`<table><tr><td>Name <span style="${sr}">sort ascending</span></td><td><button>x<span style="${sr}">Delete Acme</span></button></td></tr></table>
  <a href="#" style="${sr};width:auto;height:auto;padding:8px 12px">Skip to the content</a>
  <h1 style="font-size:48px;line-height:1;margin:0"><span style="display:block">Two lines</span><span style="display:block">set tight</span></h1>
  <div style="overflow:hidden;width:200px"><div style="display:flex;width:400px"><p style="width:200px">Slide one</p><p style="width:200px">Slide two</p></div></div>
  <div style="overflow:hidden;width:200px"><div style="overflow:auto;white-space:nowrap" class="roll">A name that a scroll brings whole into view</div></div>`);
const calm = await spill(p);
assert.deepEqual([calm.spill, calm.cut, calm.wrap, calm.overlapPairs, calm.scrollers.length], [[], [], [], [], 1], 'spill: hidden words, tight lines, slides');
await show(`<div style="width:120px;overflow:hidden;white-space:nowrap">A name clipped in its card</div><button style="width:80px;overflow:hidden;white-space:nowrap">Confirm the payment now</button>
  <p style="width:120px;height:18px;line-height:18px;overflow:hidden">A note that is cut after its first line</p>
  <div role="row" style="display:contents"><div role="cell" style="display:contents"><span style="display:block;width:60px;white-space:nowrap">In a cell with no box</span></div></div>`);
const short = await spill(p);
assert.deepEqual([texts(short.cut), short.cells, Object.keys(short.rows).every((h) => h > 0)], [['A name clipped in its card', 'Confirm the payment now', 'A note that is cut after its first line'], 1, true], 'spill: clipped outside a table; a cell with display:contents');

// ── contrast ── the ground is read off the picture: a picture, a gradient or a neighbour under the text is seen
const dark = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="60"><rect width="300" height="60" fill="black"/></svg>');
const noisy = 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="300" height="60">${Array.from({ length: 30 }, (_, i) => `<rect x="${i * 10}" width="10" height="60" fill="hsl(${i * 40} 80% ${20 + i * 2}%)"/>`).join('')}</svg>`);
const on = (src, style, text) => `<div style="position:relative;height:60px"><img src="${src}" style="position:absolute"><span style="position:absolute;${style}">${text}</span></div>`;
await show(`<p style="color:rgb(118 118 118)">enough</p><p style="color:rgb(148 148 148);font-size:24px">large enough</p><button disabled style="color:rgb(204 204 204)">off</button>
  ${on(dark, 'color:white', 'white on a dark picture')}${on(noisy, 'color:white', 'on a photo')}<p style="background:linear-gradient(90deg,white,black);color:gray">over a gradient</p>
  <div style="background:black"><div style="background:white;width:90px;position:relative;height:20px"></div><span style="position:relative;top:-18px;color:black">on a neighbour</span></div>
  <svg width="90" height="20"><text y="15" style="color:white">chart axis</text></svg><p style="color:white;position:absolute;left:-9999px">for a screen reader</p>`);
const fine = await contrast(p);
assert.deepEqual([texts(fine.fails), texts(fine.unknown).sort(), fine.measured], [[], ['on a photo', 'over a gradient'], 5], 'contrast: the clean page');
const night = await b.newPage({ colorScheme: 'dark' }); // a page of its own: the scheme outlives setContent
await night.setContent('<!doctype html><style>:root{color-scheme:dark}</style><p>light on dark</p>');
assert.deepEqual([(await contrast(night)).fails, (await contrast(night)).measured], [[], 1], 'contrast: a dark page with no colour of its own');
await night.close();
await show(`<style>.old::placeholder{color:rgb(187 187 187)}.faint::placeholder{color:black;opacity:.3}.pale::after{content:"written in CSS"}</style>
  <p style="color:rgb(119 119 119)">too pale</p><p style="color:oklch(0.8 0 0)">oklch</p><div style="opacity:.5"><p style="color:rgb(68 68 68)">faded</p></div>
  <div style="background:rgb(34 34 34)"><p style="color:rgb(85 85 85)">on dark</p></div><input class="old" placeholder="hint"><input class="faint" placeholder="faint hint">
  ${on(dark, 'color:rgb(40 40 40)', 'dark on a dark picture')}<svg width="90" height="20"><text y="15" fill="rgb(220 220 220)">pale axis</text></svg><p style="margin-top:900px;color:rgb(200 200 200)">below the fold</p><b class="pale"></b><my-el></my-el>`);
await p.evaluate(() => (document.querySelector('my-el').attachShadow({ mode: 'open' }).innerHTML = '<p style="color:rgb(210 210 210)">in a component</p>'));
const pale = await contrast(p);
assert.deepEqual(texts(pale.fails).sort(), ['below the fold', 'dark on a dark picture', 'faded', 'faint hint', 'hint', 'in a component', 'oklch', 'on dark', 'pale axis', 'too pale'], 'contrast: the bad page');
assert.equal(pale.fails.find((x) => x.text === 'too pale').ratio, 4.47);
assert.deepEqual(texts(pale.unknown), ['written in CSS'], 'contrast: a text of the style sheet is named');
// under a dialog's shade the page is not in use
await show('<p style="color:rgb(210 210 210)">behind</p><div style="position:fixed;inset:0;background:rgb(0 0 0 / .5)"><div role="dialog" style="background:white">Sure?</div></div>');
const shade = await contrast(p);
assert.deepEqual([shade.fails, texts(shade.covered)], [[], ['behind']], 'contrast: a covered text');
await assert.rejects(contrast(p, '#nope'), /no element matches #nope/);
// a closed dialog's shade, faded out, hides nothing; what a see-through layer lies over is still looked at
const faded = '<div style="position:fixed;inset:0;background:rgb(0 0 0 / .5);opacity:0;pointer-events:none"></div>';
await show(`${faded}<p>in sight</p><p style="position:absolute;top:80px">under a bar</p><div style="position:absolute;top:70px;height:60px;width:200px;background:white"></div>`);
const clear = await contrast(p);
assert.deepEqual([clear.measured, texts(clear.covered)], [1, ['under a bar']], 'contrast: a shade that is faded out');
// the page's own transition does not fade the text back in
await show('<style>p{transition:color 2s,-webkit-text-fill-color 2s}</style><p>moves</p>');
assert.deepEqual([(await contrast(p)).measured, (await contrast(p)).measured, await p.evaluate(() => getComputedStyle(document.querySelector('p')).color)], [1, 1, 'rgb(0, 0, 0)'], 'contrast: the text is back at once');
// a measure that dies half way leaves the page as it was
p.screenshot = async () => { throw new Error('no picture'); };
await assert.rejects(contrast(p), /no picture/);
delete p.screenshot;
assert.deepEqual(await p.evaluate(() => [document.adoptedStyleSheets.length, getComputedStyle(document.querySelector('p')).color]), [0, 'rgb(0, 0, 0)'], 'contrast: the page is put back after a failure');

// what is inside the part left out is not said to be skipped, and a text over two lines stays one line
await show('<section id="panel"><p hidden>in the panel</p></section><p hidden>two\n lines</p><p>x</p>');
heard();
assert.deepEqual([texts((await spill(p, 'body', '#panel')).hidden), heard()], [['two\n lines'], ['spill skipped, hidden: 1: "two lines" not drawn']], 'spill: what it says it skipped');
// what it leaves out is printed, one line a kind, with the count and the places
await show(`<button disabled style="position:absolute;left:10px;top:20px;width:60px;height:30px">off</button><p style="display:none">not drawn</p><p style="margin-top:90px">read</p>${'<i hidden>x</i>'.repeat(24)}`);
heard();
const partly = await contrast(p);
assert.deepEqual([partly.measured, texts(partly.disabled), partly.hidden.length], [1, ['off'], 25], 'contrast: what is left out is returned');
const lines = heard();
assert.deepEqual([lines.length, lines[0]], [2, 'contrast skipped, disabled: 1: "off" at 10,20,60,30'], 'contrast: what is left out is printed');
assert.match(lines[1], /^contrast skipped, hidden: 25: "not drawn" not drawn; .*; and 5 more$/, 'contrast: a long list says how long');

// a site's content security policy: the same result as without it, nothing of ours breaks it, and it is still in force
const site = async (policy, body, css, context = {}) => {
  const page = await b.newPage({ viewport: { width: 390, height: 844 }, ...context });
  page.broken = [];
  page.on('console', (m) => /Content Security Policy/.test(m.text()) && page.broken.push(m.text()));
  await page.route('http://site.test/**', (route) => {
    if (route.request().url().endsWith('.css')) return route.fulfill({ contentType: 'text/css', body: `body{margin:0;background:white;font:14px sans-serif}${css}` });
    return route.fulfill({ contentType: 'text/html', headers: policy ? { 'content-security-policy': policy } : {}, body: `<!doctype html><meta name="viewport" content="width=device-width"><title>x</title><link rel="stylesheet" href="/s.css">${body}` });
  });
  await page.goto('http://site.test/');
  return page;
};
const plain = [];
for (const policy of [null, "default-src 'self'", "default-src 'self'; style-src http://site.test/s.css; require-trusted-types-for 'script'"]) {
  const page = await site(policy, '<p class="pale">too pale</p><p>enough</p>', '.pale{color:rgb(150 150 150)}');
  plain.push(await contrast(page));
  assert.deepEqual([texts(plain.at(-1).fails), plain.at(-1).unknown], [['too pale'], []], `contrast: under the policy ${policy}`);
  assert.deepEqual(plain.at(-1), plain[0], 'contrast: the policy changes nothing');
  assert.deepEqual([page.broken, await page.evaluate(() => document.adoptedStyleSheets.length)], [[], 0], 'contrast: it breaks no policy and leaves nothing behind');
  await page.evaluate(() => document.body.append(Object.assign(document.createElement('style'), { textContent: 'p{color:red}' })));
  assert.equal(page.broken.length, policy ? 1 : 0, 'contrast: what the page itself does against its policy is still seen');
  await page.close();
}

// ── the width asked for ── room kept for a scroll bar, one that is drawn, a box that scrolls inside the page
const showing = await launch({ ignoreDefaultArgs: ['--hide-scrollbars'] });
const tall = '<main><p>x</p></main><div class="box"><p>y</p></div>';
for (const [name, from, css] of [['kept free', b, 'html{scrollbar-gutter:stable}'], ['drawn', showing, '']])
  for (const hasTouch of [false, true]) {
    const page = await from.newPage({ viewport: { width: 390, height: 844 }, hasTouch });
    await page.setContent(`<!doctype html><style>${css}body{margin:0}main{height:3000px;background:rgb(0 0 255)}.box{height:50px;overflow-y:scroll;scrollbar-gutter:stable}.box::after{content:"";display:block;height:200px}</style>${tall}`);
    const wide = () => page.evaluate(() => ['main', '.box p'].map((q) => document.querySelector(q).getBoundingClientRect().width));
    assert.equal((await wide())[0], 375, `width: ${name}: this browser shows the fault`);
    for (const measure of [spill, contrast, targets, reflow320]) await assert.rejects(measure(page), /leaves a layout of 375 px in a window of 390 px/, `width: ${name}: ${measure.name} refuses`);
    await fullWidth(page);
    assert.deepEqual(await wide(), [390, 390], `width: ${name}, touch ${hasTouch}`);
    const png = (await page.screenshot({ fullPage: true })).toString('base64');
    const edge = await p.evaluate(async (data) => {
      const picture = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob());
      const g = new OffscreenCanvas(picture.width, picture.height).getContext('2d');
      g.drawImage(picture, 0, 0);
      return [picture.width, picture.height > 3000, ...g.getImageData(389, 2000, 1, 1).data];
    }, png);
    assert.deepEqual(edge, [390, true, 0, 0, 255, 255], `width: ${name}: the picture is filled to its last column`);
    assert.equal((await contrast(page)).measured, 2, `width: ${name}: measured after it`);
    await page.close();
  }
// an app whose own box scrolls, and a bar that only a lower window brings
for (const [name, from, css] of [['kept free', b, 'scrollbar-gutter:stable'], ['drawn', showing, '']]) {
  const page = await from.newPage({ viewport: { width: 390, height: 844 } });
  await page.setContent(`<!doctype html><style>html,body{height:100%;margin:0;overflow:hidden}#app{height:100%;overflow-y:auto;${css}}</style><div id="app"><p style="height:2000px">x</p></div>`);
  await assert.rejects(contrast(page), /leaves a layout of 375 px/, `width: ${name} in the app's own box`);
  await fullWidth(page);
  assert.equal((await contrast(page)).measured, 1, `width: ${name} in the app's own box, repaired`);
  await page.close();
}
for (const from of [b, showing]) {
  const page = await from.newPage({ viewport: { width: 390, height: 844 } });
  await page.setContent('<!doctype html><p>Run <code style="overflow-x:auto;padding:0 5px;border:1px solid">install app</code> first.</p>');
  assert.equal((await contrast(page)).measured, 3, 'width: overflow on words in a line is no scroll bar');
  await page.setContent('<!doctype html><style>html{height:100%;overflow:hidden}body{margin:0;height:100%;overflow:auto;scrollbar-gutter:stable}</style><p style="height:2000px">x</p>');
  await assert.rejects(contrast(page), /leaves a layout of 375 px/, 'width: the body is the box that scrolls');
  await page.close();
}
const lower = await showing.newPage({ viewport: { width: 1000, height: 700 } });
await lower.setContent('<!doctype html><body style="margin:0"><div style="height:620px;width:490px">x</div>');
await assert.rejects(zoom200(lower), /leaves a layout of 485 px in a window of 500 px/, 'width: a bar that comes with 200 %');
assert.equal(lower.viewportSize().width, 1000);
await fullWidth(lower);
assert.equal((await zoom200(lower)).sideways, 0, 'width: …and none after fullWidth');
await showing.close();
// a root its own style sheet makes narrow, or draws larger, is no scroll bar
await show('<style>:root{max-width:300px;margin:0 auto;position:relative;zoom:1.5}</style>slim');
assert.equal((await contrast(p)).measured, 1, 'width: a narrow root element');

// a tag broken over two lines, on its own dark ground: fine; the same tag with a pale ground: not
const tag = (ground) => `<p style="width:120px;font-size:20px">The bill is <mark style="color:white;background:${ground}">past due now</mark></p>`;
await show(tag('rgb(20 40 90)') + '<div style="position:relative"><input style="background:white"><label style="position:absolute;left:4px;top:2px;pointer-events:none;color:rgb(70 70 70)">Label over a field</label></div>');
const inked = await contrast(p);
assert.deepEqual([inked.fails, inked.unknown, inked.covered, inked.measured], [[], [], [], 3], 'contrast: a broken tag, a floating label');
await show(tag('rgb(200 210 240)') + '<div style="position:relative"><input style="background:white"><label style="position:absolute;left:4px;top:2px;pointer-events:none;color:rgb(204 204 204)">Pale label</label></div>');
assert.deepEqual(texts((await contrast(p)).fails), ['past due now', 'Pale label'], 'contrast: a pale broken tag, a pale floating label');
// the page stays as it was found, also a box that only hides: a closed drawer beside it is neither measured nor brought in
const shell = `<style>html{scroll-behavior:smooth}</style><div id="app" style="position:relative;height:500px;overflow:hidden"><h1>Shell</h1><div id="list" style="height:200px;overflow:auto"><div style="height:1500px">top</div><button>end of list</button></div>
  <aside style="position:absolute;left:1000px;top:0;width:300px"><p style="color:rgb(220 220 220)">closed drawer</p></aside></div><p style="margin-top:900px">far below</p>`;
await show(shell);
const where = () => p.evaluate(() => [scrollX, scrollY, ...['app', 'list'].flatMap((i) => [document.getElementById(i).scrollLeft, document.getElementById(i).scrollTop]), document.activeElement.tagName, document.adoptedStyleSheets.length]);
await p.evaluate(() => (scrollTo({ top: 7, behavior: 'instant' }), (document.getElementById('list').scrollTop = 5)));
for (const [name, measure] of Object.entries({ contrast: () => contrast(p), spill: () => spill(p), zoom200: () => zoom200(p) })) {
  const r = await measure();
  assert.deepEqual([...(r.fails ?? []), ...(r.cutOff ?? [])], [], `${name}: the closed drawer`);
  assert.deepEqual(await where(), [0, 7, 0, 0, 0, 5, 'BODY', 0], `${name}: the page is put back`);
}

// ── names ──
await show('<button>Save</button><button aria-label="Close &quot;x&quot;: now"><svg width="9" height="9"></svg></button><label>Mail <input></label><a href="#">Home</a>');
assert.deepEqual(await unnamed(p), { controls: 4, unnamed: [], iframes: 0 }, 'names: the clean page');
await show('<button>Save</button><button style="position:absolute;left:50px;top:40px;width:20px;height:20px;padding:0"><svg width="9" height="9"></svg></button><input><iframe srcdoc="<button></button>"></iframe>');
const bare = await unnamed(p);
assert.deepEqual([bare.unnamed.map((x) => `${x.role} ${x.nth}`), bare.iframes], [['button 1', 'textbox 0'], 1], 'names: the bad page');
assert.deepEqual([bare.unnamed[0].box.x, bare.unnamed[0].box.y], [50, 40], 'names: the place');

// ── phone ── a phone context lays a page that is too wide out wider than its picture
const phone = await b.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
const slim = (w) => phone.setContent(`<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><button>go</button><div style="width:${w}px">x</div>`);
await slim(300);
assert.equal((await contrast(phone)).measured, 2, 'phone: a page that fits');
await slim(700);
await assert.rejects(contrast(phone), /px wide on a phone of 390 px/, 'phone: a page that is too wide');
await phone.close();

// ── 200 % zoom ── what a scroll brings back is not lost, nor what was not in sight at 100 % either
await show(`<a href="#" style="position:absolute;left:-9999px">skip link</a><div style="overflow:auto;white-space:nowrap"><button style="margin-left:700px">scrolls</button></div><div style="height:0;overflow:hidden"><p>closed section</p></div>
  <nav style="position:fixed;left:-300px;width:300px;top:0">closed drawer</nav><div style="overflow:hidden;height:30px"><div style="position:absolute;top:300px;left:0">leaves its box</div></div>
  <p style="height:20px;overflow:hidden;line-height:1">tight line</p><p style="margin-top:900px">below</p>`);
const roomy = await zoom200(p);
assert.deepEqual([roomy.cutOff, roomy.ellipsed, roomy.newAndCut, roomy.gone, roomy.sideways], [[], [], [], [], 0], 'zoom: the clean page');
await p.setContent('<!doctype html><html dir="rtl"><body style="margin:0"><div style="width:900px;height:20px"><button>first</button><button style="margin-right:600px">last</button></div>');
assert.deepEqual((await zoom200(p)).cutOff, [], 'zoom: a page read from the right');
await show(`<style>@media (max-width:600px){.wide{display:none}}</style><div style="overflow:hidden;white-space:nowrap;height:40px"><button style="margin-left:700px">clipped</button></div>
  <div style="position:fixed;top:400px;left:0"><button>under the edge</button></div><button>Edit</button><button class="wide">Edit</button><div style="width:800px">x</div>
  <p style="height:20px;overflow:hidden">${'a text that needs a second line at two hundred per cent '.repeat(2)}</p><p style="width:60%;${dots}">a name that is whole at one hundred and not at two</p>`);
const tight = await zoom200(p);
assert.deepEqual([[...new Set(what(tight.cutOff))], what(tight.ellipsed), tight.gone, tight.sideways], [['clipped', 'under the edge', 'a text that needs a second line at two h'], ['a name that is whole at one hundred and '], ['button Edit'], 300], 'zoom: the bad page');
assert.deepEqual(p.viewportSize(), { width: 1000, height: 600 }, 'zoom: the viewport is put back');
// ── 320 px ── a table in a box of its own is fine; a page, or a pane of text, that scrolls both ways is not
const narrow = await b.newPage({ viewport: { width: 390, height: 600 }, hasTouch: true });
const slot = (html) => narrow.setContent(`<!doctype html><body style="margin:0;font:14px sans-serif">${html}`);
await slot('<p>text that wraps</p><div style="overflow-x:auto"><table style="width:700px"><tr><td>wide</td></tr></table></div>');
const flow = await reflow320(narrow);
assert.deepEqual([flow.sideways, flow.scrollers.map((x) => x.by), flow.cutOff, flow.gone], [0, [380], [], []], '320: a page that fits; the table is named for a look');
await slot('<div style="width:360px">x</div><div style="height:60px;overflow:auto"><p style="width:350px;height:90px">A pane</p></div><div style="overflow:hidden;white-space:nowrap"><button style="margin-left:300px">cut</button></div>');
const slimmer = await reflow320(narrow);
assert.deepEqual([slimmer.sideways, what(slimmer.scrollers), what(slimmer.cutOff).includes('cut'), narrow.viewportSize().width], [40, ['A pane'], true, 390], '320: the bad page');

await slot('<div role="dialog" style="overflow:auto"><p style="width:360px">A form</p></div>');
assert.deepEqual((await reflow320(narrow, '[role=dialog]')).scrollers.map((x) => x.by), [40], '320: the root itself scrolls');
await slot('<style>body{overflow-x:hidden}</style><p>x</p><aside style="position:absolute;left:100%;width:280px">closed drawer</aside>');
assert.equal((await reflow320(narrow)).sideways, 0, '320: a page that refuses to scroll sideways');
await slot('<style>html,body{height:100%;overflow:auto}</style><div style="width:700px">wide</div>');
assert.equal((await reflow320(narrow)).sideways, 380, '320: the body is the box that scrolls');
// ── targets ── under 24 px is a fault only where another target is too near
const small = 'width:20px;height:20px;padding:0;border:0';
await slot(`<button style="width:24px;height:24px;padding:0">a</button><button style="width:24px;height:24px;padding:0">b</button><p><button style="${small}">alone</button></p>
  <p>Read <a href="#">A</a>, <a href="#">B</a> first.</p><p><input type="checkbox" aria-label="one"><input type="checkbox" aria-label="two"></p>
  <label style="display:block;height:30px"><input type="checkbox" style="position:absolute;opacity:0;width:1px;height:1px">Drawn by its label</label><label style="display:block;height:30px"><input type="radio" style="appearance:none;width:16px;height:16px">In a tall label</label>
  <div style="height:0;overflow:hidden"><button style="${small}">c1</button><button style="${small}">c2</button></div><button disabled style="${small}">d1</button><button disabled style="${small}">d2</button>`);
heard();
const eased = await targets(narrow);
assert.deepEqual([eased.small, texts(eased.exempt).sort(), texts(eased.disabled), texts(eased.hidden)], [[], ['A', 'B', 'one', 'two'], ['d1', 'd2'], ['c1', 'c2']], 'targets: the clean page');
assert.deepEqual(heard().map((l) => l.split(':')[0]), ['targets skipped, disabled', 'targets skipped, hidden', 'targets skipped, exempt'], 'targets: what is left out is printed');
await slot(`<button style="${small}">x</button><button style="${small}">y</button><button style="width:80px;height:40px;margin:0 0 0 1px;border:0">big</button><nav style="margin-top:40px"><a href="#">1</a> <a href="#">2</a> <a href="#">A longer link</a></nav>`);
const near = await targets(narrow);
assert.deepEqual([texts(near.small), near.small[0].box.slice(2), near.small[0].near], [['x', 'y', '1', '2'], [20, 20], 'y'], 'targets: the bad page');

// judged by what takes the press, and by what can be pressed: each of these is no fault
for (const [name, html] of Object.entries({
  'a help mark between a label and its field': `<label for="m" style="display:inline-block;width:60px">Mail</label><button style="width:16px;height:16px;padding:0;border:0;margin-left:12px">?</button><br><input id="m" style="width:300px;height:32px;margin-top:10px">`,
  'a wider area by ::after': `<style>.w{position:relative;margin:8px}.w::after{content:"";position:absolute;inset:-8px}</style><button class="w" style="${small}">a</button><button class="w" style="${small}">b</button>`,
  'a picture in a link': `<a href="#"><img src="${dark}" alt="logo" width="40" height="40"></a><button style="width:40px;height:30px;display:block">Menu</button>`,
  'a neighbour in a closed section': `<div style="height:0;overflow:hidden"><button style="width:200px;height:40px">closed</button></div><button style="${small};margin-top:2px">open</button>`,
  'a fixed bar over it before a scroll': `<div style="height:570px"></div><button style="${small}">low</button><div style="height:400px"></div><nav style="position:fixed;bottom:0;left:0;right:0;height:40px;background:white"><button style="width:100%;height:40px">Home</button></nav>`,
  'links in a sentence, drawn as boxes': '<p>Read <a href="#" style="display:inline-block">A</a>, <a href="#" style="display:inline-block">B</a> first.</p>',
  'controls nobody styled': '<style>button{transition:all 1s}</style><button>a</button><button>b</button><br><input><br><input>',
  'buttons drawn as words of a sentence': '<style>.t{all:unset;display:inline-block}</style><p>See <button class="t">A</button>, <button class="t">B</button> first.</p>',
  'a tick box drawn by a picture under it': '<style>td{padding:0;height:30px;width:30px}</style><table><tr><td style="position:relative"><svg width="30" height="30"></svg><input type="checkbox" aria-label="Row" style="position:absolute;inset:0;width:30px;height:30px;margin:0;opacity:0"></td></tr></table>',
})) {
  await slot(html);
  assert.deepEqual((await targets(narrow)).small, [], `targets: ${name}`);
}
await slot(`<style>i input{position:absolute;opacity:0;width:1px;height:1px}label{display:inline-block;width:20px;height:20px}</style><i><input type="radio" id="s1"><label for="s1">*</label><input type="radio" id="s2"><label for="s2">*</label></i>`);
assert.deepEqual((await targets(narrow)).small.map((x) => x.box.slice(2)), [[20, 20], [20, 20]], 'targets: a drawn star, not the hidden input behind it');
// the places are those of the page as it stands, below the fold too, and a strip that snaps hides nothing that was in sight
await slot(`<div style="height:900px"></div><button style="${small}">e</button><button style="${small}">f</button>
  <div style="overflow-x:auto;scroll-snap-type:x mandatory;display:flex;margin-top:40px;width:300px">${[1, 2, 3].map((i) => `<div style="flex:0 0 280px;scroll-snap-align:start;text-align:right"><button style="${small}">g${i}</button><button style="${small}">h${i}</button></div>`).join('')}</div>`);
const deep = await targets(narrow);
assert.deepEqual([deep.small.slice(0, 2).map((x) => [x.text, x.box[1]]), texts(deep.small).filter((x) => /1$/.test(x))], [[['e', 900], ['f', 900]], ['g1', 'h1']], 'targets: the places');
await slot('<p style="margin-top:900px;color:rgb(200 200 200)">pale and low</p>');
assert.equal((await contrast(narrow)).fails[0].box[1], 900, 'contrast: the place below the fold');
// and these are: words of another paragraph make no sentence; a label away from its field makes the field no larger
for (const [name, html, bad] of [
  ['links beside another paragraph', '<footer><a href="#">1</a> <a href="#">2</a><p>All rights reserved</p></footer>', ['1', '2']],
  ['fields under a label that stands away', `<label for="f" style="display:block;height:16px;margin-bottom:10px">One</label><input id="f" style="display:block;height:12px;width:80px;padding:0;border:0"><input aria-label="Two" style="display:block;height:12px;width:80px;padding:0;border:0">`, ['One', 'Two']],
]) {
  await slot(html);
  assert.deepEqual(texts((await targets(narrow)).small), bad, `targets: ${name}`);
}

// ── focus ── a control scrolled out of its sheet, under a sticky head, behind a dialog; a tick box drawn by its label is seen
await slot(`<button id="far" style="position:absolute;left:0;top:10px">Back</button><section style="position:absolute;top:60px;height:200px;width:300px;overflow:auto;scroll-behavior:smooth"><button id="up">Go up</button><div style="height:900px"></div><button id="down">Down</button></section>
  <label style="position:absolute;top:300px"><input id="tick" type="checkbox" style="position:absolute;width:1px;height:1px;clip-path:inset(50%)">Agree</label><div style="position:absolute;top:400px;height:40px;width:200px"><button id="under">Under</button><div style="position:absolute;inset:0;background:white;pointer-events:none"></div></div><my-el style="position:absolute;top:480px"></my-el>`);
await narrow.evaluate(() => (document.querySelector('my-el').attachShadow({ mode: 'open' }).innerHTML = '<button>In a component</button>'));
heard();
const tour = await focusWalk(narrow, 6);
assert.deepEqual(tour.steps.map((x) => [x.what, x.where]), [['Back', 'seen'], ['Go up', 'seen'], ['Down', 'seen'], ['Agree', 'seen'], ['Under', 'covered'], ['In a component', 'seen']], 'focus: each step');
assert.deepEqual(heard(), [`focusWalk: step 5 (Tab): "Under" at ${tour.steps[4].box} is covered`], 'focus: a covered control is named');
const lost = await focusWalk(narrow, ['Shift+Tab', () => narrow.evaluate(() => (document.querySelector('section').scrollTo({ top: 900, behavior: 'instant' }), document.getElementById('up').focus({ preventScroll: true }))), () => narrow.evaluate(() => document.activeElement.blur())]);
assert.deepEqual([lost.steps.map((x) => x.where), lost.unseen.map((x) => x.what)], [['covered', 'outside the visible part', 'on the page body'], ['Under', 'Go up']], 'focus: a press that leaves it out of sight');
assert.match(heard()[1], /^focusWalk: step 2 \(a press\): "Go up" at 0,-\d+,\d+,\d+ is outside the visible part$/, 'focus: …is named too');
// what lies over a control is asked of the picture: each cover hides it, each clear layer does not
const bar = 'position:fixed;bottom:0;left:0;right:0;height:60px';
const low = '<button style="position:fixed;bottom:20px;left:20px;transition:all 1s">Save</button>';
for (const [name, html, where] of [
  ['a bar', `${low}<div style="${bar};background:white"></div>`, 'covered'],
  ['a bar under a clear layer', `${low}<div style="${bar};background:white"></div><div style="position:fixed;inset:0;pointer-events:none"></div>`, 'covered'],
  ['a bar painted by ::before', `<style>.b::before{content:"";position:absolute;inset:0;background:white}</style>${low}<div class="b" style="${bar}"></div>`, 'covered'],
  ['a bar that is a component', `${low}<my-bar style="${bar}"></my-bar>`, 'covered'],
  ['an open dialog', `${low}<div role="dialog" style="position:fixed;inset:0;background:white">Sure?</div>`, 'covered'],
  ['a shade that is faded out', `${low}${faded}`, 'seen'],
  ['a tick box over its own drawing', '<div style="position:relative;width:20px;height:20px"><svg width="20" height="20"><rect width="20" height="20"/></svg><input type="checkbox" aria-label="Row" style="position:absolute;inset:0;opacity:0"></div>', 'seen'],
  ['a field that draws nothing itself', '<div style="border:1px solid;padding:8px"><input aria-label="Mail" style="border:0;outline:0;background:none"></div>', 'seen'],
  ['a link filled by its picture', `<a href="#"><img src="${dark}" alt="logo" width="90" height="40" style="display:block"></a>`, 'seen'],
  ['a list hidden over its drawn value', '<div style="position:relative;width:90px;height:30px">Ten<select aria-label="Rows" style="position:absolute;inset:0;opacity:0"><option>10</option></select></div>', 'seen'],
  ['a control shown only to a mouse', '<style>button{opacity:0}</style><button>Edit</button>', 'not drawn'],
]) {
  await slot(html);
  await narrow.evaluate(() => document.querySelector('my-bar') && (document.querySelector('my-bar').attachShadow({ mode: 'open' }).innerHTML = '<div style="height:60px;background:white"></div>'));
  assert.equal((await focusWalk(narrow, 1)).steps[0].where, where, `focus: ${name}`);
  assert.equal(await narrow.evaluate(() => getComputedStyle(document.activeElement).opacity + document.activeElement.style.cssText.includes('important')), `${/only|tick|a list/.test(name) ? 0 : 1}false`, `focus: ${name}: the control is put back`);
}
await narrow.close();
// a page that sends on to another at once keeps the steps too
const moved = await b.newPage();
await moved.route('http://site.test/**', (route) => route.fulfill({ contentType: 'text/html', body: route.request().url().endsWith('/in') ? '<!doctype html><script>location.replace("/home")</script>' : '<!doctype html><a href="/in">Sign in</a>' }));
await moved.goto('http://site.test/');
assert.deepEqual([(await focusWalk(moved, ['Tab', 'Enter', 'Tab'])).steps.map((x) => x.where), moved.url()], [['seen', 'on the page body', 'seen'], 'http://site.test/home'], 'focus: across a page that redirects');
await moved.close();
// a key that opens another page keeps the steps so far, and nothing here breaks the site's policy
const pages = await site("default-src 'self'", '<a href="/next">Next</a>', '');
const went = await focusWalk(pages, ['Tab', 'Enter', 'Tab']);
assert.deepEqual([went.steps.map((x) => x.where), pages.url(), pages.broken], [['seen', 'on the page body', 'seen'], 'http://site.test/next', []], 'focus: across two pages');
await pages.close();

// texts a narrow page leaves out; words that only moved are not lost; a list pushed out of a page that cannot scroll
await show('<style>@media(max-width:700px){.wide{display:none}}@media(min-width:701px){.slim{display:none}}</style><p class="wide">Amount due</p><p class="wide">Moved words</p><p class="slim">Moved words</p>');
assert.deepEqual([what((await zoom200(p)).goneTexts)], [['Amount due']], 'zoom: a text that is gone');
await show('<style>@media(max-width:700px){label{display:none}}</style><label for="e">Email address</label><input id="e">');
assert.deepEqual(what((await zoom200(p)).goneTexts), ['Email address'], 'zoom: the label of a field is gone');
const locked = (filter) => `<style>body{height:100vh;overflow:hidden}</style><div style="height:${filter}px">filters</div><div style="height:150px;overflow:auto"><p>row one</p><p>row two</p><p style="margin-top:400px">last row</p></div>`;
await show(locked(320));
assert.deepEqual(what((await zoom200(p)).cutOff), ['row one', 'row two', 'last row'], 'zoom: a list out of reach');
await show(locked(100));
assert.deepEqual((await zoom200(p)).cutOff, [], 'zoom: a list within reach');
await show('<style>body{height:100vh;overflow:hidden;display:flex;flex-direction:column}</style><div style="height:280px;flex:none">cards</div><main style="flex:1;min-height:0;overflow:auto"><p>squeezed row</p></main><footer style="height:14px;flex:none">foot</footer>');
assert.deepEqual(what((await zoom200(p)).cutOff), ['squeezed row'], 'zoom: a list squeezed to nothing');
await p.setViewportSize({ width: 390, height: 844 });
await assert.rejects(zoom200(p), /start from a width of 960/);
await p.setViewportSize({ width: 1000, height: 600 });

// diff, crop
const dir = mkdtempSync(join(tmpdir(), 'design-review-'));
try {
  for (const [side, x] of [['a', 10], ['b', 14]]) {
    mkdirSync(join(dir, side));
    await show('<p>same</p>');
    await p.screenshot({ path: join(dir, side, 'same.png') });
    await show(`<div style="position:absolute;left:${x}px;top:20px;width:30px;height:10px;background:#000"></div>`);
    await p.screenshot({ path: join(dir, side, 'moved.png') });
    await show(`<div style="height:100px;background:rgb(${x + 240} ${x + 240} ${x + 240})"></div>`);
    await p.screenshot({ path: join(dir, side, 'shade.png') });
  }
  const node = (script, ...args) => execFileSync(process.execPath, [join(import.meta.dirname, script), ...args], { encoding: 'utf8', stdio: 'pipe' });
  const diff = () => node('diff.mjs', join(dir, 'a'), join(dir, 'b'));
  const said = diff();
  assert.match(said, /^same\.png +same$/m, 'diff: two equal pictures');
  assert.match(said, /^moved\.png +80 px differ, 80 by more than a shade, in box 10,20 34x10$/m, 'diff: a box moved by 4 px');
  assert.match(said, /^shade\.png +100000 px differ, 0 by more than a shade, in box 0,0 1000x100$/m, 'diff: a slight shade is not "same"');
  writeFileSync(join(dir, 'b', 'same.png'), 'not a picture');
  assert.throws(diff, (e) => e.status === 1 && /unreadable PNG/.test(e.stdout), 'diff: a broken picture');
  node('crop.mjs', join(dir, 'a', 'moved.png'), join(dir, 'crop.png'), '10', '20', '30', '10');
  const size = readFileSync(join(dir, 'crop.png')).subarray(16, 24);
  assert.deepEqual([size.readUInt32BE(0), size.readUInt32BE(4)], [60, 20], 'crop: 30x10 at 200 %');
  assert.throws(() => node('crop.mjs', join(dir, 'b', 'same.png'), join(dir, 'x.png'), '0', '0', '9', '9'), (e) => e.status === 1, 'crop: a broken picture');
  assert.throws(() => node('crop.mjs', join(dir, 'a', 'moved.png'), join(dir, 'x.png'), '990', '0', '30', '9'), (e) => /is not inside/.test(e.stderr), 'crop: a box outside the picture');
} finally {
  rmSync(dir, { recursive: true });
}
await b.close();
console.log('design-review self-check ok: spill, contrast, width, names, zoom, reflow, targets, focus, diff, crop');
