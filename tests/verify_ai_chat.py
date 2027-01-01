"""Verification for KRANTI BEEJ AI Assistant Language Detection, Context & Direct Answers."""
import json
import urllib.request

BASE = "http://127.0.0.1:8000"


def chat(message, language="en", history=None):
    payload = {"message": message, "language": language, "history": history or []}
    req = urllib.request.Request(
        f"{BASE}/api/ai/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def has_hindi(text):
    return any("\u0900" <= ch <= "\u097f" for ch in text)


def assert_not_welcome(reply):
    low = reply.lower()
    assert "welcome to the kranti beej" not in low, f"Generic English welcome returned: {reply[:120]}"
    assert "कृषि सहायक में आपका स्वागत" not in reply, f"Generic Hindi welcome returned: {reply[:120]}"


def main():
    tests = [
        ("Hindi", "en"),
        ("गेहूँ की सिंचाई कब करें?", "en"),
        ("1650 गेहूँ के बारे में बताओ।", "en"),
        ("गेहूँ में कौन सी खाद डालें?", "en"),
        ("मेरी फसल में पत्ते पीले हो रहे हैं।", "en"),
        ("gehu ki sinchai kab karein?", "en"),
    ]

    history = []
    for msg, lang in tests:
        res = chat(msg, language=lang, history=history)
        reply = res["reply"]
        assert_not_welcome(reply)
        assert res["detected_language"] == "hi", f"Expected hi for '{msg}', got {res['detected_language']}"
        assert has_hindi(reply), f"Expected Hindi reply for '{msg}', got: {reply[:120]}"
        print(f"[PASS] Q: {msg}")
        print(f"       provider={res['provider']} | lang={res['detected_language']}")
        print(f"       A: {reply[:170].replace(chr(10), ' ')}...\n")
        history.append({"role": "user", "content": msg})
        history.append({"role": "assistant", "content": reply})

    # Follow-up context test
    fu = chat("दूसरी बार कब करनी चाहिए?", language="en", history=history[-4:])
    assert_not_welcome(fu["reply"])
    assert has_hindi(fu["reply"])
    print(f"[PASS] Follow-up Q: दूसरी बार कब करनी चाहिए?")
    print(f"       A: {fu['reply'][:170].replace(chr(10), ' ')}...\n")
    print("ALL AI CONVERSATION, LANGUAGE & CONTEXT TESTS PASSED!")


if __name__ == "__main__":
    main()
