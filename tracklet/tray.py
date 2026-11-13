import webbrowser

import pystray
from PIL import Image, ImageDraw

from tracklet import autostart

ACTIVE_COLOR = "#3b6fe0"
PAUSED_COLOR = "#8a94a6"


# значок рисуется в коде, чтобы не хранить в проекте файл с картинкой
def make_icon(paused):
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 4, 60, 60), radius=16, fill=PAUSED_COLOR if paused else ACTIVE_COLOR)
    draw.ellipse((20, 20, 44, 44), outline="white", width=6)
    return image


def run_tray(app):
    from tracklet.app import URL

    def open_ui(icon, item):
        webbrowser.open(URL)

    def toggle_pause(icon, item):
        if app.paused.is_set():
            app.paused.clear()
        else:
            app.paused.set()
        paused = app.paused.is_set()
        icon.icon = make_icon(paused)
        icon.title = "Tracklet — пауза" if paused else "Tracklet"

    def toggle_autostart(icon, item):
        if autostart.is_enabled():
            autostart.disable()
        else:
            autostart.enable()

    def quit_app(icon, item):
        app.shutdown()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Открыть Tracklet", open_ui, default=True),
        pystray.MenuItem("Пауза", toggle_pause, checked=lambda item: app.paused.is_set()),
        pystray.MenuItem("Запускать вместе с Windows", toggle_autostart, checked=lambda item: autostart.is_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Выход", quit_app),
    )

    def setup(icon):
        icon.visible = True
        # с этого момента уведомления о целях показываются как системные уведомления Windows
        app.notifier.icon = icon

    icon = pystray.Icon("tracklet", make_icon(False), "Tracklet", menu)
    icon.run(setup=setup)
