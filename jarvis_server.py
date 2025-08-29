# server/jarvis_server.py
import os
import time
import json
import ssl
import smtplib
import threading
import datetime
from email.mime.text import MIMEText
from urllib.parse import quote_plus

from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from calendar_utils import get_calendar_events

import requests, feedparser, wikipedia, pyjokes, pywhatkit, pyautogui

# TTS (server may speak locally)
import pyttsx3
from gtts import gTTS
from playsound import playsound

# Optional Gemini SDK
try:
    import google.generativeai as genai
    _HAS_GEMINI = True
except Exception:
    _HAS_GEMINI = False

# Optional transformers offline
try:
    from transformers import AutoTokenizer, AutoModelForCausalLM, pipeline
    _HAS_TRANSFORMERS = True
except Exception:
    _HAS_TRANSFORMERS = False

# Google calendar libs
try:
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    _HAS_GOOGLE_CAL = True
except Exception:
    _HAS_GOOGLE_CAL = False

# load env
HERE = os.path.dirname(__file__)
load_dotenv(os.path.join(HERE, ".env"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "")
NEWSAPI_API_KEY = os.getenv("NEWSAPI_API_KEY", "")
USE_GOOGLE_CALENDAR = os.getenv("USE_GOOGLE_CALENDAR", "false").lower() == "true"
USE_OFFLINE_BRAIN = os.getenv("USE_OFFLINE_BRAIN", "false").lower() == "true"
OFFLINE_MODEL_NAME = os.getenv("OFFLINE_MODEL_NAME", "EleutherAI/gpt-neo-125M")

JARVIS_NAME = os.getenv("JARVIS_NAME", "Jarvis")
CREATOR_NAME = os.getenv("CREATOR_NAME", "Devansh Mishra")
JARVIS_PERSONALITY = os.getenv("JARVIS_PERSONALITY", "Namaste, main Jarvis hoon. Kaise madad karun?")

SERVER_HOST = os.getenv("SERVER_HOST", "0.0.0.0")
SERVER_PORT = int(os.getenv("SERVER_PORT", "5000"))

MEMORY_FILE = os.path.join(HERE, "memory.json")
if not os.path.exists(MEMORY_FILE):
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump({"notes": [], "reminders": []}, f, ensure_ascii=False, indent=2)

# Configure Gemini if available
_GEMINI_READY = False
if _HAS_GEMINI and GEMINI_API_KEY:
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        _GEMINI_READY = True
    except Exception as e:
        print("Gemini init error:", e)
        _GEMINI_READY = False

# Offline generator
_generator = None
if USE_OFFLINE_BRAIN and _HAS_TRANSFORMERS:
    try:
        tokenizer = AutoTokenizer.from_pretrained(OFFLINE_MODEL_NAME)
        model = AutoModelForCausalLM.from_pretrained(OFFLINE_MODEL_NAME)
        _generator = pipeline("text-generation", model=model, tokenizer=tokenizer)
    except Exception as e:
        print("Offline model load error:", e)
        _generator = None

# TTS engine
_tts = pyttsx3.init()
_tts.setProperty("rate", 150)

def speak_tts(text, lang="hi", use_gtts=False):
    try:
        if use_gtts:
            tmp = os.path.join(HERE, "tmp_tts.mp3")
            gTTS(text=text, lang='hi' if lang.startswith("hi") else 'en').save(tmp)
            playsound(tmp)
            try: os.remove(tmp)
            except: pass
        else:
            _tts.say(text)
            _tts.runAndWait()
    except Exception as e:
        print("TTS error:", e)

# memory helpers
def load_memory():
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_memory(mem):
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(mem, f, ensure_ascii=False, indent=2)

# AI backends
def ask_gemini(prompt):
    if not _GEMINI_READY:
        return "Gemini not configured."
    try:
        # SDK calls differ — try a generic approach:
        try:
            resp = genai.generate_text(model="models/text-bison-001", prompt=prompt)
            if hasattr(resp, "text"):
                return resp.text
            return str(resp)
        except Exception:
            resp = genai.models.generate(model="models/text-bison-001", text=prompt)
            return getattr(resp, "text", str(resp))
    except Exception as e:
        return f"Gemini error: {e}"

def ask_offline(prompt):
    if _generator is None:
        return "Offline model not loaded."
    try:
        out = _generator(prompt, max_length=200, do_sample=True, temperature=0.9)
        return out[0]["generated_text"]
    except Exception as e:
        return f"Offline AI error: {e}"

def ai_respond(prompt):
    if _GEMINI_READY: return ask_gemini(prompt)
    if _generator: return ask_offline(prompt)
    return "No AI backend configured. Add GEMINI_API_KEY or enable offline model."

# Small feature set (weather/news/currency/crypto/wiki/youtube/email/calendar/notes/reminders)
def get_weather(city="Delhi"):
    try:
        if OPENWEATHER_API_KEY:
            url = f"https://api.openweathermap.org/data/2.5/weather?q={quote_plus(city)}&appid={OPENWEATHER_API_KEY}&units=metric"
            r = requests.get(url, timeout=8).json()
            if r.get("cod") != 200: return f"{city} ka weather nahi mila."
            t = r["main"]["temp"]; desc = r["weather"][0]["description"]
            feels = r["main"].get("feels_like")
            return f"{city} ka mausam: {t}°C, {desc}. Feels like {feels}°C."
        else:
            return requests.get(f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=6).text
    except Exception as e:
        return f"Weather error: {e}"

def get_news(limit=5):
    try:
        if NEWSAPI_API_KEY:
            url = f"https://newsapi.org/v2/top-headlines?country=in&apiKey={NEWSAPI_API_KEY}"
            data = requests.get(url).json()
            return [a.get("title") for a in data.get("articles", [])[:limit]]
        else:
            feed = feedparser.parse("https://news.google.com/rss")
            return [entry.title for entry in feed.entries[:limit]]
    except Exception as e:
        return [f"News error: {e}"]

def convert_currency(frm, to, amount=1.0):
    try:
        url = f"https://api.exchangerate.host/convert?from={frm.upper()}&to={to.upper()}&amount={amount}"
        r = requests.get(url).json()
        res = r.get("result")
        return f"{amount} {frm.upper()} = {res} {to.upper()}"
    except Exception as e:
        return f"Currency error: {e}"

def crypto_price(coin="bitcoin", vs="usd"):
    try:
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin}&vs_currencies={vs}"
        r = requests.get(url).json()
        price = r.get(coin, {}).get(vs)
        return f"{coin.title()} price: {price} {vs.upper()}"
    except Exception as e:
        return f"Crypto error: {e}"

def wiki_summary(q):
    try:
        return wikipedia.summary(q, sentences=2)
    except Exception as e:
        return f"Wikipedia error: {e}"

def youtube_search_url(q):
    return f"https://www.youtube.com/results?search_query={quote_plus(q)}"

def generate_image(prompt):
    # Placeholder: adjust to your image API
    if not GEMINI_API_KEY:
        return {"error": "Gemini key missing."}
    try:
        endpoint = "https://generativelanguage.googleapis.com/v1beta/models/gemini-image-alpha:generate"
        headers = {"Authorization": f"Bearer {GEMINI_API_KEY}", "Content-Type":"application/json"}
        payload = {"prompt": prompt}
        r = requests.post(endpoint, headers=headers, json=payload, timeout=30)
        if r.status_code != 200: return {"error": r.text}
        return r.json()
    except Exception as e:
        return {"error": str(e)}

def send_email(to_addr, subject, body):
    if not (GMAIL_ADDRESS and GMAIL_APP_PASSWORD):
        return "Gmail credentials missing."
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject; msg["From"] = GMAIL_ADDRESS; msg["To"] = to_addr
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as s:
            s.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
            s.send_message(msg)
        return "Email sent."
    except Exception as e:
        return f"Email error: {e}"

# Google Calendar
SCOPES = ['https://www.googleapis.com/auth/calendar.readonly']
CREDENTIALS_FILE = os.path.join(HERE, "credentials.json")
TOKEN_FILE = os.path.join(HERE, "token.json")

def get_calendar_events():
    if not USE_GOOGLE_CALENDAR:
        return "Google Calendar disabled in .env"
    if not _HAS_GOOGLE_CAL:
        return "Google calendar libs missing."
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                return "credentials.json not found in server/"
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as t:
            t.write(creds.to_json())
    service = build('calendar', 'v3', credentials=creds)
    now = datetime.datetime.utcnow().isoformat() + 'Z'
    events = service.events().list(calendarId='primary', timeMin=now, maxResults=10, singleEvents=True, orderBy='startTime').execute().get('items', [])
    if not events: return "No upcoming events."
    out = []
    for e in events:
        s = e['start'].get('dateTime', e['start'].get('date'))
        out.append(f"{s} - {e.get('summary','(no title)')}")
    return "\n".join(out)

# Notes & reminders
def add_note(text):
    mem = load_memory()
    mem.setdefault("notes", []).append({"text": text, "time": time.time()})
    save_memory(mem); return "Note saved."

def list_notes():
    mem = load_memory()
    return mem.get("notes", [])[-20:]

def set_reminder_in_minutes(text, minutes):
    mem = load_memory()
    at = time.time() + int(minutes)*60
    mem.setdefault("reminders", []).append({"text": text, "at": at, "done": False})
    save_memory(mem); return f"Reminder set in {minutes} minutes."

def _reminder_loop():
    while True:
        mem = load_memory(); changed = False; now = time.time()
        for r in mem.get("reminders", []):
            if not r.get("done") and now >= r["at"]:
                speak_tts(f"Reminder: {r['text']}", lang="hi", use_gtts=False)
                r["done"] = True; changed = True
        if changed: save_memory(mem)
        time.sleep(5)
threading.Thread(target=_reminder_loop, daemon=True).start()

# Identity / personality
def identity_response(text):
    s = text.lower()
    if "who made you" in s or "tumhe kisne banaya" in s:
        return f"Mujhe banaya hai {CREATOR_NAME} ji ne. Main unka aabhaari hoon."
    if "what is your name" in s or "tumhara naam kya" in s:
        return f"Mera naam {JARVIS_NAME} hai."
    if "introduce yourself" in s or "apna parichay do" in s:
        return JARVIS_PERSONALITY
    if any(w in s for w in ["thank you","thanks","shukriya"]):
        return "Aapka bahut shukriya ji — mujhe aapki madad karke khushi hui."
    if any(w in s for w in ["good morning","suprabhat"]):
        return "Good morning ji 🌅, aapka din shubh ho."
    if any(w in s for w in ["good night","shubh ratri"]):
        return "Good night ji 🌙, shubh sapne."
    return None

# Command router (Hinglish-friendly)
def handle_command(text):
    t = text.strip()
    t_low = t.lower()
    idr = identity_response(t_low)
    if idr: return idr

    if any(w in t_low for w in ["time","samay"]):
        return f"Abhi ka samay {datetime.datetime.now().strftime('%H:%M:%S')}"
    if any(w in t_low for w in ["date","aaj"]):
        return f"Aaj ki tareekh {datetime.datetime.now().strftime('%d-%m-%Y')}"

    if "open" in t_low or "search" in t_low:
        # Many app-control tasks are done by client locally (for phone)
        # but server supports returning helpful URLs
        # We just pass to AI for natural fallback or return helpful instructions
        return "This command can open apps on your phone. Use the client app's mic or type 'open youtube and search ...' there."

    if "weather" in t_low or "mausam" in t_low:
        # extract city naively
        city = "Delhi"
        if "in " in t_low:
            city = t_low.split("in ",1)[1].split()[0]
        if "mein " in t_low:
            city = t_low.split("mein ",1)[1].split()[0]
        return get_weather(city)

    if "news" in t_low or "khabar" in t_low:
        heads = get_news()
        return "Top headlines:\n" + "\n".join(heads)

    if "convert" in t_low and "to" in t_low:
        try:
            parts = t_low.split()
            amt = next(float(p) for p in parts if p.replace(".","",1).isdigit())
            idx_to = parts.index("to")
            to = parts[idx_to+1]
            amt_index = parts.index(str(int(amt)) if amt.is_integer() else str(amt))
            frm = parts[amt_index+1]
            return convert_currency(frm,to,amt)
        except Exception:
            return "Try: convert 100 usd to inr"

    if any(k in t_low for k in ["bitcoin","crypto"]):
        return crypto_price("bitcoin","usd")

    if "wikipedia" in t_low or "who is" in t_low or "what is" in t_low:
        q = t.replace("wikipedia","").replace("who is","").replace("what is","").strip()
        return wiki_summary(q or "Python (programming language)")

    if any(k in t_low for k in ["joke","hasao"]):
        try: return pyjokes.get_joke()
        except: return "Aaj joke nahi mil raha"

    if "remember" in t_low or "yaad rakho" in t_low:
        text = t.replace("remember","").replace("yaad rakho","").strip()
        return add_note(text)

    if "show notes" in t_low or "notes dikhao" in t_low:
        notes = list_notes()
        if not notes: return "Koi notes nahi"
        return "\n".join([f"{i+1}. {n['text']}" for i,n in enumerate(notes[-10:])])

    if "remind me in" in t_low or "remind me" in t_low:
        try:
            if "in " in t_low and " minute" in t_low:
                mins = int(t_low.split("in ",1)[1].split()[0])
                text = t.split("to ",1)[1] if "to " in t else t
                return set_reminder_in_minutes(text, mins)
        except: pass
        return "Try: remind me in 10 minutes to drink water"

    if "send email" in t_low or "email bhejo" in t_low:
        # naive parse; recommend use client UI to send email
        return "To send email, use format: send email to xyz@example.com subject Hi body Hello"

    # fallback to AI
    return ai_respond(t)

# Flask endpoints
app = Flask("jarvis_server")
CORS(app)

@app.route("/api/ask", methods=["POST"])
def api_ask():
    data = request.get_json() or {}
    text = data.get("text","")
    if not text: return jsonify({"error":"no text"}), 400
    return jsonify({"reply": handle_command(text)})

@app.route("/api/weather")
def api_weather():
    city = request.args.get("city","Delhi")
    return jsonify({"weather": get_weather(city)})

@app.route("/api/news")
def api_news():
    return jsonify({"headlines": get_news()})

@app.route("/api/convert", methods=["POST"])
def api_convert():
    data = request.get_json() or {}
    frm = data.get("from","USD"); to = data.get("to","INR"); amount = float(data.get("amount",1.0))
    return jsonify({"result": convert_currency(frm,to,amount)})

@app.route("/api/crypto")
def api_crypto():
    coin = request.args.get("coin","bitcoin"); vs = request.args.get("vs","usd")
    return jsonify({"result": crypto_price(coin,vs)})

@app.route("/api/playyt", methods=["POST"])
def api_playyt():
    q = (request.get_json() or {}).get("q","")
    return jsonify({"url": youtube_search_url(q)})

@app.route("/api/wiki")
def api_wiki():
    q = request.args.get("q","")
    return jsonify({"summary": wiki_summary(q)})

@app.route("/api/generate_image", methods=["POST"])
def api_generate_image():
    prompt = (request.get_json() or {}).get("prompt","")
    return jsonify(generate_image(prompt))

@app.route("/api/notes", methods=["GET","POST"])
def api_notes():
    if request.method == "POST":
        text = (request.get_json() or {}).get("text","")
        return jsonify({"result": add_note(text)})
    else:
        return jsonify({"notes": list_notes()})

@app.route("/api/reminder", methods=["POST"])
def api_reminder():
    data = request.get_json() or {}
    text = data.get("text",""); minutes=int(data.get("minutes",5))
    return jsonify({"result": set_reminder_in_minutes(text, minutes)})

@app.route("/api/send_email", methods=["POST"])
def api_send_email():
    data = request.get_json() or {}
    to = data.get("to",""); subject = data.get("subject",""); body = data.get("body","")
    return jsonify({"result": send_email(to, subject, body)})

@app.route("/api/calendar")
def api_calendar():
    return jsonify({"calendar": get_calendar_events()})

@app.route("/")
def index():
    return jsonify({"ok":True, "name": JARVIS_NAME})

if __name__ == "__main__":
    print(f"Starting {JARVIS_NAME} server on {SERVER_HOST}:{SERVER_PORT}")
    app.run(host=SERVER_HOST, port=SERVER_PORT, debug=False)