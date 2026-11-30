import os, sys, wave, io, time, glob
sys.path.insert(0, "/app")
from agent.config import GEMINI_API_KEY
from google import genai
from google.genai import types

files = sorted(glob.glob("/app/data/debug_audio/call-2df389a3*"))
print("files:", [(os.path.basename(f), os.path.getsize(f)) for f in files], flush=True)
f = [x for x in files if x.endswith("_in.pcm")][0]
pcm = open(f, "rb").read()
secs = len(pcm) / 16000          # 8 kHz, 16-bit mono
print(f"callee audio: {secs:.1f} s", flush=True)
buf = io.BytesIO()
with wave.open(buf, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(pcm)
client = genai.Client(api_key=GEMINI_API_KEY)
prompt = ("This is the CALLER's side only of a phone call with an automated assistant (the assistant's voice is not in this recording, "
          "so you will hear pauses where it spoke). Transcribe exactly what the caller says, one line per utterance, with the approximate time "
          "from the start of the recording as [mm:ss]. Write Bengali in Bengali script; if English or Hindi words are spoken write them as spoken. "
          "Write [unclear] where you cannot tell. Do not invent words.")
t0 = time.time()
r = client.models.generate_content(model="gemini-3.8-flash", contents=[types.Part.from_bytes(data=buf.getvalue(), mime_type="audio/wav"), prompt],
                                   config=types.GenerateContentConfig(temperature=0))
print(f"({time.time()-t0:.0f}s)\n{r.text}")
