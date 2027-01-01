"""Live Verification of Real Google Gemini API (Text Chat + Multimodal Crop Photo Vision)."""
import io
import json
import urllib.request
from PIL import Image

BASE = "http://127.0.0.1:8000"


def chat(msg, hist=None):
    payload = {"message": msg, "language": "auto", "history": hist or []}
    req = urllib.request.Request(
        f"{BASE}/api/ai/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def main():
    # 1. Status check
    st = json.loads(urllib.request.urlopen(f"{BASE}/api/ai/status", timeout=10).read().decode("utf-8"))
    print("[PASS] 1. /api/ai/status:", st)
    assert st["gemini_configured"] is True and st["gemini_model"] == "gemini-flash-lite-latest"

    # 2. Real Gemini Hindi
    c1 = chat("धान की नर्सरी कितने दिन में रोपाई के लिए तैयार होती है?")
    assert c1["provider"] == "gemini:gemini-flash-lite-latest" and c1["detected_language"] == "hi"
    print("[PASS] 2. Real Gemini Hindi:", c1["provider"], "|", c1["reply"][:110].replace("\n", " "))

    # 3. Real Gemini English
    c2 = chat("What is the ideal sowing window for wheat in Rewa, Madhya Pradesh?")
    assert c2["provider"] == "gemini:gemini-flash-lite-latest" and c2["detected_language"] == "en"
    print("[PASS] 3. Real Gemini English:", c2["provider"], "|", c2["reply"][:110].replace("\n", " "))

    # 4. Real Gemini Hinglish + Conversation History follow-up
    hist = [
        {"role": "user", "content": "gehu ki pehli sinchai kab karein?"},
        {"role": "assistant", "content": "गेहूँ में पहली सिंचाई बुवाई के 20-25 दिन बाद (ताज मूल अवस्था) करनी चाहिए।"},
    ]
    c3 = chat("aur dusri sinchai kab?", hist=hist)
    assert c3["provider"] == "gemini:gemini-flash-lite-latest" and c3["detected_language"] == "hi"
    print("[PASS] 4. Real Gemini Hinglish Follow-up:", c3["provider"], "|", c3["reply"][:110].replace("\n", " "))

    # 5. Real Gemini Multimodal Crop Photo Vision
    buf = io.BytesIO()
    Image.new("RGB", (160, 160), (70, 150, 55)).save(buf, format="JPEG")
    boundary = "----KBGeminiPhotoTest"
    body = b"".join([
        f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\nhi\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="crop"\r\n\r\nधान\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="message"\r\n\r\nपत्तियों की जांच करें\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="leaf.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode("utf-8"),
        buf.getvalue(),
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ])
    req = urllib.request.Request(
        f"{BASE}/api/ai/analyze-image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        assert resp.status == 200
        ph = json.loads(resp.read().decode("utf-8"))
    print(f"[PASS] 5. Real Gemini Vision: provider={ph['provider']}, confidence={ph['confidence']}, expert_needed={ph['expert_confirmation_needed']}")
    assert ph["provider"] == "gemini:gemini-flash-lite-latest"
    print("\nALL REAL GOOGLE GEMINI TEXT & VISION API TESTS PASSED!")


if __name__ == "__main__":
    main()
