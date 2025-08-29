# client/jarvis_client.py
import requests
from urllib.parse import urljoin

# SET THIS to your server's address before running client:
# Example local: "http://192.168.1.100:5000/"
# Example local loopback: "http://127.0.0.1:5000/" (only works if client runs on same machine)
SERVER_URL = "http://127.0.0.1:5000/"

def _post(path, obj, timeout=12):
    try:
        url = urljoin(SERVER_URL, path)
        r = requests.post(url, json=obj, timeout=timeout)
        return r.json()
    except Exception as e:
        return {"error": str(e)}

def _get(path, params=None, timeout=12):
    try:
        url = urljoin(SERVER_URL, path)
        r = requests.get(url, params=params, timeout=timeout)
        return r.json()
    except Exception as e:
        return {"error": str(e)}

def ask(text, lang="hi-IN"):
    return _post("api/ask", {"text": text, "lang": lang})

def weather(city="Delhi"):
    return _get("api/weather", {"city": city})

def news():
    return _get("api/news")

def convert(frm, to, amount=1.0):
    return _post("api/convert", {"from": frm, "to": to, "amount": amount})

def crypto(coin="bitcoin", vs="usd"):
    return _get("api/crypto", {"coin": coin, "vs": vs})

def play_yt(q):
    return _post("api/playyt", {"q": q})

def wiki(q):
    return _get("api/wiki", {"q": q})

def notes_get():
    return _get("api/notes")

def notes_add(text):
    return _post("api/notes", {"text": text})

def reminder(text, minutes=5):
    return _post("api/reminder", {"text": text, "minutes": minutes})

def send_email(to, subject, body):
    return _post("api/send_email", {"to": to, "subject": subject, "body": body})