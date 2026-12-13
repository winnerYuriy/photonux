// Банер варіанта 3: фон + об'ємний логотип-напис у трьох стилях (Chromium через Playwright)
const { chromium } = require('playwright');
const fs = require('fs');
const [,, bg, out, style] = process.argv;
const logo = fs.readFileSync('logo.svg', 'utf8');
const bgData = fs.readFileSync(bg).toString('base64');
const slogan = 'Ретуш фото на Linux у знайомому інтерфейсі';
const RB = '#e8607a,#f59e5b,#f5d76e,#66d9a6,#4fc3f7,#5b8def';
// 4-променева іскра
const spark = (x, y, s, c='#fff') => `<svg class="spark" style="left:${x}px;top:${y}px;width:${s}px;height:${s}px" viewBox="-50 -50 100 100">
<defs><radialGradient id="g${x}"><stop offset="0" stop-color="#fff"/><stop offset=".25" stop-color="${c}" stop-opacity=".8"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></radialGradient></defs>
<circle r="22" fill="url(#g${x})"/><path d="M0-50 L3-3 50 0 3 3 0 50-3 3-50 0-3-3Z" fill="#fff"/></svg>`;
function extrude(n, from, to) {           // шари тіні для об'єму
  const s = []; const p = (a, b, t) => Math.round(a + (b - a) * t);
  const h = x => [1,3,5].map(i => parseInt(x.substr(i,2),16));
  const A = h(from), B = h(to);
  for (let i = 1; i <= n; i++) { const t = i / n; s.push(`${i*0.6}px ${i}px 0 rgb(${p(A[0],B[0],t)},${p(A[1],B[1],t)},${p(A[2],B[2],t)})`); }
  return s.join(',');
}
const styles = {
  chrome: `
   .base{color:#16367a;text-shadow:${extrude(14,'#2a5bc0','#070f2a')},0 24px 40px rgba(0,0,0,.7)}
   .face{background:linear-gradient(180deg,#ffffff 0%,#eef4ff 30%,#b9cff5 48%,#4f7fd6 50%,#86b2f0 62%,#e9f2ff 85%,#ffffff 100%);
         -webkit-background-clip:text;color:transparent;-webkit-text-stroke:1.5px rgba(255,255,255,.85)}
   .glow{color:transparent;text-shadow:0 0 30px rgba(110,170,255,.65),0 0 80px rgba(79,195,247,.35)}`,
  rainbow: `
   .base{color:#2b1046;text-shadow:${extrude(14,'#5b2a7a','#0a0520')},0 24px 40px rgba(0,0,0,.7)}
   .face{background:linear-gradient(90deg,${RB});-webkit-background-clip:text;color:transparent;
         -webkit-text-stroke:2px rgba(255,255,255,.9)}
   .gloss{background:linear-gradient(180deg,rgba(255,255,255,.85) 0%,rgba(255,255,255,.25) 46%,rgba(255,255,255,0) 50%);
         -webkit-background-clip:text;color:transparent}
   .glow{background:linear-gradient(90deg,${RB});-webkit-background-clip:text;color:transparent;filter:blur(26px);opacity:.9}`,
  neon: `
   .base{color:transparent;text-shadow:${extrude(10,'#1a3c8a','#050a1e')}}
   .face{background:linear-gradient(180deg,#ffffff 0%,#fff8e6 40%,#d8f1ff 100%);-webkit-background-clip:text;color:transparent}
   .glow{background:linear-gradient(90deg,${RB});-webkit-background-clip:text;color:transparent;-webkit-text-stroke:10px #fff;filter:blur(10px) saturate(1.8) brightness(1.3);opacity:1}
   .glow2{background:linear-gradient(90deg,${RB});-webkit-background-clip:text;color:transparent;-webkit-text-stroke:24px #fff;filter:blur(40px) saturate(1.6);opacity:.9}
   .edge{color:transparent;-webkit-text-stroke:3px rgba(255,255,255,.0);text-shadow:0 0 6px #fff,0 0 14px rgba(255,255,255,.8)}
   .refl{transform:scaleY(-1);top:auto!important;margin-top:-18px;opacity:.28;
         -webkit-mask-image:linear-gradient(180deg,transparent 45%,#000 100%);
         background:linear-gradient(90deg,${RB});-webkit-background-clip:text;color:transparent;filter:blur(1.5px)}`
};
const layers = { chrome:['glow','base','face'], rainbow:['glow','base','face','gloss'], neon:['glow2','glow','base','edge','face'] }[style];
const html = `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:1672px;height:941px;overflow:hidden;background:#000}
.bg{position:absolute;inset:0;background:url(data:image/png;base64,${bgData})}
.box{position:absolute;left:110px;top:212px;color:#fff}
.row{display:flex;align-items:center;gap:44px}
.logo{position:relative;width:220px;height:220px}
.logo .halo{position:absolute;inset:-60px;border-radius:50%;background:conic-gradient(from 200deg,${RB},#e8607a);filter:blur(60px);opacity:.38}
.logo svg{position:relative;width:100%;height:100%;filter:drop-shadow(0 16px 26px rgba(0,0,0,.75))}
.logo .shine{position:absolute;left:9px;top:9px;width:202px;height:202px;border-radius:34px;
  background:linear-gradient(160deg,rgba(255,255,255,.6) 0%,rgba(255,255,255,.18) 38%,rgba(255,255,255,0) 40%);pointer-events:none}
.title{position:relative;font-family:'Inter Display';font-weight:900;font-size:184px;letter-spacing:-4px;line-height:1.05}
.title span{position:absolute;left:0;top:0;white-space:nowrap}
.title .sizer{position:relative;visibility:hidden}
${styles[style]}
.line{height:4px;width:760px;margin:46px 0 0 6px;border-radius:2px;background:linear-gradient(90deg,${RB});box-shadow:0 0 18px rgba(120,180,255,.7)}
p{font-family:'Inter';font-weight:600;font-size:46px;margin:22px 0 0 4px;color:#f3f7ff;letter-spacing:.4px;
  text-shadow:0 0 18px rgba(80,140,255,.55),0 3px 12px rgba(0,0,0,.9)}
.spark{position:absolute;transform:translate(-50%,-50%);filter:drop-shadow(0 0 10px #fff)}
</style></head><body><div class="bg"></div>
<div class="box"><div class="row"><div class="logo"><div class="halo"></div>${logo}<div class="shine"></div></div>
<div class="title"><span class="sizer">Photonux</span>${layers.map(l=>`<span class="${l}">Photonux</span>`).join('')}
</div></div>
<div class="line"></div><p>${slogan}</p></div>
${style==='chrome'?spark(1015,262,90,'#9fd0ff')+spark(380,236,46,'#ffe6a0'):''}
${style==='rainbow'?spark(1012,258,100,'#ffd36e')+spark(560,445,50,'#9fe0ff'):''}
${style==='neon'?spark(1010,262,110,'#ffd36e')+spark(735,272,60,'#ff9fc0')+spark(470,440,44,'#9fe0ff'):''}
</body></html>`;
fs.writeFileSync('/tmp/b.html', html);
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1672, height: 941 } });
  await p.goto('file:///tmp/b.html'); await p.waitForTimeout(400);
  await p.screenshot({ path: out });
  await b.close();
})();
