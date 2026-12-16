# Опис пакета RPM для Fedora.
# Пакет містить ту саму «самодостатню» теку PyInstaller, що й AppImage
# (Python, Qt, NumPy, Pillow, psd-tools усередині), і кладе її в /opt/photonux.
# Збирати не вручну, а скриптом scripts/build_rpm.sh: він готує теку SOURCES
# (тека програми, іконки, requires.inc) і передає номер версії (pkg_version).

# Тека вже зібрана PyInstaller: нічого не «обрізаємо», не перекомпільовуємо
# й не шукаємо налагоджувальну інформацію — інакше програма може зламатися.
%global debug_package %{nil}
%global _build_id_links none
%global __os_install_post %{nil}
# Стиснення zstd (стандарт Fedora), у кілька потоків
%global _binary_payload w19T.zstdio
# Тека для описів AppStream (у Fedora вже визначена, в інших rpm — ні)
%{!?_metainfodir:%global _metainfodir %{_datadir}/metainfo}

Name:           photonux
Version:        %{pkg_version}
Release:        1
Summary:        Raster image editor for photo retouching
Summary(uk):    Растровий графічний редактор для ретуші фото
# Код Photonux — GPL-3.0 або новіша; вкладені бібліотеки мають власні ліцензії (THIRD_PARTY.md)
License:        GPL-3.0-or-later
URL:            https://github.com/winnerYuriy/photonux
ExclusiveArch:  x86_64

# Автоматичний пошук залежностей вимкнено: він «оголосив» би вкладені
# бібліотеки (Qt, Python…) як надані пакетом і міг би конфліктувати з
# системними. Потрібні системні бібліотеки перелічено в requires.inc
# (створює packaging/rpm/rpm_requires.py з самої теки).
AutoReqProv:    no
%include %{_sourcedir}/requires.inc
# Драйвери OpenGL/EGL Qt завантажує сам під час роботи
Requires:       mesa-libEGL
Requires:       mesa-dri-drivers
Requires:       hicolor-icon-theme
# Для скрипта ескізів .pnx (сама програма має власний Python усередині)
Requires:       /usr/bin/python3

%description
Photonux is a raster image editor for Linux with layers, masks, curves,
levels, adjustment layers, the clone stamp and PSD support.

%description -l uk
Photonux — растровий графічний редактор для Linux: шари, маски, криві,
рівні, коригувальні шари, штамп і підтримка PSD.

%install
S=%{_sourcedir}
mkdir -p %{buildroot}/opt %{buildroot}%{_bindir}
cp -a "$S/photonux" %{buildroot}/opt/photonux
ln -s /opt/photonux/photonux %{buildroot}%{_bindir}/photonux
install -Dm644 "$S/photonux.desktop" %{buildroot}%{_datadir}/applications/photonux.desktop
install -Dm644 "$S/photonux-mime.xml" %{buildroot}%{_datadir}/mime/packages/photonux.xml
%{_libexecdir}/photonux-thumbnailer
%{_datadir}/thumbnailers/photonux.thumbnailer
# Ескізи .pnx у файлових менеджерах (Nautilus, Nemo, Thunar): скрипт лише дістає
# готовий ескіз із файлу, тож йому досить системного python3
install -Dm755 "$S/photonux-thumbnailer" %{buildroot}%{_libexecdir}/photonux-thumbnailer
install -Dm644 "$S/photonux.thumbnailer" %{buildroot}%{_datadir}/thumbnailers/photonux.thumbnailer
install -Dm644 "$S/photonux.metainfo.xml" \
  %{buildroot}%{_metainfodir}/io.github.winneryuriy.photonux.metainfo.xml
install -Dm644 "$S/icons/photonux.svg" \
  %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/photonux.svg
for png in "$S"/icons/*.png; do
  size=$(basename "$png" .png)
  install -Dm644 "$png" %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/photonux.png
done

# Кеш меню, іконок і типів файлів Fedora оновлює сама (тригери rpm),
# тож окремих команд після встановлення не потрібно.

%files
/opt/photonux
%{_bindir}/photonux
%{_datadir}/applications/photonux.desktop
%{_datadir}/mime/packages/photonux.xml
%{_libexecdir}/photonux-thumbnailer
%{_datadir}/thumbnailers/photonux.thumbnailer
%{_metainfodir}/io.github.winneryuriy.photonux.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/photonux.*
