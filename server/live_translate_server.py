import torch
_orig_torch_load = torch.load
torch.load = lambda *a, **k: _orig_torch_load(*a, **{**k, "weights_only": False})
import argostranslate.translate
import socket
import subprocess
import threading
import time
from urllib.parse import quote
import numpy as np
import requests
from faster_whisper import WhisperModel

# --- CONFIGURARE ---
BOX_IP = "192.168.1.100"       # <-- IP-ul receptorului Enigma2
BOX_USER = "root"              # <-- Utilizatorul WebIF / streaming Enigma2
BOX_PASS = "PAROLA_ENIGMA2"    # <-- Parola receptorului Enigma2
SUB_UDP_PORT = 9876    # Portul pe care ascultă pluginul Enigma2 (subtitrări)
CTRL_UDP_PORT = 9877   # Portul pe care ascultă serverul Debian (comenzi START/STOP)
SOURCE_LANG = None     # None = auto-detect; pune "de", "en", "fr", "ru" pentru viteză maximă
TARGET_LANG = "ro"
CHUNK_SECONDS = 5
SAMPLE_RATE = 16000
CHANNEL_CHECK_INTERVAL = 2.5
# -------------------

active = False
target_lang = TARGET_LANG
current_process = None
proc_lock = threading.Lock()
latest_ref = None
latest_name = None
latest_audio_chunk = None
audio_event = threading.Event()
audio_lock = threading.Lock()
sock_tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
_trans_cache = {}

def send_to_tv(text):
    try:
        sock_tx.sendto(text.encode("utf-8"), (BOX_IP, SUB_UDP_PORT))
    except Exception:
        pass

def stop_ffmpeg():
    global current_process
    with proc_lock:
        if current_process is not None:
            try:
                current_process.kill()
            except Exception:
                pass
            current_process = None

def control_listener():
    global active, target_lang
    sock_rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock_rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock_rx.bind(("0.0.0.0", CTRL_UDP_PORT))
    print(f"[INFO] Ascult comenzi START/STOP pe portul UDP {CTRL_UDP_PORT}...", flush=True)
    while True:
        try:
            data, _ = sock_rx.recvfrom(1024)
            cmd = data.decode("utf-8", errors="ignore").strip().upper()
            if cmd == "START" or cmd.startswith("START:"):
                lang = "ro"
                if ":" in cmd:
                    requested = cmd.split(":", 1)[1].strip().lower()
                    if requested in ("ro", "hu", "en", "de", "it", "fr", "pl"):
                        lang = requested
                target_lang = lang
                print(f"[CMD] START ({target_lang.upper()}) primit de la Enigma2 -> Pornesc stream-ul.", flush=True)
                active = True
            elif cmd == "STOP":
                if active:
                    print("[CMD] STOP primit de la Enigma2 -> Eliberez tunerul.", flush=True)
                active = False
                stop_ffmpeg()
                send_to_tv("")
        except Exception:
            pass

def get_current_channel(box_ip):
    url = f"http://{box_ip}/api/getcurrent"
    try:
        r = requests.get(url, auth=(BOX_USER, BOX_PASS), timeout=3)
        r.raise_for_status()
        info = r.json().get("info", {})
        ref = info.get("ref")
        name = info.get("name", "Necunoscut")
        if ref:
            return ref, name
    except Exception:
        pass
    return None, None

def channel_watcher():
    global latest_ref, latest_name
    while True:
        if active:
            ref, name = get_current_channel(BOX_IP)
            if ref:
                latest_ref = ref
                latest_name = name
        time.sleep(CHANNEL_CHECK_INTERVAL)

def audio_reader(process, bytes_per_chunk, stop_evt):
    """Citește non-stop din ffmpeg și păstrează DOAR cel mai nou bloc audio complet."""
    global latest_audio_chunk
    buf = bytearray()
    while not stop_evt.is_set() and active:
        chunk = process.stdout.read(bytes_per_chunk - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) >= bytes_per_chunk:
            with audio_lock:
                latest_audio_chunk = bytes(buf[:bytes_per_chunk])
            audio_event.set()
            buf.clear()
    audio_event.set()

def build_stream_url(box_ip, ref):
    encoded_user = quote(BOX_USER, safe="")
    encoded_pass = quote(BOX_PASS, safe="")
    return f"http://{encoded_user}:{encoded_pass}@{box_ip}:8001/{ref}"

def translate_text(text, dest_lang="ro"):
    if dest_lang == "en":
        return text
    try:
        if dest_lang not in _trans_cache:
            _trans_cache[dest_lang] = argostranslate.translate.get_translation_from_codes("en", dest_lang)
        translator = _trans_cache[dest_lang]
        if translator is not None:
            return translator.translate(text) or ""
        return argostranslate.translate.translate(text, "en", dest_lang) or ""
    except Exception as e:
        print(f"[WARN] Argos eroare (en->{dest_lang}): {e}", flush=True)
    return ""

def main():
    global active, current_process, latest_ref, latest_name, latest_audio_chunk
    threading.Thread(target=control_listener, daemon=True).start()
    threading.Thread(target=channel_watcher, daemon=True).start()

    print("[INFO] Încarc faster-whisper (medium, int8)...", flush=True)
    model = WhisperModel("medium", device="cpu", compute_type="int8", cpu_threads=4)
    bytes_per_chunk = int(SAMPLE_RATE * 2 * CHUNK_SECONDS)
    print("[INFO] Gata! Aștept să pornești pluginul LiveTranslate pe televizor.", flush=True)

    try:
        while True:
            if not active:
                time.sleep(0.3)
                continue

            current_ref, current_name = latest_ref, latest_name
            if not current_ref:
                current_ref, current_name = get_current_channel(BOX_IP)
                if not current_ref:
                    time.sleep(1.0)
                    continue
                latest_ref, latest_name = current_ref, current_name

            stream_url = build_stream_url(BOX_IP, current_ref)
            ffmpeg_cmd = [
                "ffmpeg", "-loglevel", "fatal",
                "-fflags", "nobuffer", "-flags", "low_delay",
                "-probesize", "1M", "-analyzeduration", "1500000",
                "-i", stream_url,
                "-map", "0:a:0", "-vn", "-dn", "-sn",
                "-ac", "1", "-ar", str(SAMPLE_RATE),
                "-f", "s16le", "pipe:1",
            ]

            print(f"\n[INFO] Conectat la: {current_name} ({current_ref}) | Limbă: {target_lang.upper()}", flush=True)
            process = subprocess.Popen(ffmpeg_cmd, stdout=subprocess.PIPE)
            with proc_lock:
                current_process = process

            stop_evt = threading.Event()
            with audio_lock:
                latest_audio_chunk = None
            audio_event.clear()
            reader_thread = threading.Thread(
                target=audio_reader, args=(process, bytes_per_chunk, stop_evt), daemon=True
            )
            reader_thread.start()

            detected_lang = SOURCE_LANG
            status_hold_until = 0.0
            if detected_lang is None and active:
                send_to_tv("Detectez limba...")
            try:
                while active:
                    if latest_ref and latest_ref != current_ref:
                        print(f"[INFO] Canal schimbat: {current_name} -> {latest_name}. Comut...", flush=True)
                        send_to_tv("")
                        break

                    if not audio_event.wait(timeout=1.0):
                        if process.poll() is not None:
                            print("[INFO] Flux întrerupt.", flush=True)
                            break
                        continue

                    audio_event.clear()
                    with audio_lock:
                        raw_audio = latest_audio_chunk
                        latest_audio_chunk = None

                    if not raw_audio:
                        if process.poll() is not None:
                            print("[INFO] Flux întrerupt.", flush=True)
                            break
                        continue

                    t0 = time.time()
                    audio_np = np.frombuffer(raw_audio, dtype=np.int16).astype(np.float32) / 32768.0
                    segments, info = model.transcribe(
                        audio_np,
                        language=detected_lang,
                        task="translate",
                        beam_size=3,
                        vad_filter=True,
                        vad_parameters=dict(min_silence_duration_ms=400),
                        condition_on_previous_text=False,
                        without_timestamps=True,
                        temperature=0.0,
                        repetition_penalty=1.1,
                        compression_ratio_threshold=2.0,
                        no_speech_threshold=0.65,
                    )
                    text = " ".join(seg.text.strip() for seg in segments).strip()
                    if detected_lang is None and text and getattr(info, "language_probability", 0) >= 0.70:
                        detected_lang = info.language
                        msg_lang = f"Limbă sursă detectată și blocată: {detected_lang.upper()} ({info.language_probability:.0%})"
                        print(f"[INFO] {msg_lang}", flush=True)
                        if active:
                            send_to_tv(msg_lang)
                            status_hold_until = time.time() + 1.5
                    if any(b in text.lower() for b in ("thank you for watching", "thanks for watching", "see you next time", "subtitles by", "translated by", "please subscribe", "like and subscribe", "amara.org", "to be continued")) and len(text) < 100:
                        text = ""
                    t1 = time.time()

                    if not active:
                        break

                    if text:
                        lang_now = target_lang
                        traducere = translate_text(text, dest_lang=lang_now)
                        t2 = time.time()
                        if traducere and active:
                            remaining = status_hold_until - time.time()
                            if remaining > 0:
                                time.sleep(remaining)
                            send_to_tv(traducere)
                            print(f"[EN] {text}", flush=True)
                            print(f"[{lang_now.upper()}] ({t1-t0:.2f}s + {t2-t1:.2f}s) {traducere}", flush=True)
                    elif detected_lang is not None:
                        print(f"[SKIP] ({t1-t0:.2f}s) bloc gol / filtrat VAD", flush=True)
                        send_to_tv("")
            finally:
                stop_evt.set()
                stop_ffmpeg()
                try:
                    process.kill()
                    process.wait(timeout=2)
                except Exception:
                    pass
                if not active:
                    print("[INFO] Stream oprit, tunerul Enigma2 este liber.", flush=True)

            time.sleep(0.3)

    except KeyboardInterrupt:
        print("\n[INFO] Oprit manual.", flush=True)
        stop_ffmpeg()
        send_to_tv("")

if __name__ == "__main__":
    main()
