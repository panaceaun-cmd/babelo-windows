"""Общие настройки, пути и журнал."""
import copy
import json
import os
import queue
import time
from pathlib import Path

VERSION = os.environ.get("SUPERTR_VERSION") or "1.0"      # версия Super Translation (передаёт главная программа)
APP_NAME = "Babelo"
APP_TITLE = "Subtitle Voice"

# общая папка Super Translation: модели и нейроголоса лежат рядом с данными Video Translation и видны обеим частям
BASE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_NAME
DATA_DIR = BASE_DIR / "subtitle"
VOICES_DIR = BASE_DIR / "voices"
CONFIG_PATH = DATA_DIR / "config.json"
LOG_PATH = DATA_DIR / "log.txt"

DEFAULTS = {
    "region": {"left": 331, "top": 685, "width": 1302, "height": 319},   # область субтитров по умолчанию
    "engine": "piper",                   # piper (офлайн) | edge (онлайн) | sapi (системный)
    "piper_voice": "denis",              # denis | ruslan | dmitri | irina
    "edge_voice": "ru-RU-DmitryNeural",
    "sapi_voice": "",
    "speed_percent": 0,                  # -50..100
    "volume_percent": 100,               # 0..100
    "hotkey": "F11",
    "interval": 0.25,                    # как часто смотреть на экран, сек
    "threshold": 175,                    # порог яркости для белых субтитров (0 = выключить)
    "scale": 2,                          # увеличение картинки перед распознаванием
    "min_chars": 3,
    "same_ratio": 0.85,
    "language": "ru",
    "ui_lang": "",                       # язык меню: ru | en | es (пусто = спросить при первом запуске)
    "source_lang": "auto",               # язык субтитров в игре: auto (определять сам) или код языка
    "target_lang": "ru",                 # на каком языке озвучивать и показывать субтитры
    "auto_candidates": ["ru", "en"],     # какие языки проверять при автоопределении
    "voices": {},                        # выбранные голоса по языкам: {"ru": {"piper": ..., "edge": ..., "sapi": ...}}
    "translate_reset_done": False,       # разовый сброс галочки «Отключить перевод» (версия 1.12.2)
    "translate_off": False,              # принудительно выключить перевод: только озвучка текста как есть
    "overlay": True,                     # закрывать оригинал чёрной плашкой с переводом
    "overlay_font_pct": 100,             # размер шрифта перевода на экране, % (100 = как у оригинала)
    "overlay_highlight": True,           # подсвечивать жёлтым слова, которые озвучиваются
    "overlay_pad": 10,                   # отступ плашки вокруг оригинального текста, пикс.
    "areas": [],                         # сохранённые области субтитров: [{"name","region","mode"}]
    "area_idx": 0,                       # номер выбранной области
    "sub_mode": "replace",               # режим озвучки: orig|keep|replace|word|phrase|sent|all
    "lag_action": "ask",                 # если озвучка не успевает: ask|faster|pause|none
    "online_provider": "offline",        # источник перевода: offline|google|deepl|gcloud
    "online_key": "",                    # ключ DeepL / Google Cloud
    "auto_tune": True,                   # автоподбор масштаба/контраста распознавания для каждой области
    "profiles_on": True,                 # профили по программам включены
    "profiles": [],                      # [{"name","proc","title","area","mode","engine","voice"}]
    "ui_style": "banner",                # стиль оформления: banner|ocean|forest|violet|sunset
    "ui_dark": False,                    # тёмный режим
    "dedupe": True,                      # не повторять уже озвученные фразы
    "dedupe_memory": 300,                # сколько последних фраз помнить
    "github_repo": "panaceaun-cmd/babelo-windows",                   # владелец/репозиторий на GitHub для обновлений
    "check_updates": False,              # обновления выполняет Super Translation (главное окно)
    "skip_speaker_name": False,          # не читать «Имя:» в начале строки
    "max_queue": 0,                      # 0 = читать всё; N = пропускать старое, если очередь больше N
    "beep": True,                        # звуковой сигнал при старте/паузе
    "double_press_sec": 0.5,             # время двойного нажатия горячей клавиши
    "indicator": True,                   # значок «Озвучка включена» на экране
    "indicator_corner": "top-left",      # top-left | top-right | bottom-left | bottom-right
    "autostart": False,                  # автозапуск ведёт Super Translation
    "autostart_done": True,
}


class Config(dict):
    def __init__(self):
        super().__init__(copy.deepcopy(DEFAULTS))

    @classmethod
    def load(cls):
        cfg = cls()
        try:
            if CONFIG_PATH.exists():
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                for key in DEFAULTS:
                    if key in data:
                        cfg[key] = data[key]
                if not data.get("translate_reset_done"):
                    cfg["translate_off"] = False
                    cfg["translate_reset_done"] = True
                # перенос голосов из старого формата (версия 1.1 и ниже) в голоса по языкам
                if not cfg["voices"] and ("piper_voice" in data or "edge_voice" in data):
                    old = str(data.get("piper_voice", "denis"))
                    piper = old if "-" in old else f"ru_RU-{old}-medium"
                    cfg["voices"] = {"ru": {"piper": piper, "edge": data.get("edge_voice", ""),
                                            "sapi": data.get("sapi_voice", "")}}
        except Exception as e:
            log(f"Не удалось прочитать настройки, использую стандартные: {e}")
        cfg["check_updates"], cfg["autostart"], cfg["autostart_done"] = False, False, True
        if not isinstance(cfg["voices"], dict):
            cfg["voices"] = {}
        return cfg

    def save(self):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(CONFIG_PATH)
        except Exception as e:
            log(f"Не удалось сохранить настройки: {e}")


# ---------- журнал ----------
LOG_Q = queue.Queue()


def log(msg):
    line = time.strftime("%H:%M:%S ") + str(msg)
    try:
        print(line)
    except Exception:
        pass
    LOG_Q.put(line)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 1_000_000:
            LOG_PATH.unlink()
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
