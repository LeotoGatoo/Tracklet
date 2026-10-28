import io
import sys

from PIL import Image

ICON_SIZE = 64
MAX_INPUT = 256 * 1024


# Любая присланная картинка (с телефона, из браузера) перерисовывается заново в PNG 64×64.
# Так в базу попадает только чистое изображение, а не произвольные данные из запроса.
def normalize(data):
    if not data or len(data) > MAX_INPUT:
        raise ValueError("bad icon size")
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as e:
        raise ValueError("not an image") from e
    image = image.convert("RGBA")
    image.thumbnail((ICON_SIZE, ICON_SIZE), Image.LANCZOS)
    canvas = Image.new("RGBA", (ICON_SIZE, ICON_SIZE), (0, 0, 0, 0))
    canvas.paste(image, ((ICON_SIZE - image.width) // 2, (ICON_SIZE - image.height) // 2))
    out = io.BytesIO()
    canvas.save(out, "PNG", optimize=True)
    return out.getvalue()


# Значок программы Windows достаётся прямо из .exe: PrivateExtractIconsW даёт значок нужного размера,
# DrawIconEx рисует его в 32-битное изображение в памяти, откуда берутся пиксели вместе с прозрачностью.
def exe_icon(path, size=48):
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
        ]

    user32.PrivateExtractIconsW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(wintypes.HICON), ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
    ]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    # без явных типов ctypes передаёт дескрипторы как 32-битные числа, а на 64-битной Windows они длиннее
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DrawIconEx.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.HICON, ctypes.c_int, ctypes.c_int,
        wintypes.UINT, wintypes.HBRUSH, wintypes.UINT,
    ]

    hicon = wintypes.HICON()
    if user32.PrivateExtractIconsW(path, 0, size, size, ctypes.byref(hicon), None, 1, 0) != 1 or not hicon:
        return None

    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    dc = gdi32.CreateCompatibleDC(None)
    bitmap = gdi32.CreateDIBSection(dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    try:
        old = gdi32.SelectObject(dc, bitmap)
        user32.DrawIconEx(dc, 0, 0, hicon, size, size, 0, None, 3)  # 3 = DI_NORMAL
        gdi32.SelectObject(dc, old)
        data = ctypes.string_at(bits, size * size * 4)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(dc)
        user32.DestroyIcon(hicon)

    image = Image.frombuffer("RGBA", (size, size), data, "raw", "BGRA", 0, 1)
    if image.getextrema()[3][1] == 0:
        # у старых значков нет канала прозрачности — тогда считаем все пиксели видимыми
        image.putalpha(255)
    out = io.BytesIO()
    image.save(out, "PNG")
    return normalize(out.getvalue())
