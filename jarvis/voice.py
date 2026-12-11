"""JARVIS offline voice mode (roadmap J05): push-to-talk in Hindi/Hinglish/English, answers spoken in Hindi.

    python -m jarvis.voice

Press Enter, speak for up to 5 seconds, and JARVIS answers. Everything stays on the PC:
* speech-to-text: faster-whisper (MIT), "small" model on the CPU (fits 8 GB RAM; first run downloads the model);
* microphone: sounddevice (MIT);
* text-to-speech: the Windows Hindi voice through pyttsx3 (MPL-2.0); if none is installed, the text is printed.
Actions: say e.g. "टेस्ट चलाओ"; JARVIS asks "क्या मैं … शुरू करूँ?" and listens once more. Only a clear "हाँ"
within that answer runs it, and only that one fixed action (jarvis/actions.py); "नहीं" or silence cancels it.
Install the extras with:  pip install -r jarvis/requirements-voice.txt
"""
from __future__ import annotations

import sys

from jarvis import actions, core, hindi

RATE = 16000
SECONDS = 5


def pick_voice(voices) -> str | None:
    """Prefer a Hindi voice (Hemant is male, closest to a calm assistant), else any Indian English voice."""
    def score(v):
        text = f"{getattr(v, 'name', '')} {getattr(v, 'id', '')} {' '.join(map(str, getattr(v, 'languages', []) or []))}".lower()
        if "hemant" in text:
            return 0
        if "hindi" in text or "hi-in" in text or "hi_in" in text:
            return 1
        if "en-in" in text or "india" in text or "ravi" in text:
            return 2
        return 9
    ranked = sorted(voices or [], key=score)
    return ranked[0].id if ranked and score(ranked[0]) < 9 else None


def speak(text: str) -> None:
    print(f"JARVIS: {text}")
    try:
        import pyttsx3
        engine = pyttsx3.init()
        vid = pick_voice(engine.getProperty("voices"))
        if vid:
            engine.setProperty("voice", vid)
        engine.setProperty("rate", 165)
        engine.say(text)
        engine.runAndWait()
    except Exception as exc:  # no TTS engine: the printed text is enough
        print(f"(voice output unavailable: {type(exc).__name__})")


def listen(model) -> str:
    import numpy as np
    import sounddevice as sd
    audio = sd.rec(int(SECONDS * RATE), samplerate=RATE, channels=1, dtype="float32")
    sd.wait()
    segments, _ = model.transcribe(np.squeeze(audio), language=None, vad_filter=True, beam_size=1)
    return " ".join(s.text for s in segments).strip()


def answer(question: str, model=None, hear=None) -> str:
    kind = hindi.intent(question)
    key = hindi.action_key(question) if kind == "action" else None
    if key:
        p = actions.APPROVALS.propose(key, source="voice")
        speak(hindi.ask_permission(p["title_hi"], actions.APPROVAL_SECONDS))
        said = (hear or listen)(model) if (hear or model) else ""
        print(f"आपने कहा: {said or '(कुछ सुनाई नहीं दिया)'}")
        approve = hindi.yes_no(said) is True
        done = actions.APPROVALS.decide(p["id"], key, approve, channel="local")
        return hindi.outcome(done["state"], done["title_hi"])
    status = core.full_status() if kind not in ("action", "unknown", "help") else {}
    return hindi.reply(kind, status)


def main() -> int:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("Install the voice extras first: pip install -r jarvis/requirements-voice.txt", file=sys.stderr)
        return 2
    model = WhisperModel("small", device="cpu", compute_type="int8")
    speak("नमस्ते सर। मैं JARVIS हूँ। सवाल पूछने के लिए Enter दबाइए।")
    while True:
        try:
            if input("\nEnter = बोलिए, q = बंद करें: ").strip().lower() == "q":
                speak("ठीक है सर, फिर मिलते हैं।")
                return 0
            print("सुन रहा हूँ…")
            heard = listen(model)
            print(f"आपने कहा: {heard or '(कुछ सुनाई नहीं दिया)'}")
            speak(answer(heard, model) if heard else "माफ़ कीजिए सर, कुछ सुनाई नहीं दिया।")
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())
