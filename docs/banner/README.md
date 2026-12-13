# Банер для README

`banner.png` (1672×941) — заставка вгорі головного README.

Як перегенерувати:

1. `python3 make_background.py d` — малює космічний фон `bg-d.png` (NumPy + Pillow): туманність, світлові хвилі, іскри, зорі. Кольори взято з пелюсток значка.
2. `node compose.js bg-d.png banner.png rainbow` — накладає значок (`logo.svg`), напис «Photonux» шрифтом Inter (ліцензія SIL OFL) і гасло; знімок робить Chromium через Playwright. Інші стилі напису: `chrome`, `neon`.

Сторонніх зображень немає: усе згенеровано скриптами.
