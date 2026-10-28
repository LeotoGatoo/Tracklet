import sys
import winreg
from pathlib import Path

# Программы из этого раздела реестра Windows запускает при входе пользователя.
# Раздел пользовательский (HKEY_CURRENT_USER), права администратора не нужны.
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Tracklet"
LAUNCHER = Path(__file__).resolve().parent.parent / "Tracklet.pyw"


def command():
    # установленная программа запускает сама себя
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    # из исходников — через pythonw.exe: тот же Python, но без окна консоли
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pythonw}" "{LAUNCHER}"'


def is_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except FileNotFoundError:
        return False


def enable():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())


def disable():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass
