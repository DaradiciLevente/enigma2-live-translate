import socket
from Screens.Screen import Screen
from Screens.ChoiceBox import ChoiceBox
from Components.Label import Label
from Components.ActionMap import ActionMap
from Plugins.Plugin import PluginDescriptor
from enigma import eTimer

SERVER_IP = "192.168.1.200"  # <-- IP-ul serverului Debian / Linux
CTRL_UDP_PORT = 9877
SUB_UDP_PORT = 9876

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
        self["subtitle"].setText(f"[ {label} ]")
        self["subtitle"].show()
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
            if latest_text.strip():
                self["subtitle"].setText(latest_text)
                self["subtitle"].show()
            else:
                self["subtitle"].setText("")
                self["subtitle"].hide()

    def close_plugin(self):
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
