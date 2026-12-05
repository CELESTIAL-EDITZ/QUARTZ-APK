import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

import quartz

DEFAULT_CODE = """Print: 'Quartz mein swagat hai!'
Input: 'What's your name ?' send to naam
Print: naam

num x = 6
Terminal.log = x

Lt Fruit = ['Mango','Apple','Pear']
Print: Fruit.length
"""


class QuartzApp(App):
    title = "Quartz"

    def build(self):
        Window.clearcolor = (0.07, 0.07, 0.1, 1)
        root = BoxLayout(orientation="vertical", padding=8, spacing=8)

        self.editor = TextInput(
            text=DEFAULT_CODE, font_size="16sp", size_hint=(1, 0.42),
            background_color=(0.12, 0.12, 0.18, 1), foreground_color=(1, 1, 1, 1),
            cursor_color=(0.4, 0.9, 1, 1),
        )
        root.add_widget(self.editor)

        bar = BoxLayout(size_hint=(1, None), height=48, spacing=8)
        run_btn = Button(text="RUN", background_color=(0.1, 0.6, 0.3, 1))
        run_btn.bind(on_release=self.run_code)
        clr_btn = Button(text="CLEAR", background_color=(0.6, 0.2, 0.2, 1))
        clr_btn.bind(on_release=lambda *_: self.clear_output())
        bar.add_widget(run_btn)
        bar.add_widget(clr_btn)
        root.add_widget(bar)

        self.out = Label(
            text="", size_hint_y=None, halign="left", valign="top",
            font_size="15sp", color=(0.6, 1, 0.7, 1), markup=False,
        )
        self.out.bind(width=lambda *_: setattr(self.out, "text_size", (self.out.width, None)))
        self.out.bind(texture_size=lambda *_: setattr(self.out, "height", self.out.texture_size[1]))
        self.scroll = ScrollView(size_hint=(1, 0.45))
        self.scroll.add_widget(self.out)
        root.add_widget(self.scroll)

        self.inp = TextInput(
            multiline=False, size_hint=(1, None), height=44, disabled=True,
            hint_text="Yahan input likho aur Enter dabao",
        )
        self.inp.bind(on_text_validate=self.submit_input)
        root.add_widget(self.inp)

        self._event = threading.Event()
        self._answer = ""
        return root

    # ---- output / input bridges ----
    def clear_output(self):
        self.out.text = ""

    def _append(self, text):
        self.out.text += text
        Clock.schedule_once(lambda dt: setattr(self.scroll, "scroll_y", 0), 0.05)

    def q_write(self, text):
        Clock.schedule_once(lambda dt: self._append(str(text) + "\n"))

    def q_read(self, prompt):
        self._event.clear()

        def ask(dt):
            self._append(str(prompt))
            self.inp.disabled = False
            self.inp.text = ""
            self.inp.focus = True

        Clock.schedule_once(ask)
        self._event.wait()
        return self._answer

    def submit_input(self, instance):
        self._answer = instance.text
        self._append(self._answer + "\n")
        instance.text = ""
        instance.disabled = True
        self._event.set()

    def run_code(self, *_):
        self.clear_output()
        src = self.editor.text
        threading.Thread(
            target=quartz.run, args=(src, self.q_write, self.q_read), daemon=True
        ).start()


if __name__ == "__main__":
    QuartzApp().run()
