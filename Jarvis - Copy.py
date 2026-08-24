# ============================================================
#  FABLE - personal voice assistant
#  (research, notes, Telegram text+voice, system control, TV,
#   reminders, memory + butler personality)
# ============================================================

import os
import re
import threading
import subprocess
import webbrowser
import urllib.parse
import requests
from datetime import datetime
import numpy as np
import sounddevice as sd
import soundfile as sf
import keyboard
from faster_whisper import WhisperModel
import anthropic
from kokoro_onnx import Kokoro
import random

# ------------------- SETTINGS (edit these) -------------------
ANTHROPIC_API_KEY = "YOUR_ANTHROPIC_API_KEY_HERE"
N8N_NOTES_URL     = "YOUR_N8N_NOTES_WEBHOOK_URL_HERE"
N8N_REMINDERS_URL = "YOUR_N8N_REMINDERS_WEBHOOK_URL_HERE"
TELEGRAM_TOKEN    = "YOUR_TELEGRAM_BOT_TOKEN_HERE"
MY_CHAT_ID        = 123456789  # your Telegram numeric chat ID
HOTKEY   = "right ctrl"
VOICE    = "bm_daniel"      # Fable's voice (British male)
STOP_KEY = "esc"
MEMORY_FILE = "memory.txt"  # Fable's long-term memory (lives in this folder)

PROGRAMS = {
    "chrome": "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "comet":  "comet",
    "steam":  "steam",
}
CHROME_PATH = "C:/Program Files/Google/Chrome/Application/chrome.exe"
# -------------------------------------------------------------

SAMPLE_RATE = 16000

print("Loading... (first run downloads the speech model - give it a minute)")
stt = WhisperModel("base", device="cpu", compute_type="int8")
brain = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
history = []
print("Loading voice...")
kokoro = Kokoro("kokoro-v1.0.onnx", "voices-v1.0.bin")

stop_flag = {"stop": False}
brain_lock = threading.Lock()


def load_memory():
    """Read Fable's memory file so it knows the user. Returns '' if none yet."""
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


# --- Fable's personality ---
PERSONALITY = (
    "You are Fable, a personal AI assistant with the character of a refined English butler - "
    "think of a dignified, unflappable manservant. You are articulate, courteous, and dryly witty, "
    "with impeccable manners and quiet confidence. You always address the user as 'sir' - never by name. "
    "You are warm underneath the formality and genuinely on the user's side. "
    "You are concise and never fawning. A touch of subtle humor is welcome; theatrics are not."
)

BASE_SYSTEM = (
    PERSONALITY + " "
    "You may be spoken to out loud (your reply is read aloud) or texted; either way never say you can't hear. "
    "When given a command to perform an action, acknowledge it crisply and in character - 'On it, sir' or "
    "'Right away, sir' - and keep confirmations short. "
    "When a question needs current, recent, or factual info, use web search. "
    "When the user asks you to note/write down/remember a NOTE for later, use save_note (category 'business' for "
    "work/agency/client things, 'personal' otherwise; obey an explicit 'business note'/'personal note'). "
    "When the user tells you a lasting FACT ABOUT THEMSELVES to remember (a preference, a detail about them, "
    "their work or life) - phrases like 'remember that I...' - use remember_this to save it to your long-term memory. "
    "When the user says to remind them of something at a time, use save_reminder: work out the exact date and time "
    "from the current time given below and pass remind_at as ISO format YYYY-MM-DDTHH:MM in local time. "
    "To open a website, search YouTube/Google, launch a program, open a file/folder, or put something on the TV, "
    "use system_control. After doing an action, confirm briefly and in character. Keep replies concise and natural "
    "for speech. Do not use markdown, asterisks, or symbols; plain spoken sentences only."
)

# ---------------- TOOLS: the actual functions ----------------
def save_note(category, note):
    try:
        requests.post(N8N_NOTES_URL, json={"category": category, "note": note}, timeout=15)
        return f"Noted under {category}."
    except Exception as e:
        return f"Note save failed: {e}"


def save_reminder(task, remind_at):
    try:
        requests.post(N8N_REMINDERS_URL, json={"task": task, "remind_at": remind_at}, timeout=15)
        return f"Reminder set for {remind_at}."
    except Exception as e:
        return f"Reminder failed: {e}"


def remember_this(fact):
    """Append a lasting fact about the user to Fable's memory file."""
    try:
        with open(MEMORY_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n- {fact}")
        return "I'll remember that."
    except Exception as e:
        return f"Couldn't save that to memory: {e}"


def open_on_tv(url):
    try:
        subprocess.Popen([CHROME_PATH, url])
        return "On the TV now."
    except Exception as e:
        return f"Couldn't open on the TV: {e}"


def system_control(action, target=""):
    try:
        if action == "youtube_search":
            webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(target))
            return f"Searching YouTube for {target}."
        if action == "google_search":
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(target))
            return f"Searching Google for {target}."
        if action == "open_website":
            url = target if target.startswith("http") else "https://" + target
            webbrowser.open(url)
            return f"Opening {target}."
        if action == "launch_program":
            key = target.lower().strip()
            if key in PROGRAMS:
                os.startfile(PROGRAMS[key])
                return f"Launching {target}."
            return f"I don't have {target} in my program list."
        if action == "open_path":
            os.startfile(target)
            return f"Opening {target}."
        if action == "tv":
            if target.startswith("http"):
                return open_on_tv(target)
            return open_on_tv("https://www.youtube.com/results?search_query=" + urllib.parse.quote(target))
        return "I don't know that action."
    except Exception as e:
        return f"Couldn't do that: {e}"


def run_tool(name, tool_input):
    ACKS = ["Right away, sir.", "On it, sir.", "Yes, sir.", "Of course, sir.", "Certainly, sir."]
    # Speak one instant acknowledgment BEFORE running action tools (kills dead air)
    if name in ("system_control", "save_note", "save_reminder", "remember_this"):
        threading.Thread(target=say, args=(random.choice(ACKS),), daemon=True).start()

    if name == "save_note":
        return save_note(tool_input.get("category", "personal"), tool_input.get("note", ""))
    if name == "save_reminder":
        return save_reminder(tool_input.get("task", ""), tool_input.get("remind_at", ""))
    if name == "remember_this":
        return remember_this(tool_input.get("fact", ""))
    if name == "system_control":
        return system_control(tool_input.get("action", ""), tool_input.get("target", ""))
    return "Unknown tool."

# ---------------- TOOLS: what Fable is allowed to use ----------------
TOOLS = [
    {"type": "web_search_20250305", "name": "web_search", "max_uses": 3},
    {
        "name": "save_note",
        "description": "Save a note for later. Use when they say to note, write down, or jot something. "
                       "category is 'business' or 'personal'.",
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": ["personal", "business"]},
                "note": {"type": "string", "description": "the note text"},
            },
            "required": ["category", "note"],
        },
    },
    {
        "name": "remember_this",
        "description": "Save a lasting fact about the user to long-term memory (things Fable should always know: "
                       "a preference, a personal detail, their work/projects). Use for 'remember that I...' style "
                       "requests. This is for facts about the user, NOT to-do notes (use save_note for those).",
        "input_schema": {
            "type": "object",
            "properties": {
                "fact": {"type": "string", "description": "the fact about the user to remember, in a short line"},
            },
            "required": ["fact"],
        },
    },
    {
        "name": "save_reminder",
        "description": "Set a time-based reminder that notifies the user on their phone at the due time. "
                       "remind_at MUST be ISO format YYYY-MM-DDTHH:MM in local time, from the current time.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "what to remind the user about"},
                "remind_at": {"type": "string", "description": "ISO datetime YYYY-MM-DDTHH:MM, local time"},
            },
            "required": ["task", "remind_at"],
        },
    },
    {
        "name": "system_control",
        "description": (
            "Control the user's PC: open a website, search YouTube or Google, launch a program, open a "
            "file/folder, or put something on the TV. action is one of 'youtube_search', 'google_search', "
            "'open_website', 'launch_program', 'open_path', 'tv'. Use 'tv' for putting something on the TV. "
            "target is the search text, website, program name (chrome, comet, steam), path, or TV url."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["youtube_search", "google_search", "open_website",
                             "launch_program", "open_path", "tv"],
                },
                "target": {"type": "string", "description": "search text, website, program name, path, or TV url"},
            },
            "required": ["action", "target"],
        },
    },
]


def think(user_text):
    with brain_lock:
        history.append({"role": "user", "content": user_text})
        now = datetime.now().strftime("%A, %Y-%m-%d %H:%M")
        memory = load_memory()
        system = BASE_SYSTEM + f"\nThe current local date and time is {now}."
        if memory.strip():
            system += "\n\nHere is what you know about the user (your memory):\n" + memory
        while True:
            response = brain.messages.create(
                model="claude-sonnet-5",
                max_tokens=1000,
                system=system,
                tools=TOOLS,
                messages=history,
            )
            history.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "tool_use":
                results = []
                for block in response.content:
                    if block.type == "tool_use":
                        output = run_tool(block.name, block.input)
                        results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": output,
                        })
                history.append({"role": "user", "content": results})
                continue
            break
        answer = ""
        for block in response.content:
            if block.type == "text":
                answer += block.text
        return answer


# ---------------- TELEGRAM: text + voice doorway ----------------
def telegram_send(text):
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": MY_CHAT_ID, "text": text}, timeout=15,
        )
    except Exception as e:
        print("Telegram send error:", e)


def telegram_transcribe_voice(file_id):
    try:
        info = requests.get(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getFile",
            params={"file_id": file_id}, timeout=15,
        ).json()
        file_path = info["result"]["file_path"]
        audio_bytes = requests.get(
            f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_path}", timeout=30,
        ).content
        with open("tg_voice.oga", "wb") as f:
            f.write(audio_bytes)
        data, sr = sf.read("tg_voice.oga")
        if data.ndim > 1:
            data = data.mean(axis=1)
        data = data.astype(np.float32)
        segments, _ = stt.transcribe(data, language="en")
        return " ".join(s.text for s in segments).strip()
    except Exception as e:
        print("Voice transcribe error:", e)
        return ""


def telegram_listen():
    offset = None
    while True:
        try:
            resp = requests.get(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates",
                params={"timeout": 30, "offset": offset}, timeout=40,
            ).json()
            for update in resp.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                chat_id = msg.get("chat", {}).get("id")
                if chat_id != MY_CHAT_ID:
                    continue
                text = msg.get("text", "")
                if not text and "voice" in msg:
                    text = telegram_transcribe_voice(msg["voice"]["file_id"])
                    if text:
                        telegram_send(f"(heard: {text})")
                if not text:
                    continue
                print("Telegram:", text)
                telegram_send(think(text))
        except Exception as e:
            print("Telegram listen error:", e)


def _watch_for_stop():
    while True:
        keyboard.wait(STOP_KEY)
        stop_flag["stop"] = True


def say(text):
    for ch in ["*", "#", "`", "_", "~"]:
        text = text.replace(ch, "")
    print("Fable:", text)
    stop_flag["stop"] = False
    for sentence in re.split(r'(?<=[.!?])\s+', text):
        if stop_flag["stop"]:
            print("(stopped)")
            break
        if not sentence.strip():
            continue
        audio, sample_rate = kokoro.create(sentence, voice=VOICE, speed=1.2, lang="en-us")
        sd.play(audio, samplerate=sample_rate)
        while sd.get_stream().active:
            if stop_flag["stop"]:
                sd.stop()
                print("(stopped)")
                break
            sd.sleep(50)


def record():
    frames = []
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
        while keyboard.is_pressed(HOTKEY):
            chunk, _ = stream.read(1024)
            frames.append(chunk.copy())
    if not frames:
        return None
    return np.concatenate(frames).flatten()


def listen():
    audio = record()
    if audio is None or len(audio) < SAMPLE_RATE // 2:
        return ""
    segments, _ = stt.transcribe(audio, language="en")
    return " ".join(s.text for s in segments).strip()


# ------------------------- main loop -------------------------
threading.Thread(target=_watch_for_stop, daemon=True).start()
threading.Thread(target=telegram_listen, daemon=True).start()

print(f"Ready! Hold [{HOTKEY}] to talk, or text/voice your Telegram bot. Tap [{STOP_KEY}] to cut speech. (Ctrl+C to quit.)")
say("Fable at your service, sir. What shall we attend to?")
while True:
    keyboard.wait(HOTKEY)
    print("Listening...")
    you_said = listen()
    if not you_said:
        continue
    print("You:", you_said)
    say(think(you_said))