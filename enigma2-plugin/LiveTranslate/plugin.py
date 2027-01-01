import socket
from Screens.Screen import Screen
from Screens.ChoiceBox import ChoiceBox
from Components.Label import Label
from Components.ActionMap import ActionMap
from Plugins.Plugin import PluginDescriptor
from enigma import eTimer, ePoint, eSize

SERVER_IP = "192.168.1.200"  # <-- IP-ul serverului Debian
CTRL_UDP_PORT = 9877
SUB_UDP_PORT = 9876
TIMESHIFT_DELAY = 8  # <-- secunde de întârziere pentru sincronizare (0 = dezactivat)

# Dimensiuni bandă subtitrare (în interiorul ecranului 1200x110)
SUB_MAX_W = 1160
SUB_MIN_W = 220
SUB_H_ONE = 50
SUB_H_TWO = 100
SUB_BOTTOM_Y = 105          # 5 + 100 (aliniere jos)
CHAR_WIDTH_PX = 19          # lățime medie per caracter pentru font Regular;36
SINGLE_LINE_MAX_CHARS = 58  # peste ~58 de caractere textul trece pe 2 rânduri

LANG_LIST = [
    ("Română", "ro"),
    ("Maghiară", "hu"),
    ("Engleză", "en"),
    ("Germană", "de"),
    ("Italiană", "it"),
    ("Franceză", "fr"),
    ("Poloneză", "pl"),
]
LANG_LABELS = {code: name for name, code in LANG_LIST}


class LiveTranslateScreen(Screen):
    skin = """
    <screen name="LiveTranslateScreen" position="40,610" size="1200,110" backgroundColor="transparent" flags="wfNoBorder">
        <widget name="subtitle" position="20,5" size="1160,100" font="Regular;36" halign="center" valign="center" foregroundColor="#FFFFFF" backgroundColor="#10000000" transparent="0" />
    </screen>
    """

    def __init__(self, session, target_lang="ro"):
        Screen.__init__(self, session)
        self.target_lang = target_lang
        self.timeshift_started = False
        self.delay_remaining = TIMESHIFT_DELAY
        label = LANG_LABELS.get(target_lang, target_lang.upper())
        self["subtitle"] = Label(f"LiveTranslate ({label}) — conectez serverul...")
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
            "cancel": self.close_plugin,
            "ok": self.close_plugin,
            "yellow": self.open_lang_menu,
            "green": self.cycle_language,
        }, -1)

        self.ctrl_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.send_cmd(f"START:{self.target_lang}")

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", SUB_UDP_PORT))
        self.sock.setblocking(False)

        self.timer = eTimer()
        self.timer.callback.append(self.check_udp)
        self.timer.start(200)

        self.sync_timer = eTimer()
        self.sync_timer.callback.append(self._sync_tick)
        if TIMESHIFT_DELAY > 0:
            self._start_timeshift_delay()

    def _set_subtitle_text(self, text):
        widget = self["subtitle"]
        if not text or not text.strip():
            widget.setText("")
            widget.hide()
            return

        clean = text.strip()
        is_single_line = ("\n" not in clean) and (len(clean) <= SINGLE_LINE_MAX_CHARS)

        if is_single_line:
            w = max(SUB_MIN_W, min(SUB_MAX_W, len(clean) * CHAR_WIDTH_PX + 40))
            h = SUB_H_ONE
        else:
            w = SUB_MAX_W
            h = SUB_H_TWO

        x = (1200 - w) // 2
        y = SUB_BOTTOM_Y - h

        if widget.instance is not None:
            widget.instance.move(ePoint(x, y))
            widget.instance.resize(eSize(w, h))

        widget.setText(clean)
        widget.show()

    def _get_infobar(self):
        try:
            from Screens.InfoBar import InfoBar
            return InfoBar.instance
        except Exception:
            return None

    def _start_timeshift_delay(self):
        infobar = self._get_infobar()
        if not infobar:
            return
        try:
            if hasattr(infobar, "startTimeshift"):
                infobar.startTimeshift()
                self.timeshift_started = True
            if hasattr(infobar, "pauseService"):
                infobar.pauseService()
            self._set_subtitle_text(f"Sincronizare Timeshift... {self.delay_remaining}s")
            self.sync_timer.start(1000)
        except Exception:
            self.timeshift_started = False

    def _sync_tick(self):
        self.delay_remaining -= 1
        if self.delay_remaining > 0:
            self._set_subtitle_text(f"Sincronizare Timeshift... {self.delay_remaining}s")
        else:
            self.sync_timer.stop()
            infobar = self._get_infobar()
            if infobar:
                try:
                    if hasattr(infobar, "unPauseService"):
                        infobar.unPauseService()
                    elif hasattr(infobar, "playpauseService"):
                        infobar.playpauseService()
                except Exception:
                    pass
            label = LANG_LABELS.get(self.target_lang, self.target_lang.upper())
            self._set_subtitle_text(f"Sincronizat! ({label})")

    def send_cmd(self, cmd):
        try:
            self.ctrl_sock.sendto(cmd.encode("utf-8"), (SERVER_IP, CTRL_UDP_PORT))
        except Exception:
            pass

    def switch_language(self, new_lang):
        if not new_lang or new_lang == self.target_lang:
            return
        self.target_lang = new_lang
        label = LANG_LABELS.get(new_lang, new_lang.upper())
        self._set_subtitle_text(f"[ {label} ]")
        self.send_cmd(f"START:{self.target_lang}")

    def cycle_language(self):
        codes = [code for _, code in LANG_LIST]
        idx = codes.index(self.target_lang) if self.target_lang in codes else 0
        next_code = codes[(idx + 1) % len(codes)]
        self.switch_language(next_code)

    def open_lang_menu(self):
        self.session.openWithCallback(
            self._on_lang_chosen,
            ChoiceBox,
            title="Schimbă limba subtitrării:",
            list=LANG_LIST,
        )

    def _on_lang_chosen(self, choice):
        if choice is None:
            return
        self.switch_language(choice[1])

    def check_udp(self):
        if self.sync_timer.isActive():
            return
        latest_text = None
        while True:
            try:
                data, _ = self.sock.recvfrom(4096)
                latest_text = data.decode("utf-8", errors="ignore")
            except BlockingIOError:
                break
            except Exception:
                break
        if latest_text is not None:
            self._set_subtitle_text(latest_text)

    def close_plugin(self):
        self.sync_timer.stop()
        if self.timeshift_started:
            infobar = self._get_infobar()
            if infobar:
                try:
                    if hasattr(infobar, "stopTimeshift"):
                        infobar.stopTimeshift()
                except Exception:
                    pass
        self.send_cmd("STOP")
        self.timer.stop()
        self.sock.close()
        self.ctrl_sock.close()
        self.close()


def language_selected(session, choice):
    if choice is None:
        return
    session.open(LiveTranslateScreen, choice[1])


def main(session, **kwargs):
    session.openWithCallback(
        lambda choice: language_selected(session, choice),
        ChoiceBox,
        title="Alege limba subtitrării:",
        list=LANG_LIST,
    )


def Plugins(**kwargs):
    return [
        PluginDescriptor(
            name="LiveTranslate",
            description="Subtitrare live din serverul Debian",
            where=PluginDescriptor.WHERE_PLUGINMENU,
            fnc=main,
        )
    ]
