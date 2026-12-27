"""Мост между Subtitle Voice и общей базой Super Translation (главной программой Video Translation).
Главная программа при запуске модуля передаёт сюда свои функции: общий переводчик NLLB, общие нейроголоса, общие папки.
Благодаря этому язык, модель или голос, скачанные в одной части программы, сразу видны в другой."""
import json
import urllib.request

PORT = 47831                 # локальный сервер главной программы (только 127.0.0.1)
H = {}


def set_host(**fns):
    H.update(fns)


def _need(name):
    f = H.get(name)
    if f is None:
        raise RuntimeError("общая база Super Translation не подключена (%s)" % name)
    return f


def translator_ready():
    return bool(_need("translator_ready")())


def download_translator(progress):
    _need("download_translator")(progress)


def translate_local(text, src, dst):
    return _need("translate_local")(text, src, dst)


def parent_translate(text, src, dst):
    """Просит перевести главную программу: её модель уже загружена. None — главная программа не ответила."""
    body = json.dumps({"text": text, "src": src, "tgt": dst}).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:%d/translate/plain" % PORT, data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    return data.get("text") or None


def neural_ready(mid):
    try:
        return bool(_need("neural_ready")(mid))
    except Exception:
        return False


def download_neural(mid, progress):
    _need("download_neural")(mid, progress)


def neural_synth(mid, text, speed_percent, out_wav):
    _need("neural_synth")(mid, text, speed_percent, out_wav)


def data_dir():
    return _need("data_dir")()


def show_launcher():
    """Меню Super Translation (4 направления)."""
    try:
        req = urllib.request.Request("http://127.0.0.1:%d/app/launcher" % PORT, data=b"{}",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


def quit_all():
    """Полностью закрыть Super Translation (все 4 направления) через главную программу."""
    try:
        req = urllib.request.Request("http://127.0.0.1:%d/app/quit" % PORT, data=b"{}",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


def update_program():
    """Обновить Super Translation целиком (все 4 направления): проверка и установка в главной программе."""
    try:
        req = urllib.request.Request("http://127.0.0.1:%d/app/update" % PORT, data=b"{}",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


def show_main():
    """Показать главное окно Super Translation (там обновления, языки, настройки всех направлений)."""
    try:
        req = urllib.request.Request("http://127.0.0.1:%d/app/show" % PORT, data=b"{}",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass
