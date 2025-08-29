# server/jarvis_service.py
from time import sleep
import androidhelper
import sys, os

# Add client folder to path
sys.path.append(os.path.join(os.path.dirname(__file__), "../client"))

from jarvis import jarvis_response, speak

droid = androidhelper.Android()

print("Jarvis Background Service Started... Listening for wake word.")

while True:
    try:
        result = droid.recognizeSpeech().result
        if result:
            print(f"Recognized: {result}")
            if "jarvis" in result.lower():
                speak("Haan Sir, main sun raha hoon!")
                response = jarvis_response(result)
                speak(response)
    except Exception as e:
        print("Service error:", e)
    sleep(2)