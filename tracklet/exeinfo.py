import sys


# Понятное название программы из описания внутри .exe («Google Chrome» для chrome.exe).
# Описание хранится в ресурсе версии файла; читается функциями из version.dll.
def exe_description(path):
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    version = ctypes.windll.version
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    version.VerQueryValueW.argtypes = [
        ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT),
    ]

    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, data):
        return None

    def query(sub_block):
        value = ctypes.c_void_p()
        length = wintypes.UINT()
        if not version.VerQueryValueW(data, sub_block, ctypes.byref(value), ctypes.byref(length)) or not length.value:
            return None
        return value

    # строки лежат в разделе для каждого языка: берём языки, которые перечислены в самом файле
    languages = []
    translation = query("\\VarFileInfo\\Translation")
    if translation:
        pairs = ctypes.cast(translation, ctypes.POINTER(wintypes.WORD * 2))
        languages.append(f"{pairs[0][0]:04x}{pairs[0][1]:04x}")
    languages += ["040904b0", "040904e4", "041904b0"]  # английский и русский — на случай пустого списка

    for name in ("FileDescription", "ProductName"):
        for lang in languages:
            value = query(f"\\StringFileInfo\\{lang}\\{name}")
            if value:
                text = ctypes.wstring_at(value).strip()
                if text:
                    return text[:100]
    return None
