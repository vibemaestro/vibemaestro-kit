// node crop.mjs <in.png> <out.png> x y w h [zoom=2] : a crop at zoom with a 10 px ruler grid, through the browser (no image library).
import { readFileSync } from 'node:fs';
import { launch, stop } from './browser.mjs';
const [inp, out, ...nums] = process.argv.slice(2);
const [x, y, w, h, z = 2] = nums.map(Number);
if (!out || nums.length < 4 || [x, y, w, h, z].some((n) => !Number.isFinite(n)) || w <= 0 || h <= 0 || z <= 0)
  stop('usage: node crop.mjs <in.png> <out.png> x y w h [zoom]', 64);
let src;
try {
  src = 'data:image/png;base64,' + readFileSync(inp).toString('base64');
} catch (e) {
  stop(`cannot read ${inp} (${e.code})`, 1);
}
const b = await launch();
const p = await b.newPage({ viewport: { width: Math.ceil(w * z), height: Math.ceil(h * z) } });
await p.setContent(`<body style="margin:0;overflow:hidden"><div style="position:relative;width:${w * z}px;height:${h * z}px;overflow:hidden">
<img src="${src}" style="position:absolute;left:${-x * z}px;top:${-y * z}px;transform-origin:0 0;transform:scale(${z});image-rendering:pixelated">
<div style="position:absolute;inset:0;background-image:linear-gradient(to right,rgba(255,0,0,.12) 1px,transparent 1px),linear-gradient(to bottom,rgba(255,0,0,.12) 1px,transparent 1px);background-size:${10 * z}px ${10 * z}px;background-position:${(-x % 10) * z}px ${(-y % 10) * z}px"></div></div></body>`);
await p.waitForLoadState('load');
const [iw, ih] = await p.evaluate(() => [document.images[0].naturalWidth, document.images[0].naturalHeight]);
if (!iw) stop(`${inp} is not a picture the browser can read`, 1);
if (x < 0 || y < 0 || x + w > iw || y + h > ih) stop(`the box ${x},${y} ${w}x${h} is not inside ${inp} (${iw}x${ih})`, 1);
await p.screenshot({ path: out });
await b.close();
