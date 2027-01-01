# enigma2-live-translate

Local, real-time live subtitling and translation for **Enigma2** receivers (tested on Amiko Viper 4K) using **Faster-Whisper** and **Argos Translate**. Runs 100% locally on your home server — **no cloud, no API keys, no subscriptions**.

## Features

- **7 Target Languages:** Romanian (`ro`), Hungarian (`hu`), English (`en`), German (`de`), Italian (`it`), French (`fr`), and Polish (`pl`).
- **Auto Language Detection:** Automatically detects and locks the spoken source language on any TV channel.
- **Dynamic Switching via Remote:** Change subtitle language on the fly while watching without closing the plugin:
  - **Yellow button:** Opens the language selection menu.
  - **Green button:** Cycles directly to the next language.
  - **OK / Exit:** Stops live translation, exits timeshift, and releases the tuner.
- **Automatic Timeshift Sync:** Delays live TV playback (`TIMESHIFT_DELAY = 8` seconds by default) so translated subtitles align naturally with the audio.
- **Adaptive Subtitle Box:** Automatically resizes the subtitle background box on the TV — compact width and half height for single-line subtitles, full width and height for two-line subtitles.
- **Low-Latency Streaming:** Reads the latest audio chunk directly via `ffmpeg` (`s16le`, 16 kHz) and discards stale buffers to stay synchronized.
- **Optimized Local Inference:** Tuned `Faster-Whisper` (`medium`, `int8`, `beam_size=3`, `CHUNK_SECONDS=5`, `without_timestamps=True`, `min_silence_duration_ms=400`, `no_speech_threshold=0.65`, `repetition_penalty=1.1`) running on CPU via `systemd`, with hallucination filtering and `[SKIP]` VAD logging.
- **Automatic Channel Tracking:** Detects channel changes via Enigma2 WebIF and reconnects automatically.

## Architecture

![Enigma2 Live Translate Architecture](assets/architecture.jpg)

```text
[ Enigma2 Receiver ]  --- HTTP Stream (:8001) --->  [ Debian Server ]
   (LiveTranslate)    <-- Subtitles UDP (:9876) ---   (ffmpeg + Faster-Whisper + Argos Translate)
                      --- Control UDP (:9877) ---->
```

## Project Structure

```text
enigma2-live-translate/
├── assets/
│   └── architecture.jpg
├── server/
│   ├── live_translate_server.py
│   └── enigma-translate.service
├── enigma2-plugin/
│   └── LiveTranslate/
│       └── plugin.py
└── README.md
```

## Installation

### 1. Server Setup (Debian / Ubuntu)

1. Install system dependencies:
   ```bash
   sudo apt update && sudo apt install -y ffmpeg python3 python3-venv python3-pip
   ```

2. Create a project directory and virtual environment:
   ```bash
   mkdir -p ~/enigma_translate && cd ~/enigma_translate
   python3 -m venv venv
   source venv/bin/activate
   pip install --upgrade pip
   pip install faster-whisper argostranslate numpy requests torch
   ```

3. Download the required **Argos Translate** language packs (`en -> ro`, `hu`, `de`, `it`, `fr`, `pl`):
   ```bash
   python3 -c '
   import argostranslate.package
   argostranslate.package.update_package_index()
   available = argostranslate.package.get_available_packages()
   for code in ["ro", "hu", "de", "it", "fr", "pl"]:
       pkg = next((p for p in available if p.from_code == "en" and p.to_code == code), None)
       if pkg:
           print(f"Installing en -> {code}...")
           argostranslate.package.install_from_path(pkg.download())
   '
   ```

4. Copy `server/live_translate_server.py` to `~/enigma_translate/` and edit the configuration block at the top:
   ```python
   BOX_IP = "192.168.1.100"       # Your Enigma2 receiver IP
   BOX_USER = "root"              # WebIF / SSH user
   BOX_PASS = "PAROLA_ENIGMA2"    # WebIF / SSH password
   ```

5. Install and enable the `systemd` service:
   - Copy `server/enigma-translate.service` to `/etc/systemd/system/enigma-translate.service`.
   - Replace `YOUR_USER` with your Linux username.
   - Start the service:
     ```bash
     sudo systemctl daemon-reload
     sudo systemctl enable --now enigma-translate.service
     ```

### 2. Enigma2 Plugin Setup

1. Create the plugin folder on your receiver:
   ```bash
   mkdir -p /usr/lib/enigma2/python/Plugins/Extensions/LiveTranslate
   ```
2. Copy `enigma2-plugin/LiveTranslate/plugin.py` into that folder and update `SERVER_IP` to your Debian server's IP address (and optionally adjust `TIMESHIFT_DELAY`, `CHAR_WIDTH_PX`, or `SINGLE_LINE_MAX_CHARS`).
3. Restart Enigma2:
   ```bash
   killall -9 enigma2
   ```

## Monitoring & Troubleshooting

- **Live translation logs, latency, and VAD skips:**
  ```bash
  journalctl -u enigma-translate.service -f -o cat | grep -E "^\[(RO|HU|EN|DE|IT|FR|PL|CMD|SKIP)\]"
  ```
- **Check CPU & RAM usage (Whisper + ffmpeg):**
  ```bash
  systemd-cgtop -m
  ```
- **Restart the backend service:**
  ```bash
  sudo systemctl restart enigma-translate.service
  ```

## Notes

- Ensure ports **UDP 9876** (subtitles) and **UDP 9877** (control) are allowed on your local network between the server and the receiver.
- Tested on **Dell OptiPlex 7060 (Intel Core i5-8500T, 16 GB RAM, Debian)** and **Amiko Viper 4K (Enigma2)** with ~4.1–5.0s total inference latency per 5s audio chunk.
- **Tip:** If your server runs a desktop/VNC session, make sure screensavers (like `xscreensaver`) are disabled — background OpenGL screensavers can steal CPU cores and slow down Whisper inference.

---

## ⚠️ Disclaimer

> [!WARNING]
> - This is a **DIY hobby project**, provided **for educational and experimental purposes only** and distributed **"AS IS"**, without warranty of any kind, express or implied.
> - Installing it involves **root access** to your receiver and server. A wrong change may cause crashes, data loss, interrupted recordings or a receiver that needs reflashing.
> - Credentials are stored in **plain text** and control traffic is meant for a **trusted local network only**. Do not expose these ports to the internet.
> - Speech recognition and machine translation **can be inaccurate, delayed or missing**. Do not rely on the subtitles for emergency, medical, legal or other critical information.
> - You are responsible for making sure your use complies with **local laws, broadcaster rights and the terms of your TV provider**.
> - This project is **not affiliated with or endorsed by** Amiko, the Enigma2 developers, Faster-Whisper or Argos Translate.
> - To the extent permitted by law, the author **is not liable** for any damage or loss resulting from the use or misuse of this project. **You use it at your own risk.**
---

## 📄 License

Distributed under the **MIT License**. See the [`LICENSE`](LICENSE) file for details.

---

<div align="center">

*Made with passion for makers, DIY enthusiasts and smart-home fans.*

**Created by [Levente Daradici](https://github.com/DaradiciLevente?tab=repositories)** 🚀

⭐ If this project was useful to you, consider giving it a star!

</div>
