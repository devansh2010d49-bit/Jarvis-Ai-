# client/main.py
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.core.window import Window
from kivy.clock import Clock
from kivy.utils import platform as kivy_platform

import threading, webbrowser, time
import pyttsx3

import jarvis_client as server_client

# detect android
IS_ANDROID = (kivy_platform == "android")

# Desktop TTS
tts = pyttsx3.init()
tts.setProperty("rate", 150)

def speak_desktop(text):
    try:
        tts.say(text)
        tts.runAndWait()
    except Exception as e:
        print("TTS error:", e)

# Android-specific imports (wrapped)
if IS_ANDROID:
    try:
        from jnius import autoclass, cast
        PythonActivity = autoclass('org.kivy.android.PythonActivity')
        Intent = autoclass('android.content.Intent')
        Uri = autoclass('android.net.Uri')
        PackageManager = autoclass('android.content.pm.PackageManager')
        AndroidString = autoclass('java.lang.String')
        _PYJNIUS_OK = True
    except Exception as e:
        print("pyjnius import failed:", e)
        _PYJNIUS_OK = False
else:
    _PYJNIUS_OK = False

# map friendly app names to package names and web urls
APPS = {
    "youtube": {"package": "com.google.android.youtube", "url": "https://www.youtube.com"},
    "facebook": {"package": "com.facebook.katana", "url": "https://www.facebook.com"},
    "instagram": {"package": "com.instagram.android", "url": "https://www.instagram.com"},
    "telegram": {"package": "org.telegram.messenger", "url": "https://web.telegram.org"},
    "whatsapp": {"package": "com.whatsapp", "url": "https://web.whatsapp.com"},
    "twitter": {"package": "com.twitter.android", "url": "https://twitter.com"},
    "x": {"package": "com.twitter.android", "url": "https://twitter.com"},
    "tiktok": {"package": "com.zhiliaoapp.musically", "url": "https://www.tiktok.com"},
    "maps": {"package": "com.google.android.apps.maps", "url": "https://maps.google.com"}
}

def open_app_android_by_package(pkg):
    """Try to launch installed app by package name on Android. Returns True on success."""
    try:
        pm = PythonActivity.mActivity.getPackageManager()
        intent = pm.getLaunchIntentForPackage(pkg)
        if intent:
            PythonActivity.mActivity.startActivity(intent)
            return True
    except Exception as e:
        print("open_app_android error:", e)
    return False

def open_url_android(url):
    """Open URL using Android intent chooser (will open in browser or app)."""
    try:
        intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        PythonActivity.mActivity.startActivity(intent)
        return True
    except Exception as e:
        print("open_url_android error:", e)
        return False

def open_app_or_url(name, search_query=None):
    """
    Open app by name. If on Android, try to open app package;
    if search_query provided for youtube, open youtube search in app or browser.
    On desktop fallback to webbrowser.open.
    """
    key = name.lower()
    if key not in APPS:
        return False, f"No mapping for {name}"
    pkg = APPS[key].get("package")
    url = APPS[key].get("url")
    if IS_ANDROID and _PYJNIUS_OK and pkg:
        # special case: youtube search
        if key == "youtube" and search_query:
            search_url = f"https://www.youtube.com/results?search_query={quote_plus(search_query)}"
            ok = open_url_android(search_url)
            return ok, f"Searching YouTube for '{search_query}'"
        ok = open_app_android_by_package(pkg)
        if ok:
            return True, f"Opening {name} app"
        else:
            # fallback open web
            try:
                open_url_android(url)
                return True, f"{name} app not found; opened web."
            except:
                return False, f"Failed to open {name}"
    else:
        # Desktop or fallback: open web URL and maybe search
        try:
            if key == "youtube" and search_query:
                import urllib.parse
                q = urllib.parse.quote_plus(search_query)
                webbrowser.open(f"https://www.youtube.com/results?search_query={q}")
                return True, f"Searching YouTube for '{search_query}' in browser"
            webbrowser.open(url)
            return True, f"Opening {name} in browser"
        except Exception as e:
            return False, f"Error opening {name}: {e}"

# parse multi commands like "open youtube and search techno gamers gta v and open facebook"
def parse_and_execute_multi_command(text, speak_fn=None):
    text = text.replace(",", " and ")
    parts = [p.strip() for p in text.split(" and ") if p.strip()]
    responses = []
    for part in parts:
        low = part.lower()
        # youtube with search
        if ("youtube" in low or "yt" in low) and ("search" in low or "play" in low):
            # find the search query portion
            # look for "search <query> (on youtube)?"
            q = part
            if "search" in low:
                q = part.split("search",1)[1].strip()
            elif "play" in low:
                q = part.split("play",1)[1].strip()
            # remove "on youtube" if present
            q = q.replace("on youtube","").strip()
            ok,msg = open_app_or_url("youtube", search_query=q)
            responses.append(msg)
            if speak_fn: speak_fn(msg)
            time.sleep(0.6)
            continue

        # generic open app
        if low.startswith("open "):
            name = low.split("open ",1)[1].strip().split()[0]  # first token after open
            # sometimes "open instagram app" -> remove trailing words
            for app_name in APPS.keys():
                if app_name in low:
                    ok,msg = open_app_or_url(app_name)
                    responses.append(msg)
                    if speak_fn: speak_fn(msg)
                    time.sleep(0.6)
                    break
            else:
                responses.append(f"App not recognized in '{part}'")
                if speak_fn: speak_fn(responses[-1])
            continue

        # fallback: send to server for AI handling
        try:
            ai_resp = server_client.ask(part)
            reply = ai_resp.get("reply", str(ai_resp))
        except Exception as e:
            reply = f"Server error: {e}"
        responses.append(reply)
        if speak_fn: speak_fn(reply)
        time.sleep(0.6)
    return responses

# Kivy UI
Window.size = (420, 760)

class JarvisClientUI(BoxLayout):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.orientation = "vertical"; self.padding = 10; self.spacing = 8
        self.header = Label(text="Jarvis Client — type or speak (multi-command supported)", size_hint=(1,0.18))
        self.add_widget(self.header)
        self.input = TextInput(hint_text="Type command here (e.g. open Youtube and search techno gamers gta v and open Facebook)", size_hint=(1,0.12), multiline=False)
        self.add_widget(self.input)
        row = BoxLayout(size_hint=(1,0.12), spacing=6)
        ask_btn = Button(text="Ask", on_press=self.on_ask)
        multi_btn = Button(text="Multi-Action", on_press=self.on_multi)
        row.add_widget(ask_btn); row.add_widget(multi_btn)
        self.add_widget(row)
        quick = BoxLayout(size_hint=(1,0.12), spacing=6)
        weather_btn = Button(text="Weather", on_press=self.on_weather)
        news_btn = Button(text="News", on_press=self.on_news)
        notes_btn = Button(text="Notes", on_press=self.on_notes)
        quick.add_widget(weather_btn); quick.add_widget(news_btn); quick.add_widget(notes_btn)
        self.add_widget(quick)
        self.output = Label(text="Result area", size_hint=(1,0.46))
        self.add_widget(self.output)

    def set_output(self, text):
        Clock.schedule_once(lambda dt: setattr(self.output, "text", text), 0)

    def on_ask(self, instance):
        txt = self.input.text.strip()
        if not txt:
            self.set_output("Please type something.")
            return
        self.set_output("Asking server...")
        threading.Thread(target=self._ask_thread, args=(txt,), daemon=True).start()

    def _ask_thread(self, txt):
        # if command contains open/instagram/facebook/etc, handle locally first
        local_keywords = ["open ", "youtube", "facebook", "instagram", "telegram", "whatsapp", "twitter", "x"]
        if any(k in txt.lower() for k in local_keywords):
            responses = parse_and_execute_multi_command(txt, speak_fn=self.speak)
            out = "\n".join(responses)
            self.set_output(out)
            return
        # else call server AI
        r = server_client.ask(txt)
        reply = r.get("reply") if isinstance(r, dict) else str(r)
        self.set_output(reply)
        self.speak(reply)

    def on_multi(self, instance):
        txt = self.input.text.strip()
        if not txt:
            self.set_output("Type multi commands, e.g. open youtube and search techno gamers and open facebook")
            return
        self.set_output("Executing multi-action...")
        threading.Thread(target=self._multi_thread, args=(txt,), daemon=True).start()

    def _multi_thread(self, txt):
        res = parse_and_execute_multi_command(txt, speak_fn=self.speak)
        self.set_output("\n".join(res))

    def on_weather(self, instance):
        self.set_output("Fetching weather...")
        threading.Thread(target=self._weather_thread, daemon=True).start()
    def _weather_thread(self):
        r = server_client.weather()
        out = r.get("weather") if isinstance(r, dict) else str(r)
        self.set_output(out)
        self.speak(out)

    def on_news(self, instance):
        self.set_output("Fetching news...")
        threading.Thread(target=self._news_thread, daemon=True).start()
    def _news_thread(self):
        r = server_client.news()
        heads = r.get("headlines") if isinstance(r, dict) else r
        out = "\n".join(heads[:5]) if isinstance(heads, list) else str(heads)
        self.set_output(out)
        if isinstance(heads, list) and heads:
            self.speak("Top headline: " + heads[0])
        else:
            self.speak("News fetched.")

    def on_notes(self, instance):
        self.set_output("Getting notes...")
        threading.Thread(target=self._notes_thread, daemon=True).start()
    def _notes_thread(self):
        r = server_client.notes_get()
        notes = r.get("notes") if isinstance(r, dict) else []
        out = "\n".join([n["text"] for n in notes[-10:]]) if isinstance(notes, list) else str(notes)
        self.set_output(out or "No notes")
        self.speak("Notes loaded.")

    def speak(self, text):
        if IS_ANDROID:
            # try plyer tts if available
            try:
                from plyer import tts
                tts.speak(text)
                return
            except Exception:
                pass
        # fallback desktop tts
        speak_desktop(text)

class JarvisApp(App):
    def build(self):
        return JarvisClientUI()

if __name__ == "__main__":
    JarvisApp().run()