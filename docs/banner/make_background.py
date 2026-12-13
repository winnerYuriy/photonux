"""Генерація космічного фону для банера Photonux (NumPy + Pillow)."""
import sys
import numpy as np
from PIL import Image, ImageFilter

W, H = 1672, 941
PAL = np.array([[0x5b,0x8d,0xef],[0x4f,0xc3,0xf7],[0x66,0xd9,0xa6],
                [0xf5,0xd7,0x6e],[0xf5,0x9e,0x5b],[0xe8,0x60,0x7a]], float)/255

def blur(a, sigma):
    """Гаусове розмиття: малі радіуси — зсувами, великі — через FFT із відступами."""
    a = a.astype(np.float32)
    if sigma <= 8:
        r = int(sigma*3)+1
        k = np.exp(-0.5*(np.arange(-r, r+1)/sigma)**2); k /= k.sum()
        for ax in (0, 1):
            p = np.pad(a, [(r, r) if i == ax else (0, 0) for i in range(2)])
            n = a.shape[ax]
            a = sum(k[i]*np.take(p, range(i, i+n), axis=ax) for i in range(len(k)))
        return a.astype(np.float32)
    pad = int(sigma*3)
    p = np.pad(a, pad, mode="reflect")
    fy = np.fft.fftfreq(p.shape[0])[:, None]; fx = np.fft.rfftfreq(p.shape[1])[None, :]
    k = np.exp(-2*(np.pi*sigma)**2*(fx**2+fy**2))
    return np.fft.irfft2(np.fft.rfft2(p)*k, s=p.shape)[pad:-pad, pad:-pad].astype(np.float32)

def up(a):
    im = Image.fromarray(a.astype(np.float32), mode="F")
    return np.asarray(im.resize((W, H), Image.BICUBIC))

def fbm(rng, base=3, octaves=7, gain=0.55):
    out = np.zeros((H, W), np.float32); amp = 1; tot = 0
    for o in range(octaves):
        s = base * 2**o
        g = rng.random((max(2, int(s*H/W))+1, s+1))
        out += amp*up(g); tot += amp; amp *= gain
    return out/tot

def sample(img, x, y):
    x = np.clip(x, 0, W-1.001); y = np.clip(y, 0, H-1.001)
    x0 = x.astype(int); y0 = y.astype(int); fx = x-x0; fy = y-y0
    a = img[y0, x0]*(1-fx)+img[y0, x0+1]*fx
    b = img[y0+1, x0]*(1-fx)+img[y0+1, x0+1]*fx
    return a*(1-fy)+b*fy

def palette(t):
    """Циклічна палітра з кольорів пелюсток діафрагми."""
    t = (t % 1.0)*len(PAL)
    i = t.astype(int) % len(PAL); f = (t-np.floor(t))[..., None]
    return PAL[i]*(1-f)+PAL[(i+1) % len(PAL)]*f

def make(seed, cx, cy, spread, out, ring=None, spiral=False, ribbons=False, hue_shift=0.0, details=False):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    wx = fbm(rng, 2, 5); wy = fbm(rng, 2, 5)
    dx, dy = xx-cx, yy-cy
    if spiral:  # закручування навколо центру
        r = np.hypot(dx, dy/0.55); ang = np.arctan2(dy/0.55, dx) - r/170
        dx, dy = r*np.cos(ang), r*np.sin(ang)*0.55
    base = fbm(rng, 3, 7)
    n = sample(base, cx+dx+(wx-0.5)*520, cy+dy+(wy-0.5)*520)
    hue = sample(fbm(rng, 2, 4), xx+(wy-0.5)*300, yy+(wx-0.5)*300)
    # маска туманності — зосереджена навколо центру
    d = np.hypot((xx-cx)/spread, (yy-cy)/(spread*0.75))
    mask = np.exp(-d**2)
    dens = np.clip((n-0.44)*3.6, 0, 1)**2.2 * mask
    fil = np.clip(1-np.abs(n-0.55)*9, 0, 1)**2 * mask  # яскраві «нитки»
    col = palette((hue-0.3)*1.3 + d*0.08 + hue_shift)
    sky = np.stack([0.012+0.03*(1-yy/H), 0.02+0.035*(1-yy/H), 0.06+0.06*(1-yy/H)], -1)
    img = sky + col**1.6*dens[..., None]*1.6 + (col*0.75+0.25)*fil[..., None]*0.7
    if ring is not None:  # світне кільце-«затемнення»
        rx, ry, rr = ring
        rd = np.hypot(xx-rx, yy-ry)
        ang = (np.arctan2(yy-ry, xx-rx)/(2*np.pi)+0.5) % 1
        rc = palette(ang)
        glow = np.exp(-((rd-rr)/10)**2)*1.3 + np.exp(-((rd-rr)/55)**2)*0.45 + np.exp(-np.maximum(rd-rr, 0)/260)*0.18*(rd > rr)
        rays = (0.5+0.5*np.cos(ang*2*np.pi*6))**12 * np.exp(-np.maximum(rd-rr, 0)/380)*(rd > rr)*0.35
        img = img*np.where(rd < rr-6, 0.15, 1)[..., None] + rc*(glow+rays)[..., None]
    sparks = []
    if ribbons:  # шовкові світлові хвилі внизу
        for i in range(90):
            t = i/90
            ph = 1.0 + t*1.6; f = 0.0032 + t*0.0006
            y0 = H*0.98 - t*90
            yc = y0 + (90+t*80)*np.sin(xx[0]*f+ph) + 40*np.sin(xx[0]*f*2.1+ph*1.3+t*2) - xx[0]*(0.22+t*0.08)
            wdt = 1.0 + 5*rng.random()**4
            line = np.exp(-((yy-yc[None, :])/wdt)**2)
            fade = np.clip(np.sin(np.pi*xx/W)*1.6, 0, 1)*np.clip(xx/W*2.2-0.15, 0, 1)
            c = palette(xx/W*0.9 + t*0.5 + 0.1)
            img = img + c*(line*fade*(0.10+0.22*rng.random()))[..., None]
            if details:
                px = rng.integers(60, W-20, 5)
                sparks.append((px, yc[px] + rng.normal(0, 10, 5)))
    # бічне затемнення під текст ліворуч
    img *= (0.55+0.45*np.clip(xx/(W*0.55), 0, 1))[..., None] if cx > W/2 else 1
    # зорі
    stars = np.zeros((H, W), np.float32)
    k = 2600; sx = rng.integers(0, W, k); sy = rng.integers(0, H, k)
    stars[sy, sx] = rng.random(k)**3*1.6
    s1 = blur(stars, 0.7)*3
    big = np.zeros_like(stars); k2 = 40
    big[rng.integers(0, H, k2), rng.integers(0, W, k2)] = 1
    halo = blur(big, 1.3)*9 + blur(big, 7)*90
    img += (s1+halo)[..., None]*np.array([0.9, 0.95, 1.0])
    if details:
        # іскри вздовж хвиль
        sp = np.zeros((H, W), np.float32)
        for px, py in sparks:
            py = np.clip(py.astype(int), 0, H-1); sp[py, px] += rng.random(len(px))**2*3
        spc = blur(sp, 1.0)*6 + blur(sp, 5)*25
        img += spc[..., None]*(palette(xx/W*0.9+0.3)*0.6+0.4)
        # боке — м'які кола різних кольорів
        bk = np.zeros((H, W, 3), np.float32)
        for _ in range(26):
            bx, by = rng.random()*W, H*(0.15+0.8*rng.random())
            r = 6+rng.random()**2*26
            disk = np.clip(r-np.hypot(xx-bx, yy-by), 0, 1.5)/1.5
            ring = np.exp(-((np.hypot(xx-bx, yy-by)-r)/1.2)**2)
            bk += palette(np.array(rng.random()))*(disk*0.10+ring*0.10)[..., None]*(bx > W*0.45)
        img += bk
        # яскраві зорі з променями
        for _ in range(7):
            sx, sy = W*(0.45+0.55*rng.random()), rng.random()*H*0.9
            L = 12+rng.random()*30; a = 0.5+rng.random()*0.8
            dx, dy = np.abs(xx-sx), np.abs(yy-sy)
            spike = (np.exp(-dx/L)*np.exp(-(dy/0.9)**2) + np.exp(-dy/L)*np.exp(-(dx/0.9)**2))*a
            spike += np.exp(-(dx**2+dy**2)/8)*a*1.5
            img += spike[..., None]*np.array([0.95, 0.97, 1.0])
    # світіння (bloom)
    rgb = np.clip(img, 0, None)
    bl = np.stack([blur(rgb[..., c], 28) for c in range(3)], -1)
    img = rgb + bl*0.55
    lum = img.mean(-1, keepdims=True)
    img = lum + (img-lum)*1.35  # насиченість
    img = np.clip(img, 0, None)
    img = 1-np.exp(-img*1.15)  # м'яке тонування
    # віньєтка
    v = np.hypot((xx-W/2)/(W*0.75), (yy-H/2)/(H*0.75))
    img *= np.clip(1-v**2*0.55, 0, 1)[..., None]
    Image.fromarray((np.clip(img, 0, 1)**0.95*255).astype(np.uint8)).save(out)

if __name__ == "__main__":
    which = sys.argv[1:] or ["a", "b", "c"]
    if "a" in which: make(7, 1180, 470, 560, "bg-a.png")
    if "b" in which: make(21, 1190, 470, 520, "bg-b.png", ring=(1190, 470, 190))
    if "c" in which: make(5, 1250, 330, 520, "bg-c.png", ribbons=True, hue_shift=0.5)
    if "d" in which: make(5, 1250, 330, 520, "bg-d.png", ribbons=True, hue_shift=0.5, details=True)
