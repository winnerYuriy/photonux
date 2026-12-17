# Етап «DEB для Debian/Ubuntu/Kali» — детальний план

> Статус: **погоджено 2026-12-17** («Так» — усі поради прийнято). Крок 1 (огляд репозиторію, read-only) виконано — уточнення в розділі «Після кроку 1» наприкінці.

## Мета

Photonux встановлюється на Debian, Ubuntu і Kali однією командою через `apt`, з'являється в меню (KDE, Xfce, GNOME) з нашою іконкою (діафрагма на синьому тлі), JPG/PNG/PSD/`.pnx` відкриваються через «Відкрити за допомогою…», а файли `.pnx` у файловому менеджері мають свою іконку. Видаляється так само просто.

## Як це працюватиме для вас

1. Ви публікуєте випуск на GitHub, як зараз (тег `v0.1.x`).
2. CI збирає, як і раніше, AppImage і RPM, а тепер ще й `photonux_0.1.x-1_amd64.deb`, перевіряє, що DEB ставиться й запускається на чистих Debian, Ubuntu і Kali, і прикріплює всі три файли до випуску.
3. Ви завантажуєте DEB і виконуєте:
   ```
   sudo apt install ./photonux_0.1.x-1_amd64.deb
   ```
   Оновлення: та сама команда з новішим файлом. Видалення: `sudo apt remove photonux`.
4. Photonux з'являється в меню, у пошуку програм і в «Відкрити за допомогою…».

## Що буде зроблено (пропозиція)

1. **Вміст DEB — той самий «самодостатній» Photonux, що в AppImage і RPM** (PyInstaller: Python, PySide6 6.12, NumPy, Pillow, psd-tools усередині). Та сама PyInstaller-тека, що вже збирається для RPM, без повторної збірки. Системні бібліотеки зі списку `packaging/host_libs.py` (XKB, X11/xcb, GLib, GTK, шрифти, OpenGL…) беруться із системи, як і зараз. Чому так — див. питання 1.
2. **Розміщення файлів** — як у RPM:
   - `/opt/photonux/` — сама програма;
   - `/usr/bin/photonux` — команда запуску (посилання);
   - `/usr/share/applications/photonux.desktop` — пункт меню;
   - `/usr/share/icons/hicolor/scalable/apps/photonux.svg` + PNG 16…256 px — іконка;
   - `/usr/share/mime/packages/photonux.xml` — тип файлу `.pnx` з іконкою;
   - `/usr/share/metainfo/io.github.winneryuriy.photonux.metainfo.xml` — опис для KDE Discover / GNOME Software (той самий файл, що в RPM).
3. **Збірка інструментом `dpkg-deb`** — штатний інструмент Debian, уже є на ubuntu-22.04 у CI, нових залежностей не додає. Без скриптів встановлення (postinst): меню, іконки й MIME в Debian оновлюються автоматично «тригерами» системних пакетів.
4. **Залежності DEB**: явний список системних пакетів Debian/Ubuntu за `host_libs.py` (`libxkbcommon-x11-0`, `libgtk-3-0`, `libegl1`, `libfontconfig1`, `libxcb-cursor0` тощо), щоб `apt` сам доставив відсутнє. Там, де в Ubuntu 24.04 і новому Debian пакет перейменовано (суфікс `t64`, напр. `libgtk-3-0t64`), — вказую обидві назви через «або», щоб один DEB ставився всюди.
5. **Файли в репозиторії** (орієнтовно, уточню на кроці 1):
   - `packaging/deb/control.in` — опис пакета (назва, версія, залежності);
   - `scripts/build_deb.sh` — збірка DEB з уже зібраної PyInstaller-теки (локально на Debian/Ubuntu/Kali теж працює);
   - спільні файли (`.desktop`, MIME, metainfo, PNG-іконки) — беру ті самі, що в RPM; якщо зараз вони лежать у `packaging/rpm/`, винесу спільне в одне місце, щоб не було двох копій;
   - `.github/workflows/release.yml` — нові кроки: збірка DEB, перевірка в контейнерах, прикріплення до випуску;
   - тест (pytest) для DEB-метаданих;
   - README — розділ «Встановлення на Debian / Ubuntu / Kali (DEB)»;
   - `docs/stages/STAGE-DEB.md` — цей план; PLAN.md — позначка, що DEB зроблено.
6. **Нічого в коді редактора не змінюється.**

## Як перевіримо

- Тест (pytest): версія в DEB береться з `pyproject.toml`/тегу; `.desktop`, MIME і metainfo проходять перевірку (`desktop-file-validate`, `appstreamcli validate`, якщо є в системі).
- У CI, у чистих контейнерах `debian:12`, `ubuntu:22.04`, `ubuntu:24.04` і `kalilinux/kali-rolling`: `apt install ./photonux_*.deb` проходить без помилок і без ручних залежностей; `photonux --version` показує правильну версію; тестовий запуск без екрана («Photonux smoke test OK»); `dpkg -L photonux` містить іконку, `.desktop`, MIME; `apt remove photonux` прибирає все.
- `lintian` (перевірка якості DEB) — запускаю для інформації; зауваження, які не стосуються самодостатнього пакета в `/opt`, перелічу в PR.
- Я зберу DEB тут, покажу скріншот Photonux, запущеного з установленого DEB у контейнері, і покладу тестовий файл у `/mnt/project-files/builds/test/`.
- Ви ставите DEB на своїй Kali і перевіряєте: пункт у меню з іконкою, «Відкрити за допомогою…», іконку `.pnx`.

## Очікуваний розмір

Як RPM: ~70–80 МБ файл, ~200 МБ після встановлення.

## Не входить

- Власний репозиторій `apt` з автооновленням (див. питання 2).
- Підпис пакета ключем GPG.
- Пакування «за правилами Debian» для офіційних репозиторіїв Debian/Ubuntu (там самодостатні пакети не приймають).
- ARM, 32-біт; Flatpak/Snap.

## Питання й поради

1. **«Самодостатній» DEB чи «рідний»?** Пропоную **самодостатній**, як RPM. У Debian 12 PySide6 немає взагалі, в Ubuntu 24.04 — 6.6, а Photonux закріплений на 6.12; psd-tools у репозиторіях немає. Самодостатній — той самий перевірений код, що в AppImage і RPM. Підходить?
2. **Оновлення.** (а) **поки що вручну** — новий DEB з Releases і `apt install` (пропоную, так само як у RPM); (б) власний репозиторій `apt` на GitHub Pages з автооновленням через `apt upgrade` — можливо, бо репозиторій уже публічний, але потрібен ключ підпису й окремий етап. Обираємо (а)?
3. **Які системи підтримуємо?** Пропоную: **Debian 12+, Ubuntu 22.04+, Kali rolling** (і похідні: Linux Mint 21+, Pop!_OS тощо). Старіші (Debian 11, Ubuntu 20.04) — ні: CI збирає на ubuntu-22.04, тож потрібна така сама або новіша системна бібліотека glibc; це те саме обмеження, що вже діє для AppImage. Так?
4. **Поле «Maintainer»** (обов'язкове в DEB — ім'я й email відповідального). Пропоную `winnerYuriy` з анонімною GitHub-адресою `87927215+winnerYuriy@users.noreply.github.com`, щоб не світити особисту пошту. Або вкажіть, що поставити (якщо в RPM уже є поле Packager — візьму те саме).
5. **AppImage і RPM лишаються**, до випуску прикріплюються всі три файли. Так?
6. **Перша версія з DEB** — наступний випуск після злиття. Гілка `stage-deb`, один PR. Так?

## Наступний крок після погодження плану

**Крок 1 — огляд пакування в репозиторії (read-only):** прочитати `packaging/` (rpm, host_libs.py, photonux.spec), `scripts/build_*.sh`, `.github/workflows/release.yml`, README і тести пакування, щоб уточнити перелік файлів і залежностей. Нічого не змінюю; результат — короткий звіт і уточнений план кроку 2.

## Відповіді користувача

2026-12-17: «Так» — самодостатній DEB; оновлення поки вручну; Debian 12+, Ubuntu 22.04+, Kali rolling; Maintainer — `winnerYuriy <87927215+winnerYuriy@users.noreply.github.com>`; AppImage і RPM лишаються; гілка `stage-deb`, один PR, перша версія з DEB — наступний випуск.

## Після кроку 1 (огляд репозиторію, 2026-12-17)

Що є зараз:
- `scripts/build_bundle.sh` збирає спільну PyInstaller-теку `build/bundle/dist/photonux/`; `build_rpm.sh --reuse` бере її без повторної збірки. DEB зроблю так само: `scripts/build_deb.sh [--reuse]`.
- Спільні файли вже лежать окремо: `packaging/appimage/photonux.desktop`, `photonux-mime.xml`, `packaging/thumbnailer/` (ескізи `.pnx`), `packaging/rpm/photonux.metainfo.xml`, `packaging/rpm/render_icons.py` (PNG-іконки). Переносити їх не потрібно — DEB братиме їх звідти ж, без копій.
- RPM вираховує залежності зі самої теки (`rpm_requires.py`, через `readelf`). Поля Packager у RPM немає.
- `release.yml`: завдання `build` (ubuntu-22.04) → `rpm-fedora` (контейнер fedora:45) → `publish`.

Уточнений перелік змін:
- `packaging/deb/control.in` — шаблон опису пакета (Package, Version, Architecture: amd64, Maintainer, Depends, Section: graphics, Homepage, Description англ.).
- `scripts/build_deb.sh` — розкладає теку й спільні файли так само, як `%install` у RPM (`/opt/photonux`, `/usr/bin`, `/usr/share/…`, `/usr/libexec/photonux-thumbnailer`), рахує залежності й викликає `dpkg-deb --root-owner-group --build` → `dist/photonux_<версія>-1_amd64.deb`.
- **Залежності** — штатним `dpkg-shlibdeps` (той самий підхід, що в RPM: зі самої теки, лише бібліотеки, яких у теці немає) плюс явні `libegl1`, `libgl1-mesa-dri`, `hicolor-icon-theme`, `python3` (для ескізів). Назви пакетів беруться з ubuntu-22.04; на amd64 нові пакети з суфіксом `t64` (Ubuntu 24.04, Debian 13, Kali) оголошують і стару назву, тож один DEB має ставитися всюди — це підтвердить перевірка в контейнерах. Якщо ні — додам «або»-варіанти.
- `tests/test_packaging_deb.py` — шаблон control (версія, Maintainer, Architecture), список файлів у пакеті збігається з RPM, і (якщо є `dpkg-deb`) збірка на заглушках, як у тесті RPM.
- `.github/workflows/release.yml` — крок «Збірка DEB» після RPM; нове завдання `deb-check` з матрицею контейнерів `debian:12`, `ubuntu:22.04`, `ubuntu:24.04`, `kalilinux/kali-rolling`: `apt install ./…deb`, `--version`, smoke test, ярлик/іконки/MIME/metainfo, `apt remove`; `publish` чекає обидві перевірки й прикріплює ще й `.deb`; назва workflow → «Збірка AppImage, RPM і DEB».
- README — розділ «Debian / Ubuntu / Kali (DEB)», посилання вгорі, рядок «Зібрати у себе».
- `packaging/third_party_licenses.py`, `docs/stages/STAGE-DEB.md` — дрібні згадки DEB / цей план.

Код редактора не змінюється.
