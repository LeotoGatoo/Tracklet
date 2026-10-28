# Сборка Tracklet.exe: python -m PyInstaller packaging/tracklet.spec
# Результат — папка dist/Tracklet с программой, которой не нужен установленный Python.
from pathlib import Path

from PIL import Image, ImageDraw
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
BUILD = ROOT / "build"
BUILD.mkdir(exist_ok=True)

# значок программы рисуется так же, как значок в трее и у расширения
icon_path = BUILD / "tracklet.ico"
image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((12, 12, 244, 244), radius=60, fill="#3b6fe0")
draw.ellipse((80, 80, 176, 176), outline="white", width=24)
image.save(icon_path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

# приложение для телефона раздаётся компьютером по QR-коду, поэтому входит в установщик
apk = ROOT / "android" / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"
if not apk.exists():
    raise SystemExit("нет release-сборки APK — сначала соберите android (gradlew assembleRelease)")
apk_dir = BUILD / "apk"
apk_dir.mkdir(exist_ok=True)
(apk_dir / "tracklet.apk").write_bytes(apk.read_bytes())

a = Analysis(
    [str(ROOT / "Tracklet.pyw")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "tracklet" / "schema.sql"), "tracklet"),
        (str(ROOT / "tracklet" / "web"), "tracklet/web"),
        (str(apk_dir / "tracklet.apk"), "tracklet/apk"),
    ],
    # uvicorn и pystray выбирают свои модули во время работы, сборщик их сам не находит
    hiddenimports=collect_submodules("uvicorn") + ["pystray._win32"],
    # numpy Pillow подключает только по желанию — без него сборка меньше на 26 МБ
    excludes=["pytest", "httpx", "numpy"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Tracklet",
    console=False,
    icon=str(icon_path),
)
coll = COLLECT(exe, a.binaries, a.datas, name="Tracklet")
