// node diff.mjs <dirA> <dirB> : per PNG name in both, the count of pixels that differ and their box, through the browser (no image
// library). `same` is every pixel equal; "by more than a shade" counts the ones a person could see. A name on one side only, or a
// PNG that cannot be read, is a line and rc 1: a shot that failed is not "same".
import { readdirSync, readFileSync } from 'node:fs';
import { launch, stop } from './browser.mjs';
const [a, b] = process.argv.slice(2);
if (!b) stop('usage: node diff.mjs <dirA> <dirB>', 64);
const [inA, inB] = [a, b].map((d) => {
  try {
    return readdirSync(d).filter((n) => n.endsWith('.png'));
  } catch (e) {
    return stop(`cannot read the folder ${d} (${e.code})`, 1);
  }
});
const say = (n, r) => console.log(n.padEnd(48), r);
for (const n of inA.filter((n) => !inB.includes(n))) say(n, `only in ${a}`);
for (const n of inB.filter((n) => !inA.includes(n))) say(n, `only in ${b}`);
const names = inA.filter((n) => inB.includes(n));
if (!names.length) stop(`no PNG name is in both ${a} and ${b}: nothing was compared`, 1);
if (names.length < Math.max(inA.length, inB.length)) process.exitCode = 1;
const br = await launch();
const p = await br.newPage();
for (const n of names) {
  const r = await p.evaluate(
    async ([x, y]) => {
      const load = (s) => new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = s; });
      const [i, j] = [await load(x), await load(y)];
      if (i === null || j === null) return 'unreadable PNG';
      if (i.width !== j.width || i.height !== j.height) return `size ${i.width}x${i.height} vs ${j.width}x${j.height}`;
      const px = (im) => { const c = new OffscreenCanvas(im.width, im.height); const g = c.getContext('2d'); g.drawImage(im, 0, 0); return g.getImageData(0, 0, im.width, im.height).data; };
      const [d, e] = [px(i), px(j)];
      let n = 0, far = 0, x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1;
      for (let k = 0; k < d.length; k += 4)
        if (d[k] !== e[k] || d[k + 1] !== e[k + 1] || d[k + 2] !== e[k + 2]) {
          n++; if (Math.max(Math.abs(d[k] - e[k]), Math.abs(d[k + 1] - e[k + 1]), Math.abs(d[k + 2] - e[k + 2])) > 8) far++;
          const q = k / 4, xx = q % i.width, yy = Math.floor(q / i.width);
          x0 = Math.min(x0, xx); y0 = Math.min(y0, yy); x1 = Math.max(x1, xx); y1 = Math.max(y1, yy);
        }
      return n === 0 ? 'same' : `${n} px differ, ${far} by more than a shade, in box ${x0},${y0} ${x1 - x0 + 1}x${y1 - y0 + 1}`;
    },
    [a, b].map((d) => 'data:image/png;base64,' + readFileSync(`${d}/${n}`).toString('base64')),
  );
  if (r === 'unreadable PNG') process.exitCode = 1;
  say(n, r);
}
await br.close();
