# Лицензии, источники и условия — Super Translation Panacea

Это справочный документ, а не юридическая консультация. Он перечисляет, что входит в программу, под какими лицензиями
это распространяется и от чего программа зависит. Полные тексты лицензий программных пакетов — в файле
`THIRD_PARTY_LICENSES.txt` рядом с программой (собраны автоматически из самих пакетов).

Программа бесплатна. Её собственный код и оформление принадлежат автору (panaceaun-cmd).

## 1. Модели (скачиваются один раз; копии лежат в собственном хранилище)
Собственное хранилище: https://github.com/panaceaun-cmd/babelo-windows/releases/tag/models-v1
Программа сначала берёт модель оттуда и только если не получилось — из оригинального источника.

| Модель | Назначение | Автор | Лицензия |
|---|---|---|---|
| Whisper (tiny, base, small, medium, large-v3-turbo), конверсия CTranslate2 | распознавание речи | OpenAI; конверсия Systran / Mobius Labs | MIT |
| NLLB-200 distilled 600M (ct2 int8) | офлайн-перевод, 200 языков | Meta AI (NLLB team); конверсия skywood | **CC-BY-NC 4.0 — только некоммерческое использование**, нужно указывать авторов |
| M2M-100 418M (ct2 int8) | запасной офлайн-перевод ScreenTranslator | Meta AI; конверсия jncraton | MIT |
| HTDemucs (ONNX) | отделение голоса от музыки | Meta AI (Demucs); конверсия StemSplitio | MIT (оригинал Demucs). Лицензия конверсии указана у автора конверсии |
| Tesseract tessdata_fast | распознавание текста на экране | Tesseract OCR team | Apache-2.0 |
| Голоса Piper (через sherpa-onnx) | офлайн-озвучка | Piper / rhasspy и авторы голосов | у каждого голоса своя (чаще CC0, MIT, CC-BY); смотрите карточку голоса на huggingface.co/rhasspy/piper-voices |

Что это значит на практике:
- NLLB распространяется только для некоммерческого использования. Пока программа бесплатна и не приносит дохода,
  это допустимо. Если вы захотите продавать программу, показывать рекламу или брать плату за доступ, замените NLLB
  на модель с коммерческой лицензией (например, M2M-100 под MIT, уже есть в программе как запасная).
- При публикации (Google Play, сайт) указывайте авторов моделей и ссылку на этот файл.

## 2. Библиотеки Windows-версии
Python (PSF), Tkinter, PyInstaller (GPL-2.0 с исключением для загрузчика), CTranslate2 (MIT), faster-whisper (MIT),
sherpa-onnx (Apache-2.0), onnxruntime (MIT), SentencePiece (Apache-2.0), Pillow (HPND), NumPy (BSD-3-Clause),
requests (Apache-2.0), pynput (LGPL-3.0), pystray (LGPL-3.0), pygame (LGPL-2.1), python-bidi (LGPL), arabic-reshaper (MIT),
winsdk / winrt (MIT), mss (MIT), PyAudioWPatch (MIT), pycaw (MIT), langdetect (Apache-2.0), py3langid (BSD),
python-docx (MIT), python-pptx (MIT), openpyxl (MIT), pypdf (BSD-3-Clause), edge-tts (LGPL-3.0), Tesseract OCR (Apache-2.0), libmpv (LGPL-2.1+).
Полный перечень с текстами — `THIRD_PARTY_LICENSES.txt`. Библиотеки под LGPL подключаются как отдельные модули;
исходный код этих библиотек доступен у их авторов по ссылкам в `THIRD_PARTY_LICENSES.txt`.

## 3. Библиотеки Android-версии
AndroidX (Apache-2.0), Kotlin и kotlinx.coroutines (Apache-2.0), Apache Commons Compress (Apache-2.0),
Tesseract4Android (Apache-2.0) и Tesseract (Apache-2.0), sherpa-onnx (Apache-2.0),
Google ML Kit Translate и Language ID (условия Google ML Kit / Google APIs Terms of Service — это НЕ свободная лицензия).

## 4. Внешние сервисы (только в онлайн-режиме; офлайн-режим их не использует)
| Сервис | Для чего | Замечание |
|---|---|---|
| Google Translate (translate.googleapis.com, неофициальный адрес client=gtx) | онлайн-перевод | Это не официальный бесплатный API: Google может его ограничить или закрыть, условия Google это не гарантируют |
| Google Speech (speech-api v2) | онлайн-распознавание речи на Android | Используется общедоступный ключ; не гарантируется Google. Рекомендуется заменить на офлайн-Whisper |
| Microsoft Edge Read Aloud (через edge-tts) и Edge Translate | онлайн-озвучка и перевод | Неофициальный доступ; Microsoft может его закрыть |
| LanguageTool (api.languagetool.org) | проверка орфографии в диктофоне | бесплатный публичный API с ограничениями |
| Списки фильтров рекламы (EasyList, uBlock filters) | блокировка рекламы во встроенном браузере | скачиваются при работе; EasyList — GPLv3+/CC BY-SA 3.0; программа их не распространяет |
| GitHub (releases) | обновление программы, хранилище моделей | |
| Hugging Face, k2-fsa/sherpa-onnx на GitHub | оригинальные источники моделей и голосов | нужны только если собственной копии нет |

Если ни один из этих сервисов недоступен, офлайн-режим продолжает работать, когда модели уже скачаны.

## 5. Торговые марки
Названия Google, Microsoft, Windows, Android, YouTube, Whisper, Meta и другие принадлежат их владельцам и упоминаются
только для описания совместимости. Программа не связана с этими компаниями.

## 6. Что ещё предстоит (честный список)
- Офлайн-перевод на Android сейчас использует Google ML Kit: языковые пакеты скачиваются с серверов Google.
  Полностью независимый вариант потребует отдельной офлайн-модели в собственном хранилище.
- Модель Whisper large-v3 (3 ГБ) в хранилище не лежит: GitHub не принимает файлы больше 2 ГБ.
- Лицензии конкретных голосов Piper нужно проверять по одному, если вы будете распространять голоса отдельно.
