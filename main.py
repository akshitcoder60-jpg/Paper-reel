"""Paper Reel UI (Kivy): the same file runs on Windows, Linux, macOS and Android."""
import json, os, random, subprocess, threading, time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, InstructionGroup, Rectangle, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.popup import Popup
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.slider import Slider
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex as hexc, platform

import brain
import device
import engine
import service

TITLE = os.path.join(engine.HERE, "fonts", "Caveat.ttf")
BODY = os.path.join(engine.HERE, "fonts", "PatrickHand-Regular.ttf")
NAVY, CREAM, CORAL, SUN, CARD = "#14213D", "#FFFDF7", "#FF6B6B", "#FFD166", "#2B3F6B"


def paint(widget, color, radius=18):
    """Rounded card with a soft drop shadow behind any widget."""
    group = InstructionGroup()     # inserted first, so the widget's own drawing is untouched
    shadow = RoundedRectangle(radius=[dp(radius)])
    fill = Color(*hexc(color))
    rect = RoundedRectangle(radius=[dp(radius)])
    for item in (Color(0, 0, 0, .28), shadow, fill, rect):
        group.add(item)
    widget.canvas.before.insert(0, group)
    if type(widget) in (Button, Spinner):          # press feedback
        widget.bind(state=lambda w, state: setattr(w, "opacity", .65 if state == "down" else 1))

    def move(*_):
        rect.pos, rect.size, shadow.size = widget.pos, widget.size, widget.size
        shadow.pos = widget.x, widget.y - dp(4)

    widget.bind(pos=move, size=move)
    return fill


def text(value, size, height, color=CREAM, font=BODY):
    w = Label(text=value, font_name=font, font_size=sp(size), color=hexc(color),
              size_hint_y=None, height=dp(height), halign="center", valign="middle")
    w.bind(size=lambda i, s: setattr(i, "text_size", s))
    return w


def chip(value, on=False, group=None, on_color=SUN, size=19):
    w = ToggleButton(text=value, state="down" if on else "normal", group=group,
                     allow_no_selection=group is None, font_name=BODY, font_size=sp(size),
                     background_normal="", background_down="", background_color=(0, 0, 0, 0))
    fill = paint(w, on_color if on else CARD, 14)

    def restyle(*_):
        fill.rgba = hexc(on_color if w.state == "down" else CARD)
        w.color = hexc(NAVY if w.state == "down" else CREAM)

    w.bind(state=restyle)
    restyle()
    return w


class Bar(Widget):
    value = 0

    def __init__(self, **kw):
        super().__init__(**kw)
        paint(self, CARD, 8)
        with self.canvas:
            Color(*hexc(SUN))
            self.done = RoundedRectangle(radius=[dp(8)])
        self.bind(pos=self.draw, size=self.draw)

    def set(self, value):
        self.value = value
        self.draw()

    def draw(self, *_):
        self.done.pos = self.pos
        self.done.size = (self.width * self.value, self.height)


class Desk(ScrollView):
    """Night-sky gradient sprinkled with dots."""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.sky = Texture.create(size=(1, 2), colorfmt="rgb")
        self.sky.blit_buffer(bytes([14, 22, 46, 40, 64, 108]), colorfmt="rgb", bufferfmt="ubyte")
        self.backdrop = InstructionGroup()
        self.canvas.before.insert(0, self.backdrop)
        self.bind(size=self.draw, pos=self.draw)

    def draw(self, *_):
        rng = random.Random(7)
        self.backdrop.clear()
        self.backdrop.add(Color(1, 1, 1, 1))
        self.backdrop.add(Rectangle(pos=self.pos, size=self.size, texture=self.sky))
        self.backdrop.add(Color(1, .82, .4, .35))
        for _ in range(60):
            d = dp(rng.uniform(2, 5))
            self.backdrop.add(Ellipse(pos=(rng.random() * self.width, rng.random() * self.height),
                                      size=(d, d)))


class PaperReel(App):
    icon = os.path.join(engine.HERE, "assets", "icon.png")
    title = "Paper Reel"

    def build(self):
        self.worker, self.files = None, []

        def column(**kw):
            box = BoxLayout(orientation="vertical", size_hint_y=None, **kw)
            box.bind(width=lambda w, width: setattr(      # stays centred on wide windows
                w, "padding", [max(dp(20), (width - dp(1100 if width >= dp(840) else 580)) / 2), dp(14)]))
            return box

        page = column(spacing=dp(10))
        page.bind(minimum_height=page.setter("height"))
        footer = column(spacing=dp(8), height=dp(170))
        paint(footer, "#0E162E", 0)

        def row(*widgets, height=46):
            box = BoxLayout(spacing=dp(6), size_hint_y=None, height=dp(height))
            for w in widgets:
                box.add_widget(w)
            page.add_widget(box)

        def heading(value):
            w = text(value, 30, 44, SUN, TITLE)
            w.halign = "left"
            page.add_widget(w)

        def button(label):
            w = Button(text=label, font_name=BODY, font_size=sp(19), background_normal="",
                       background_down="", background_color=(0, 0, 0, 0))
            paint(w, CARD, 14)
            return w

        page.add_widget(text("Paper Reel", 56, 66, SUN, TITLE))
        page.add_widget(text("Turn any question into a handwritten film", 18, 22))

        outer = page
        body = BoxLayout(orientation="vertical", spacing=dp(24), size_hint_y=None)
        body.bind(minimum_height=body.setter("height"))
        left, right = (BoxLayout(orientation="vertical", spacing=dp(10), size_hint_y=None,
                                 pos_hint={"top": 1}) for _ in range(2))
        for side in (left, right):
            side.bind(minimum_height=side.setter("height"))
            body.add_widget(side)
        outer.add_widget(body)
        page = left          # the helpers above now fill the left column

        heading("What should I explain?")
        self.topics = TextInput(hint_text="e.g. Explain market segmentation\nEach new line makes another video",
                                font_name=BODY, font_size=sp(21), foreground_color=hexc(NAVY),
                                cursor_color=hexc(CORAL), background_normal="", background_active="",
                                background_color=(0, 0, 0, 0), padding=[dp(16)] * 4,
                                size_hint_y=None, height=dp(112))
        paint(self.topics, CREAM)
        page.add_widget(self.topics)
        self.attach, clear = button("Attach files"), button("Clear files")
        self.attach.bind(on_release=self.pick)
        clear.bind(on_release=self.clear_files)
        self.nonstop = chip("Non-stop")
        row(self.attach, clear, self.nonstop)
        Window.bind(on_drop_file=lambda w, path, *a: self.add_files([path.decode()]))
        model = brain.find_model()
        page.add_widget(text(f"Free local AI ready: {model}" if model else
                             "No local AI found. Using Wikipedia or your files.", 16, 24, SUN))

        heading("How long?")
        presets = {n: chip(f"{n} min", n == 5) for n in (2, 5, 10, 20, 60)}
        row(*presets.values())
        self.slider = Slider(min=2, max=200, step=1, value=5, size_hint_y=None, height=dp(40),
                             cursor_image=os.path.join(engine.HERE, "assets", "knob.png"),
                             cursor_size=(dp(30), dp(30)), background_width=0,
                             background_horizontal=os.path.join(engine.HERE, "assets", "clear.png"),
                             value_track=True, value_track_color=hexc(CORAL), value_track_width=dp(4))
        track = InstructionGroup()
        line = RoundedRectangle(radius=[dp(3)])
        track.add(Color(*hexc(CARD)))
        track.add(line)
        self.slider.canvas.before.insert(0, track)

        def lay_track(w, *_):
            line.pos = w.x + w.padding, w.center_y - dp(4)
            line.size = w.width - 2 * w.padding, dp(8)

        self.slider.bind(pos=lay_track, size=lay_track)
        page.add_widget(self.slider)
        length = text("5 minute video", 20, 26)
        page.add_widget(length)

        def sync(*_):
            minutes = int(self.slider.value)
            length.text = f"{minutes} minute video"
            for n, c in presets.items():
                c.state = "down" if n == minutes else "normal"

        def choose(n):
            self.slider.value = n
            sync()

        self.slider.bind(value=sync)
        for n, c in presets.items():
            c.bind(on_release=lambda _, n=n: choose(n))

        page.add_widget(text(f"Tuned for this device: {device.RAM:.0f} GB RAM, {device.CORES}-core processor",
                             15, 22))

        page = right
        heading("Pick a style")
        self.themes = [chip(n, n == "Auto mix", "theme", size=16) for n in ["Auto mix", *engine.THEMES]]
        row(*self.themes)
        frame = BoxLayout(padding=dp(8), size_hint_y=None)
        frame.bind(width=lambda w, width: setattr(w, "height", (width - dp(16)) * 9 / 16 + dp(16)))
        paint(frame, CREAM)
        self.preview = Image(fit_mode="contain")
        frame.add_widget(self.preview)
        page.add_widget(frame)
        for c in self.themes:
            c.bind(on_release=self.draw_preview)
        self.voice, self.music = chip("Narration", True), chip("Music", True)
        self.quality = Spinner(text=device.QUALITY, values=list(engine.SIZES), font_name=BODY,
                               font_size=sp(20), background_normal="", background_color=(0, 0, 0, 0))
        paint(self.quality, CARD, 14)
        row(self.voice, self.music, self.quality)
        if platform != "android":
            play, opener = button("Play latest"), button("Open folder")
            play.bind(on_release=self.play_latest)
            opener.bind(on_release=self.open_folder)
            row(play, opener)

        self.button = Button(text="Make video", font_name=TITLE, font_size=sp(38),
                             background_normal="", background_down="",
                             background_color=(0, 0, 0, 0), size_hint_y=None, height=dp(64))
        self.button_fill = paint(self.button, CORAL, 32)
        self.button.bind(on_release=self.toggle)
        self.bar = Bar(size_hint_y=None, height=dp(10))
        self.status = text("Ready when you are.", 17, 48)
        for w in (self.button, self.bar, self.status):
            footer.add_widget(w)

        desk = Desk(bar_width=dp(5))
        desk.add_widget(outer)
        root = BoxLayout(orientation="vertical")
        root.add_widget(desk)
        root.add_widget(footer)

        def adapt(_, width):      # two columns when wide, one when narrow or upright
            body.orientation = "horizontal" if width >= dp(840) else "vertical"

        root.bind(width=adapt)
        Window.softinput_mode = "below_target"    # keyboard never hides the question
        if platform != "android":
            k = dp(1) if platform == "win" else 1
            screen_w, screen_h = device.screen()
            width = 1040 if screen_w >= 1060 * k else 500
            Window.size = int(width * k), int(min(740 * k, screen_h - 90))
            if self.read().get("state") == "running":    # left over from a closed window
                os.remove(os.path.join(self.user_data_dir, "status.json"))
        Clock.schedule_interval(self.poll, 1)
        self.draw_preview()
        return root

    def launch(self, target):
        if platform == "win":
            os.startfile(target)
        else:
            subprocess.Popen(["open" if platform == "macosx" else "xdg-open", target])

    def open_folder(self, *_):
        path = self.read().get("path")
        self.launch(os.path.dirname(path) if path else self.user_data_dir)

    def play_latest(self, *_):
        path = self.read().get("path")
        if path and os.path.exists(path):
            self.launch(path)
        else:
            self.status.text = "No video yet. Make one first."

    def pick(self, *_):
        if platform == "android":
            from androidstorage4kivy import Chooser
            self.chooser = Chooser(self.chosen)
            self.chooser.choose_content("*/*", multiple=True)
            return
        browser = FileChooserListView(path=os.path.expanduser("~"), multiselect=True,
                                      filters=["*" + t for t in brain.TYPES])
        add = Button(text="Add selected files", size_hint_y=None, height=dp(48))
        box = BoxLayout(orientation="vertical")
        box.add_widget(browser)
        box.add_widget(add)
        popup = Popup(title="Choose files (you can also drag them onto the app)", content=box)
        add.bind(on_release=lambda _: (self.add_files(browser.selection), popup.dismiss()))
        popup.open()

    def chosen(self, uris):
        from androidstorage4kivy import SharedStorage
        paths = [SharedStorage().copy_from_shared(u) for u in uris]
        Clock.schedule_once(lambda _: self.add_files(paths))

    def add_files(self, paths):
        self.files += [p for p in paths
                       if p and p.lower().endswith(brain.TYPES) and p not in self.files]
        if self.files:
            self.status.text = "Attached: " + ", ".join(map(os.path.basename, self.files))[:90]
        self.attach.text = f"{len(self.files)} attached" if self.files else "Attach files"

    def clear_files(self, *_):
        self.files = []
        self.add_files([])

    def draw_preview(self, *_):
        theme = next(c.text for c in self.themes if c.state == "down")
        sample = dict(title="Market segmentation", photo=None, source="Style preview",
                      points=["Geographic", "Demographic", "Psychographic", "Behavioral"],
                      text="Splitting one big market into smaller groups of people "
                           "who share needs, so each group gets a better offer.")
        path = os.path.join(self.user_data_dir, "preview.png")
        engine.render(sample, TITLE, (1280, 720), theme)[1].save(path)
        self.preview.source = path
        self.preview.reload()

    def on_start(self):
        if platform == "android":
            from android.permissions import request_permissions
            request_permissions(["android.permission.POST_NOTIFICATIONS"])

    def read(self):
        try:
            with open(os.path.join(self.user_data_dir, "status.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def toggle(self, *_):
        folder = self.user_data_dir
        flag = os.path.join(folder, "stop")
        status = self.read()
        alive = platform == "android" or (self.worker and self.worker.is_alive())
        if status.get("state") == "running" and alive:
            open(flag, "w").close()
            if time.time() - status["time"] > 600:    # the service has died
                service.save_status(folder, state="stopped", f=0, m="Stopped.")
            return
        if not self.topics.text.strip() and not self.files:
            self.status.text = "Type a question or attach a file first."
            return
        self.started = time.time()
        if os.path.exists(flag):
            os.remove(flag)
        args = dict(folder=folder, topics=self.topics.text, minutes=int(self.slider.value),
                    quality=self.quality.text, voice=self.voice.state == "down",
                    music=self.music.state == "down", files=self.files,
                    nonstop=self.nonstop.state == "down",
                    theme=next(c.text for c in self.themes if c.state == "down"))
        service.save_status(folder, state="running", f=0, m="Starting...")
        if platform == "android":
            from jnius import autoclass
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            # Matches package.domain and package.name in buildozer.spec
            autoclass("org.example.paperreel.ServiceRenderer").start(activity, json.dumps(args))
        else:
            self.worker = threading.Thread(target=service.job, kwargs=args, daemon=True)
            self.worker.start()

    def copy_videos(self, videos):
        """Copies each finished video to the phone's Movies folder once."""
        log = os.path.join(self.user_data_dir, "copied.json")
        copied = []
        if os.path.exists(log):
            with open(log) as f:
                copied = json.load(f)
        new = [v for v in videos if v not in copied]
        if not new:
            return
        from androidstorage4kivy import SharedStorage
        for video in new:
            if SharedStorage().copy_to_shared(video):
                copied.append(video)
        with open(log, "w") as f:
            json.dump(copied, f)

    def poll(self, *_):
        status = self.read()
        if not status:
            return
        if platform == "android":
            self.copy_videos(status.get("videos", []))
        running = status["state"] == "running"
        self.button.text = "Stop" if running else "Make video"
        self.button_fill.rgba = hexc("#8C2F4B" if running else CORAL)
        self.status.text = f"{int(status['f'] * 100)}%  {status['m']}" if running else status["m"]
        self.bar.set(status["f"])
        if running and getattr(self, "started", None):
            minutes, seconds = divmod(int(time.time() - self.started), 60)
            self.status.text += f"  ({minutes}:{seconds:02} elapsed)"


if __name__ == "__main__":
    PaperReel().run()
