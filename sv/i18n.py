"""Язык меню программы (русский, английский, испанский).

Тексты в программе написаны по-русски; при выборе другого языка они подменяются на лету:
перехватываются подписи кнопок, вкладок, списков, сообщений и журнала.
Чтобы добавить язык, допишите его код в UI_LANGS и перевод в каждую строку словаря D.
"""
import re

UI_LANGS = [
    ("ru", "Русский"), ("en", "English"), ("es", "Español"), ("de", "Deutsch"), ("fr", "Français"),
    ("pt", "Português"), ("uk", "Українська"), ("it", "Italiano"), ("pl", "Polski"), ("tr", "Türkçe"),
    ("zh", "中文"), ("ja", "日本語"), ("cs", "Čeština"), ("nl", "Nederlands"), ("sv", "Svenska"),
    ("da", "Dansk"), ("fi", "Suomi"), ("nb", "Norsk"), ("hu", "Magyar"), ("ro", "Română"),
    ("bg", "Български"), ("el", "Ελληνικά"), ("sk", "Slovenčina"), ("hr", "Hrvatski"), ("sl", "Slovenščina"),
    ("ar", "العربية"), ("ko", "한국어"), ("hi", "हिन्दी"), ("id", "Indonesia"), ("he", "עברית"),
    ("th", "ไทย"), ("vi", "Tiếng Việt"), ("ca", "Català"), ("et", "Eesti"), ("fa", "فارسی"),
    ("lt", "Lietuvių"), ("lv", "Latviešu"), ("ms", "Melayu"), ("sq", "Shqip"), ("ga", "Gaeilge"),
    ("az", "Azərbaycan"), ("ur", "اردو"), ("tl", "Filipino"), ("sr", "Srpski"),
]
_IDX = {"en": 0, "es": 1}
_lang = "ru"
_FB = None           # английская таблица: запасной вариант для строк, которых нет в таблице языка
_TAB = None          # (словарь, шаблоны, названия языков) для выбранного языка меню

ES_NAMES = {
    "ru": "Ruso", "en": "Inglés", "es": "Español", "de": "Alemán", "fr": "Francés", "it": "Italiano",
    "pt": "Portugués", "pl": "Polaco", "tr": "Turco", "uk": "Ucraniano", "cs": "Checo", "nl": "Neerlandés",
    "sv": "Sueco", "da": "Danés", "fi": "Finés", "nb": "Noruego", "hu": "Húngaro", "ro": "Rumano",
    "bg": "Búlgaro", "el": "Griego", "sk": "Eslovaco", "hr": "Croata", "sl": "Esloveno", "ar": "Árabe",
    "ja": "Japonés", "ko": "Coreano", "zh": "Chino", "hi": "Hindi", "id": "Indonesio", "he": "Hebreo",
    "th": "Tailandés", "vi": "Vietnamita",
}

NEW = ["ca", "et", "fa", "lt", "lv", "ms", "sq", "ga", "az", "ur", "tl", "sr"]
# названия 12 добавленных языков на тех языках меню, где их нет в файле перевода
EXTRA_NAMES = {
    "es": ["Catalán", "Estonio", "Persa", "Lituano", "Letón", "Malayo", "Albanés", "Irlandés", "Azerbaiyano", "Urdu", "Filipino", "Serbio"],
    "de": ["Katalanisch", "Estnisch", "Persisch", "Litauisch", "Lettisch", "Malaiisch", "Albanisch", "Irisch", "Aserbaidschanisch", "Urdu", "Filipino", "Serbisch"],
    "fr": ["Catalan", "Estonien", "Persan", "Lituanien", "Letton", "Malais", "Albanais", "Irlandais", "Azéri", "Ourdou", "Filipino", "Serbe"],
    "pt": ["Catalão", "Estoniano", "Persa", "Lituano", "Letão", "Malaio", "Albanês", "Irlandês", "Azerbaijano", "Urdu", "Filipino", "Sérvio"],
    "uk": ["Каталанська", "Естонська", "Перська", "Литовська", "Латвійська", "Малайська", "Албанська", "Ірландська", "Азербайджанська", "Урду", "Філіппінська", "Сербська"],
    "it": ["Catalano", "Estone", "Persiano", "Lituano", "Lettone", "Malese", "Albanese", "Irlandese", "Azero", "Urdu", "Filippino", "Serbo"],
    "pl": ["Kataloński", "Estoński", "Perski", "Litewski", "Łotewski", "Malajski", "Albański", "Irlandzki", "Azerbejdżański", "Urdu", "Filipiński", "Serbski"],
    "tr": ["Katalanca", "Estonca", "Farsça", "Litvanca", "Letonca", "Malayca", "Arnavutça", "İrlandaca", "Azerice", "Urduca", "Filipince", "Sırpça"],
    "zh": ["加泰罗尼亚语", "爱沙尼亚语", "波斯语", "立陶宛语", "拉脱维亚语", "马来语", "阿尔巴尼亚语", "爱尔兰语", "阿塞拜疆语", "乌尔都语", "菲律宾语", "塞尔维亚语"],
    "ja": ["カタルーニャ語", "エストニア語", "ペルシア語", "リトアニア語", "ラトビア語", "マレー語", "アルバニア語", "アイルランド語", "アゼルバイジャン語", "ウルドゥー語", "フィリピン語", "セルビア語"],
}

# ---------------------------------------------------------------- словарь: русский -> (English, Español)
D = {
    "Озвучка субтитров": ("Subtitle Voice", "Voz de subtítulos"),
    "📄 Читать документ…": ("📄 Read document…", "📄 Leer documento…"),
    "📂 Открыть…": ("📂 Open…", "📂 Abrir…"),
    "▶ Читать": ("▶ Read", "▶ Leer"),
    "▶ Продолжить": ("▶ Resume", "▶ Continuar"),
    "⏸ Пауза": ("⏸ Pause", "⏸ Pausa"),
    "■ Стоп": ("■ Stop", "■ Parar"),
    "Язык чтения:": ("Reading language:", "Idioma de lectura:"),
    "Как в документе": ("As in the document", "Como en el documento"),
    "Переводить на язык озвучки": ("Translate to voice language", "Traducir al idioma de la voz"),
    "Чтение документа": ("Document reader", "Lector de documentos"),
    "Выбрать область субтитров": ("Select subtitle area", "Seleccionar zona de subtítulos"),
    "✖ Закрыть программу полностью": ("✖ Close the program completely", "✖ Cerrar el programa por completo"),
    "Закрыть программу полностью": ("Close the program completely", "Cerrar el programa por completo"),
    "Закрыть программу полностью?\nОзвучка прекратится, значок исчезнет с панели задач.":
        ("Close the program completely?\nVoicing will stop and the icon will disappear from the taskbar.",
         "¿Cerrar el programa por completo?\nLa voz se detendrá y el icono desaparecerá de la barra de tareas."),
    "Журнал": ("Log", "Registro"),
    'Режим чтения:': ('Reading mode:', 'Modo de lectura:'),
    'Читать оригинал на языке оригинала': ('Read the original in its own language', 'Leer el original en su idioma'),
    'Читать перевод, оригинал оставить': ('Read the translation, keep the original', 'Leer la traducción, conservar el original'),
    'Читать перевод, заменить оригинал переводом на тех же местах': ('Read the translation, replace the original with it in place', 'Leer la traducción y reemplazar el original en el mismo lugar'),
    'Оригинал, затем перевод: по одному слову': ('Original, then translation: word by word', 'Original y luego traducción: palabra por palabra'),
    'Оригинал, затем перевод: по фразам': ('Original, then translation: phrase by phrase', 'Original y luego traducción: frase por frase'),
    'Оригинал, затем перевод: по предложениям': ('Original, then translation: sentence by sentence', 'Original y luego traducción: oración por oración'),
    'Оригинал, затем перевод: весь текст': ('Original, then translation: the whole text', 'Original y luego traducción: todo el texto'),
    "Подсвечивать жёлтым слова, которые озвучиваются": ("Highlight the spoken words in yellow", "Resaltar en amarillo las palabras que se leen"),
    "Размер шрифта перевода (100% = как у оригинала)": ("Translation font size (100% = same as the original)", "Tamaño de letra de la traducción (100% = como el original)"),
    "Голос": ("Voice", "Voz"),
    "Режим озвучки": ("Voicing mode", "Modo de voz"),
    "Офлайн — Piper (без интернета, без задержек)": ("Offline — Piper (no internet, no delays)", "Sin conexión — Piper (sin internet, sin retrasos)"),
    "Онлайн — Microsoft Edge (нужен интернет)": ("Online — Microsoft Edge (internet required)", "En línea — Microsoft Edge (requiere internet)"),
    "Системный голос Windows (офлайн)": ("Windows system voice (offline)", "Voz del sistema Windows (sin conexión)"),
    "Скачать голос": ("Download voice", "Descargar voz"),
    "Скорость и громкость": ("Speed and volume", "Velocidad y volumen"),
    "Скорость речи": ("Speech speed", "Velocidad del habla"),
    "Громкость": ("Volume", "Volumen"),
    "▶ Проверить голос": ("▶ Test voice", "▶ Probar voz"),
    "Распознавание": ("Recognition", "Reconocimiento"),
    "Чтение текста с экрана": ("Reading text from the screen", "Lectura de texto de la pantalla"),
    "Порог яркости (0 = выкл.)": ("Brightness threshold (0 = off)", "Umbral de brillo (0 = apagado)"),
    "Увеличение картинки": ("Image magnification", "Ampliación de la imagen"),
    "Проверка экрана, сек": ("Screen check, sec", "Revisión de pantalla, s"),
    "Мин. длина строки": ("Min. line length", "Long. mín. de línea"),
    "Не читать имя говорящего в начале строки («Артур: …»)": ("Do not read the speaker name at the start of a line (“Arthur: …”)", "No leer el nombre del hablante al inicio de la línea («Arturo: …»)"),
    "Не повторять уже озвученные фразы": ("Do not repeat phrases already voiced", "No repetir frases ya leídas"),
    "Сколько фраз помнить": ("How many phrases to remember", "Cuántas frases recordar"),
    "Забыть озвученные фразы": ("Forget voiced phrases", "Olvidar frases leídas"),
    "Если текст распознаётся с ошибками, подвигайте «Порог яркости»\n(для белых субтитров обычно 150–210) и нажмите проверку.":
        ("If the text is recognized with errors, adjust the “Brightness threshold”\n(for white subtitles usually 150–210) and run the test.",
         "Si el texto se reconoce con errores, mueva el «Umbral de brillo»\n(para subtítulos blancos suele ser 150–210) y pulse la prueba."),
    "Проверить распознавание": ("Test recognition", "Probar reconocimiento"),
    "Программа": ("Program", "Programa"),
    "Горячая клавиша": ("Hotkey", "Tecla rápida"),
    "Клавиша:": ("Key:", "Tecla:"),
    "Время двойного нажатия": ("Double-press time", "Tiempo de doble pulsación"),
    "Два нажатия быстрее этого времени = свернуть и выключить озвучку.": ("Two presses faster than this = minimize and turn voicing off.", "Dos pulsaciones más rápidas que este tiempo = minimizar y apagar la voz."),
    "Очередь озвучки": ("Voice queue", "Cola de voz"),
    "Макс. строк в очереди": ("Max. lines in queue", "Máx. líneas en cola"),
    "0 — читать всё по порядку. Если озвучка отстаёт от игры,\nпоставьте 2–3: старые строки будут пропускаться.":
        ("0 — read everything in order. If voicing lags behind the game,\nset 2–3: old lines will be skipped.",
         "0 — leer todo en orden. Si la voz va por detrás del juego,\nponga 2–3: las líneas antiguas se omitirán."),
    "Прочее": ("Other", "Otros"),
    "Звуковой сигнал при старте и паузе": ("Beep on start and pause", "Pitido al iniciar y pausar"),
    "Показывать значок «Озвучка включена» на экране": ("Show the “Voicing on” icon on screen", "Mostrar el icono «Voz activada» en pantalla"),
    "Положение значка:": ("Icon position:", "Posición del icono:"),
    "Вверху слева": ("Top left", "Arriba a la izquierda"),
    "Вверху справа": ("Top right", "Arriba a la derecha"),
    "Внизу слева": ("Bottom left", "Abajo a la izquierda"),
    "Внизу справа": ("Bottom right", "Abajo a la derecha"),
    "Запускать вместе с Windows (свёрнутой)": ("Start with Windows (minimized)", "Iniciar con Windows (minimizado)"),
    "Язык меню": ("Menu language", "Idioma del menú"),
    "Язык меню изменится после перезапуска программы.\nЗакройте программу полностью и запустите её снова.":
        ("The menu language will change after the program restarts.\nClose the program completely and start it again.",
         "El idioma del menú cambiará al reiniciar el programa.\nCierre el programa por completo y vuelva a iniciarlo."),
    "Папка с голосами": ("Voices folder", "Carpeta de voces"),
    "Папка настроек и журнала": ("Settings and log folder", "Carpeta de ajustes y registro"),
    "● Озвучка работает": ("● Voicing is on", "● Voz activada"),
    "■ Пауза и меню": ("■ Pause and menu", "■ Pausa y menú"),
    "Озвучка остановлена": ("Voicing stopped", "Voz detenida"),
    "▶ Начать озвучку": ("▶ Start voicing", "▶ Iniciar voz"),
    "● Озвучка включена": ("● Voicing on", "● Voz activada"),
    "Область субтитров не выбрана — нажмите «Выбрать область субтитров»": ("Subtitle area not selected — press “Select subtitle area”", "Zona de subtítulos sin seleccionar — pulse «Seleccionar zona de subtítulos»"),
    "Сначала выберите область, где в игре появляются субтитры.": ("First select the area where subtitles appear in the game.", "Primero seleccione la zona donde aparecen los subtítulos en el juego."),
    "Сначала выберите область субтитров.": ("Select the subtitle area first.", "Primero seleccione la zona de subtítulos."),
    "Перезапуск программы (двойное нажатие)…": ("Restarting the program (double press)…", "Reiniciando el programa (doble pulsación)…"),
    "Распознавание перестало отвечать, перезапускаю его…": ("Recognition stopped responding, restarting it…", "El reconocimiento dejó de responder, reiniciándolo…"),
    "Ирина": ("Irina", "Irina"),
    "Денис": ("Denis", "Denis"),
    "Дмитрий": ("Dmitry", "Dmitri"),
    "Руслан": ("Ruslan", "Ruslan"),
    "мужской": ("male", "masculina"),
    "женский": ("female", "femenina"),
    "(текст не найден)": ("(no text found)", "(no se encontró texto)"),
    "Область субтитров не выбрана.": ("Subtitle area not selected.", "Zona de subtítulos sin seleccionar."),
    "Не установлено распознавание текста Windows ни для одного языка.": ("Windows text recognition is not installed for any language.", "El reconocimiento de texto de Windows no está instalado para ningún idioma."),
    "Перевод не нужен.": ("No translation needed.", "No hace falta traducir."),
    "Сначала установите компонент перевода.": ("Install the translation component first.", "Primero instale el componente de traducción."),
    "Эта версия Windows не умеет скрывать плашку от захвата экрана: замена субтитров на экране отключена (озвучка работает).":
        ("This version of Windows cannot hide the bar from screen capture: on-screen subtitle replacement is off (voicing works).",
         "Esta versión de Windows no puede ocultar la barra de la captura de pantalla: el reemplazo de subtítulos está desactivado (la voz funciona)."),
    "нет интернета": ("no internet", "sin internet"),
    "пустой результат": ("empty result", "resultado vacío"),
    "голос Piper для этого языка не скачан": ("the Piper voice for this language is not downloaded", "la voz Piper de este idioma no está descargada"),
    "Не установлен компонент перевода (Argos Translate).": ("The translation component (Argos Translate) is not installed.", "El componente de traducción (Argos Translate) no está instalado."),
    "Озвучка включена.": ("Voicing is on.", "Voz activada."),
    "Пауза.": ("Paused.", "Pausa."),
    "Двойное нажатие горячей клавиши: озвучка выключена, окно свёрнуто.": ("Double hotkey press: voicing off, window minimized.", "Doble pulsación de la tecla: voz apagada, ventana minimizada."),
    "Озвучка остановлена, окно свёрнуто (двойное нажатие).": ("Voicing stopped, window minimized (double press).", "Voz detenida, ventana minimizada (doble pulsación)."),
    "Список озвученных фраз очищен.": ("List of voiced phrases cleared.", "Lista de frases leídas borrada."),
    "В Windows не установлено распознавание текста для выбранных языков.": ("Windows text recognition is not installed for the selected languages.", "El reconocimiento de texto de Windows no está instalado para los idiomas elegidos."),
    "Не установлен компонент перевода.": ("The translation component is not installed.", "El componente de traducción no está instalado."),
    "\n\nОткройте вкладку «Язык и перевод» и выполните пункты 1–3.": ("\n\nOpen the “Language and translation” tab and press “Download the selected language pack”.", "\n\nAbra la pestaña «Idioma y traducción» y pulse «Descargar el paquete de idioma seleccionado»."),
    "Голос Piper для этого языка не скачан: звучит другой голос. Скачайте голос на вкладке «Голос».": ("The Piper voice for this language is not downloaded: another voice is used. Download it on the “Voice” tab.", "La voz Piper de este idioma no está descargada: suena otra voz. Descárguela en la pestaña «Voz»."),
    "(для этого языка нет голосов Piper)": ("(no Piper voices for this language)", "(no hay voces Piper para este idioma)"),
    "(голоса Windows не найдены)": ("(no Windows voices found)", "(no se encontraron voces de Windows)"),
    "Для этого языка нет офлайн-голосов Piper. Выберите режим Edge (онлайн) или голос Windows.": ("There are no offline Piper voices for this language. Choose Edge (online) or a Windows voice.", "No hay voces Piper sin conexión para este idioma. Elija Edge (en línea) o una voz de Windows."),
    "Голос скачан. Работает полностью без интернета.": ("Voice downloaded. Works fully offline.", "Voz descargada. Funciona totalmente sin internet."),
    "Голос ещё не скачан. Нажмите «Скачать голос» (один раз, нужен интернет).": ("Voice not downloaded yet. Press “Download voice” (once, internet required).", "La voz aún no está descargada. Pulse «Descargar voz» (una vez, requiere internet)."),
    "Нужен интернет. Если связи нет, включится офлайн-голос (если он скачан).": ("Internet required. If there is no connection, an offline voice is used (if downloaded).", "Requiere internet. Sin conexión se usará una voz sin conexión (si está descargada)."),
    "Качество ниже, чем у Piper, зато ничего скачивать не нужно. Голоса для других языков устанавливаются в настройках Windows.": ("Lower quality than Piper, but nothing to download. Voices for other languages are installed in Windows settings.", "Calidad menor que Piper, pero no hay que descargar nada. Las voces de otros idiomas se instalan en los ajustes de Windows."),
    "Голос скачан.": ("Voice downloaded.", "Voz descargada."),
    "Нет ответа от распознавания. Подробности в журнале.": ("No response from recognition. See the log for details.", "Sin respuesta del reconocimiento. Detalles en el registro."),
    "Автозапуск включён.": ("Autostart enabled.", "Inicio automático activado."),
    "Автозапуск выключен.": ("Autostart disabled.", "Inicio automático desactivado."),
    "Программа уже запущена. Нажмите F11 или найдите её значок на панели задач.": ("The program is already running. Press F11 or find its icon in the taskbar.", "El programa ya está en ejecución. Pulse F11 o busque su icono en la barra de tareas."),
    # --- вкладка «Язык и перевод»
    "Язык и перевод": ("Language and translation", "Idioma y traducción"),
    "Языки": ("Languages", "Idiomas"),
    "Язык субтитров в игре:": ("Subtitle language in the game:", "Idioma de los subtítulos del juego:"),
    "Автоопределение": ("Auto-detect", "Detección automática"),
    "Переводить и озвучивать на:": ("Translate and voice into:", "Traducir y leer en:"),
    "Если субтитры уже на выбранном языке, они остаются как есть и просто озвучиваются. Если на другом языке, программа переводит их офлайн, закрывает оригинал чёрной плашкой с переводом и озвучивает перевод.":
        ("If the subtitles are already in the selected language, they stay as they are and are simply voiced. If they are in another language, the program translates them offline, covers the original with a black bar showing the translation and voices the translation.",
         "Si los subtítulos ya están en el idioma elegido, se dejan tal cual y solo se leen. Si están en otro idioma, el programa los traduce sin conexión, tapa el original con una barra negra con la traducción y lee la traducción."),
    'Отключить перевод (только озвучивать субтитры как есть, ничего не менять на экране)': ('Turn translation off (only voice the subtitles as they are, change nothing on screen)', 'Desactivar la traducción (solo leer los subtítulos tal cual, sin cambiar nada en pantalla)'),
    "Закрывать оригинал чёрной плашкой с переводом (режим «Окно без рамки»)": ("Cover the original with a black bar showing the translation (“Borderless window” mode)", "Tapar el original con una barra negra con la traducción (modo «Ventana sin bordes»)"),
    "Автоопределение: какие языки могут встречаться в игре": ("Auto-detect: which languages may appear in the game", "Detección automática: qué idiomas pueden aparecer en el juego"),
    "Отметьте языки (Ctrl+щелчок). Чем меньше отмечено, тем быстрее и точнее.": ("Select languages (Ctrl+click). The fewer selected, the faster and more accurate.", "Marque los idiomas (Ctrl+clic). Cuantos menos, más rápido y preciso."),
    "Что нужно для выбранных языков": ("What is needed for the selected languages", "Qué se necesita para los idiomas elegidos"),
    "⬇  Загрузить выбранный языковый пакет": ("⬇  Download the selected language pack", "⬇  Descargar el paquete de idioma seleccionado"),
    "Кнопка сама скачает всё нужное: распознавание текста Windows (Windows спросит подтверждение администратора), компонент и языковые пакеты перевода и один голос для выбранного языка.":
        ("The button downloads everything needed: Windows text recognition (Windows will ask for administrator confirmation), the translation component and language packs, and one voice for the selected language.",
         "El botón descarga todo lo necesario: reconocimiento de texto de Windows (Windows pedirá confirmación de administrador), el componente y los paquetes de traducción y una voz para el idioma elegido."),
    "▶ Проверить озвучку выбранного языка": ("▶ Test voicing in the selected language", "▶ Probar la voz en el idioma elegido"),
    "Дополнительно: по отдельности": ("Advanced: step by step", "Avanzado: por separado"),
    "1. Команды для распознавания языков (скопировать)": ("1. Commands for language recognition (copy)", "1. Comandos de reconocimiento de idiomas (copiar)"),
    "2. Установить компонент перевода": ("2. Install the translation component", "2. Instalar el componente de traducción"),
    "3. Скачать языковые пакеты для перевода": ("3. Download translation language packs", "3. Descargar paquetes de idioma de traducción"),
    "Проверяю…": ("Checking…", "Comprobando…"),
    "Проверяю, что уже установлено…": ("Checking what is already installed…", "Comprobando lo que ya está instalado…"),
    "перевод не нужен": ("no translation needed", "no hace falta traducir"),
    "перевод ✓": ("translation ✓", "traducción ✓"),
    "перевод ✗": ("translation ✗", "traducción ✗"),
    "Компонент перевода: ✓ установлен": ("Translation component: ✓ installed", "Componente de traducción: ✓ instalado"),
    "Компонент перевода: ✗ не установлен (нужен для перевода)": ("Translation component: ✗ not installed (needed for translation)", "Componente de traducción: ✗ no instalado (necesario para traducir)"),
    "Распознавание текста Windows (подтвердите запрос администратора)": ("Windows text recognition (confirm the administrator prompt)", "Reconocimiento de texto de Windows (confirme la petición de administrador)"),
    "Компонент перевода (Argos Translate)": ("Translation component (Argos Translate)", "Componente de traducción (Argos Translate)"),
    "Языковые пакеты перевода": ("Translation language packs", "Paquetes de idioma de traducción"),
    "Голос для выбранного языка": ("Voice for the selected language", "Voz para el idioma elegido"),
    "Всё уже установлено.": ("Everything is already installed.", "Todo ya está instalado."),
    "Готово: всё нужное установлено — 100%": ("Done: everything needed is installed — 100%", "Listo: todo lo necesario está instalado — 100%"),
    "Распознавание текста установлено, но Windows его ещё не показывает. Перезапустите программу (или компьютер) и нажмите кнопку ещё раз.":
        ("Text recognition is installed but Windows does not show it yet. Restart the program (or the computer) and press the button again.",
         "El reconocimiento de texto está instalado, pero Windows aún no lo muestra. Reinicie el programa (o el equipo) y pulse el botón de nuevo."),
    "Загружаю языковой пакет…": ("Downloading the language pack…", "Descargando el paquete de idioma…"),
    "Языковой пакет загружен.": ("Language pack downloaded.", "Paquete de idioma descargado."),
    "Подождите, предыдущая операция ещё идёт.": ("Please wait, the previous operation is still running.", "Espere, la operación anterior sigue en curso."),
    "Распознавание текста уже установлено для всех выбранных языков.": ("Text recognition is already installed for all selected languages.", "El reconocimiento de texto ya está instalado para todos los idiomas elegidos."),
    "Компонент перевода уже установлен.": ("The translation component is already installed.", "El componente de traducción ya está instalado."),
    "Установить компонент перевода (Argos Translate)?\nНужен интернет, это может занять несколько минут.": ("Install the translation component (Argos Translate)?\nInternet required, this may take a few minutes.", "¿Instalar el componente de traducción (Argos Translate)?\nRequiere internet y puede tardar unos minutos."),
    "Устанавливаю компонент перевода… это может занять несколько минут.": ("Installing the translation component… this may take a few minutes.", "Instalando el componente de traducción… puede tardar unos minutos."),
    "Сначала установите компонент перевода (пункт 2).": ("Install the translation component first (step 2).", "Primero instale el componente de traducción (paso 2)."),
    "Для выбранных языков перевод не нужен.": ("No translation is needed for the selected languages.", "No hace falta traducir para los idiomas elegidos."),
    "Скачиваю языковые пакеты для перевода…": ("Downloading translation language packs…", "Descargando paquetes de idioma de traducción…"),
    "Готово.": ("Done.", "Listo."),
    "Ошибка.": ("Error.", "Error."),
    "Не удалось выполнить операцию.": ("The operation failed.", "No se pudo completar la operación."),
    # --- обновления
    "Обновления": ("Updates", "Actualizaciones"),
    "Версия": ("Version", "Versión"),
    "Обновление с GitHub": ("Update from GitHub", "Actualización desde GitHub"),
    "Репозиторий:": ("Repository:", "Repositorio:"),
    "Формат: владелец/репозиторий (например, ivan/subtitle-voice) или ссылка на GitHub. Репозиторий должен быть публичным.": ("Format: owner/repository (for example, ivan/subtitle-voice) or a GitHub link. The repository must be public.", "Formato: propietario/repositorio (por ejemplo, ivan/subtitle-voice) o enlace de GitHub. El repositorio debe ser público."),
    "Проверять обновления при запуске": ("Check for updates at startup", "Buscar actualizaciones al iniciar"),
    "Проверить обновления": ("Check for updates", "Buscar actualizaciones"),
    "Обновление из файла": ("Update from a file", "Actualización desde un archivo"),
    "Если у вас есть новый архив программы (zip), выберите его: файлы заменятся, настройки и голоса сохранятся.": ("If you have a new program archive (zip), select it: files will be replaced, settings and voices are kept.", "Si tiene un archivo nuevo del programa (zip), selecciónelo: los archivos se reemplazan y se conservan ajustes y voces."),
    "Установить обновление из zip-файла…": ("Install update from a zip file…", "Instalar actualización desde un zip…"),
    "Неверный формат репозитория. Нужно: владелец/репозиторий": ("Invalid repository format. Expected: owner/repository", "Formato de repositorio no válido. Se espera: propietario/repositorio"),
    "Укажите репозиторий GitHub (владелец/репозиторий) и повторите.": ("Enter the GitHub repository (owner/repository) and try again.", "Indique el repositorio de GitHub (propietario/repositorio) e inténtelo de nuevo."),
    "Проверяю обновления…": ("Checking for updates…", "Buscando actualizaciones…"),
    "Скачиваю обновление… 0%": ("Downloading update… 0%", "Descargando actualización… 0%"),
    "Устанавливаю обновление…": ("Installing update…", "Instalando actualización…"),
    "Обновление установлено.": ("Update installed.", "Actualización instalada."),
    "Обновление установлено.\nПерезапустить программу сейчас?": ("Update installed.\nRestart the program now?", "Actualización instalada.\n¿Reiniciar el programa ahora?"),
    "Закройте программу и запустите её снова вручную.": ("Close the program and start it again manually.", "Cierre el programa y vuelva a iniciarlo manualmente."),
    "Запускаю установщик…": ("Starting the installer…", "Iniciando el instalador…"),
    "Скачан установщик новой версии.\nПрограмма закроется, и откроется установщик. Продолжить?": ("The installer of the new version has been downloaded.\nThe program will close and the installer will open. Continue?", "Se descargó el instalador de la nueva versión.\nEl programa se cerrará y se abrirá el instalador. ¿Continuar?"),
    "\nУстановить сейчас?": ("\nInstall now?", "\n¿Instalar ahora?"),
    "Zip-архив": ("Zip archive", "Archivo zip"),
    "Выберите архив с новой версией": ("Select the archive with the new version", "Seleccione el archivo con la nueva versión"),
    # --- новые окна
    "Не удалось скачать голос.\nПроверьте интернет и попробуйте снова.\n\n": ("Could not download the voice.\nCheck your internet and try again.\n\n", "No se pudo descargar la voz.\nCompruebe su internet e inténtelo de nuevo.\n\n"),
}

# ---------------------------------------------------------------- шаблоны для строк с подставленными значениями
P = [
    (r"Значок на экране: (.*)", ("On-screen icon: {0}", "Icono en pantalla: {0}")),
    (r"(.+) — начать озвучку, ещё раз (.+) — пауза и это меню, двойное (.+) — перезапуск программы",
     ("{0} — start voicing, press {1} again — pause and this menu, double {2} — restart the program",
      "{0} — iniciar la voz, {1} otra vez — pausa y este menú, doble {2} — reiniciar el programa")),
    (r"Область субтитров: (\d+)×(\d+) пикс\. \(x=(-?\d+), y=(-?\d+)\)",
     ("Subtitle area: {0}×{1} px (x={2}, y={3})", "Zona de subtítulos: {0}×{1} px (x={2}, y={3})")),
    (r"Область выбрана: (.*)", ("Area selected: {0}", "Zona seleccionada: {0}")),
    (r"Язык озвучки: (.*) \(меняется на вкладке «Язык и перевод»\)",
     ("Voice language: {0} (changed on the “Language and translation” tab)", "Idioma de la voz: {0} (se cambia en la pestaña «Idioma y traducción»)")),
    (r"Скачать голос \(≈(\d+) МБ\)", ("Download voice (≈{0} MB)", "Descargar voz (≈{0} MB)")),
    (r"Скачиваю голос «(.*)»…", ("Downloading voice “{0}”…", "Descargando la voz «{0}»…")),
    (r"Не удалось скачать голос: (.*)", ("Could not download the voice: {0}", "No se pudo descargar la voz: {0}")),
    (r"Не удалось скачать голос\.\nПроверьте интернет и попробуйте снова\.\n\n(.*)", ("Could not download the voice.\nCheck your internet and try again.\n\n{0}", "No se pudo descargar la voz.\nCompruebe su internet e inténtelo de nuevo.\n\n{0}")),
    (r"Распознанный текст:\n\n(.*)", ("Recognized text:\n\n{0}", "Texto reconocido:\n\n{0}")),
    (r"Не удалось изменить автозапуск: (.*)", ("Could not change autostart: {0}", "No se pudo cambiar el inicio automático: {0}")),
    (r"Не удалось открыть папку: (.*)", ("Could not open the folder: {0}", "No se pudo abrir la carpeta: {0}")),
    (r"Для офлайн-озвучки нужно один раз скачать голос «(.*)»\.\nСкачать сейчас\?",
     ("For offline voicing you need to download the voice “{0}” once.\nDownload now?", "Para la voz sin conexión hay que descargar una vez la voz «{0}».\n¿Descargar ahora?")),
    (r"Произошла ошибка\. Подробности в файле:\n(.*)\n\n(.*)", ("An error occurred. Details in the file:\n{0}\n\n{1}", "Se produjo un error. Detalles en el archivo:\n{0}\n\n{1}")),
    (r"В Windows не установлено распознавание текста для выбранных языков\.\n\nОткройте вкладку «Язык и перевод» и нажмите пункт 1, либо в PowerShell от имени администратора выполните:\n(.*)\n\nЗатем перезапустите программу\.",
     ("Windows text recognition is not installed for the selected languages.\n\nOpen the “Language and translation” tab and press “Download the selected language pack”, or run in PowerShell as administrator:\n{0}\n\nThen restart the program.",
      "El reconocimiento de texto de Windows no está instalado para los idiomas elegidos.\n\nAbra la pestaña «Idioma y traducción» y pulse «Descargar el paquete de idioma seleccionado», o ejecute en PowerShell como administrador:\n{0}\n\nLuego reinicie el programa.")),
    (r"(.+): распознавание (✓|✗), (.+)", ("{0}: recognition {1}, {2}", "{0}: reconocimiento {1}, {2}")),
    (r"Команды для языков \((.*)\) скопированы в буфер обмена\.\n\n1\) Нажмите Win\+X и выберите «Терминал \(администратор\)»\.\n2\) Вставьте \(Ctrl\+V\) и нажмите Enter\. Дождитесь окончания\.\n3\) Перезапустите программу\.",
     ("Commands for languages ({0}) copied to the clipboard.\n\n1) Press Win+X and choose “Terminal (Admin)”.\n2) Paste (Ctrl+V) and press Enter. Wait for it to finish.\n3) Restart the program.",
      "Comandos para los idiomas ({0}) copiados al portapapeles.\n\n1) Pulse Win+X y elija «Terminal (administrador)».\n2) Pegue (Ctrl+V) y pulse Enter. Espere a que termine.\n3) Reinicie el programa.")),
    (r"Установлена версия: (.*)", ("Installed version: {0}", "Versión instalada: {0}")),
    (r"У вас последняя версия \((.*)\)\.", ("You have the latest version ({0}).", "Tiene la última versión ({0}).")),
    (r"Доступна новая версия: (.*)", ("New version available: {0}", "Nueva versión disponible: {0}")),
    (r"Доступна новая версия (.*)\.", ("New version {0} is available.", "Hay una nueva versión {0}.")),
    (r"Скачиваю обновление… (\d+)%", ("Downloading update… {0}%", "Descargando actualización… {0}%")),
    (r"Не удалось проверить обновления: (.*)", ("Could not check for updates: {0}", "No se pudo buscar actualizaciones: {0}")),
    (r"Не удалось обновить: (.*)", ("Could not update: {0}", "No se pudo actualizar: {0}")),
    (r"Обновлены файлы: (.*)", ("Updated files: {0}", "Archivos actualizados: {0}")),
    (r"Не удалось включить автозапуск: (.*)", ("Could not enable autostart: {0}", "No se pudo activar el inicio automático: {0}")),
    (r"Ошибка перевода: (.*)", ("Translation error: {0}", "Error de traducción: {0}")),
    (r"Ошибка воспроизведения: (.*)", ("Playback error: {0}", "Error de reproducción: {0}")),
    (r"Ошибка озвучки: (.*)", ("Voicing error: {0}", "Error de voz: {0}")),
    (r"Не удалось включить звук: (.*)", ("Could not turn on the sound: {0}", "No se pudo activar el sonido: {0}")),
    (r"Ошибка чтения субтитров: (.*)", ("Subtitle reading error: {0}", "Error al leer los subtítulos: {0}")),
    (r"Не удалось перезапустить: (.*)", ("Could not restart: {0}", "No se pudo reiniciar: {0}")),
    (r"Проверка работы: (.*)", ("Health check: {0}", "Comprobación de funcionamiento: {0}")),
    (r"Голос «(.*)» не сработал: (.*)", ("Voice “{0}” failed: {1}", "La voz «{0}» falló: {1}")),
    (r"Скачиваю языковой пакет (.*)", ("Downloading language pack {0}", "Descargando el paquete de idioma {0}")),
    (r"Готово: (.*)", ("Done: {0}", "Listo: {0}")),
    (r"Не удалось установить пакет (.*)", ("Could not install package {0}", "No se pudo instalar el paquete {0}")),
    (r"Не удалось получить список языковых пакетов \(нужен интернет\): (.*)", ("Could not get the list of language packs (internet required): {0}", "No se pudo obtener la lista de paquetes de idioma (requiere internet): {0}")),
    (r"Ошибка обновления: (.*)", ("Update error: {0}", "Error de actualización: {0}")),
    (r"Не удалось обновить программу\.\n\n(.*)", ("Could not update the program.\n\n{0}", "No se pudo actualizar el programa.\n\n{0}")),
    (r"Проверка обновлений: (.*)", ("Update check: {0}", "Búsqueda de actualizaciones: {0}")),
    (r"Язык: (.*)\n(.*)", ("Language: {0}\n{1}", "Idioma: {0}\n{1}")),
    (r"Список голосов (Piper|Edge) не обновлён: (.*)", ("The {0} voice list was not updated: {1}", "La lista de voces de {0} no se actualizó: {1}")),
    (r"(.*) — (.*), (мужской|женский)", ("{0} — {1}, {2}", "{0} — {1}, {2}")),
    (r"(.*) \(по умолчанию\)", ("{0} (default)", "{0} (predeterminada)")),
    ('(.*) — (мужской|женский) \\(нейросеть, офлайн\\)', ("{0} — {1} (neural network, offline)", "{0} — {1} (red neuronal, sin conexión)")),
    ('(.*) \\((.*), нейросеть, офлайн\\)', ("{0} ({1}, neural network, offline)", "{0} ({1}, red neuronal, sin conexión)")),
    (r"(.*) — (\d+)%", ("{0} — {1}%", "{0} — {1}%")),
    (r"Ошибка: (.*)", ("Error: {0}", "Error: {0}")),
    (r"Ошибка загрузки: (.*)", ("Download error: {0}", "Error de descarga: {0}")),
    (r"([\d.]+) с", ("{0} s", "{0} s")),
    (r"(.*)  ✓ скачан", ("{0}  ✓ downloaded", "{0}  ✓ descargada")),
    (r"(.*)  — нужно скачать", ("{0}  — needs download", "{0}  — hay que descargarla")),
    (r"Голос Piper загружен, готов к работе без интернета\.", ("Piper voice loaded, ready to work without internet.", "Voz Piper cargada, lista para funcionar sin internet.")),
    (r"Перевод (.+) → (.+) недоступен: установите языковые пакеты на вкладке «Язык и перевод»\. Оригинал на экране не закрывается и не озвучивается\.",
     ("Translation {0} → {1} is unavailable: download the language packs on the “Language and translation” tab. The original is not covered and not voiced.",
      "La traducción {0} → {1} no está disponible: descargue los paquetes de idioma en la pestaña «Idioma y traducción». El original no se tapa ni se lee.")),
    (r"Нет распознавания текста Windows для языка «(.*)»\.", ("No Windows text recognition for the language “{0}”.", "No hay reconocimiento de texto de Windows para el idioma «{0}».")),
]
_P = [(re.compile("^" + rx + "$", re.S), v) for rx, v in P]


def _load(code):
    """Таблицы перевода для языка меню: (словарь, [(regex, шаблон)], {русское название языка: название})."""
    from sv.translate import LANGS
    if code in _IDX:
        i = _IDX[code]
        d = {k: v[i] for k, v in D.items()}
        pats = [(re.compile("^" + rx + "$", re.S), v[i]) for rx, v in P]
        names = {info["name"]: (info["name_en"] if i == 0 else ES_NAMES.get(c, info["name_en"])) for c, info in LANGS.items()}
        if i == 1:
            names.update({LANGS[c]["name"]: n for c, n in zip(NEW, EXTRA_NAMES["es"]) if c in LANGS})
        return d, pats, names
    import importlib
    mod = importlib.import_module("sv.i18n_" + code)
    global _FB
    _FB = _load("en")
    pats = [(re.compile("^" + rx + "$", re.S), mod.P[rx]) for rx, _ in P if rx in mod.P]
    extra = dict(zip(NEW, EXTRA_NAMES.get(code, [])))
    names = {info["name"]: mod.NAMES.get(c) or extra.get(c) or info["name_en"] for c, info in LANGS.items()}
    return mod.D, pats, names


def set_lang(code):
    global _lang, _TAB
    _lang = code if code in [c for c, _ in UI_LANGS] else "ru"
    _TAB = None
    if _lang != "ru":
        try:
            _TAB = _load(_lang)
        except Exception:
            _lang = "ru"


def current():
    return _lang


def _grp(g, depth, tab):
    """Перевод подставляемого значения (например, названия языка); если в таблице нет - берём английский."""
    if depth >= 2 or not g or not re.search("[А-Яа-яЁё]", g):
        return g
    out = _t(g, depth + 1, tab)
    if out == g and _FB is not None and tab is not _FB:
        out = _t(g, depth + 1, _FB)
    return out


def _t(s, depth=0, tab=None):
    d, pats, names = tab or _TAB
    if s in d:
        return d[s]
    if s in names:
        return names[s]
    for rx, tpl in pats:
        m = rx.match(s)
        if m:
            groups = [_grp(g, depth, tab or _TAB) for g in m.groups()]
            return tpl.format(*groups).replace(" МБ", " MB")
    if "\n" in s and depth < 2:
        parts = s.split("\n")
        out = [_t(p, depth + 1) if p else p for p in parts]
        if out != parts:
            return "\n".join(out)
    return s


def T(s):
    """Перевести строку на выбранный язык меню (если перевода нет, возвращается как есть)."""
    if _lang == "ru" or not isinstance(s, str) or not re.search("[А-Яа-яЁё]", s):
        return s
    if not _TAB:
        return s
    out = _t(s)
    if out == s and _FB is not None and _lang not in ("en", "es"):
        out = _t(s, 0, _FB)                 # нет перевода на этот язык - показываем английский
    if out == s:
        m = re.match(r"^(\S{1,2}\s+)(\S.*)$", s, re.S)          # «🔊 Голос»: значок отдельно, переводится только название
        if m and not m.group(1)[0].isalnum():
            rest = _t(m.group(2))
            if rest == m.group(2) and _FB is not None and _lang not in ("en", "es"):
                rest = _t(m.group(2), 0, _FB)
            if rest != m.group(2):
                return m.group(1) + rest
    return out


def T_log(line):
    """Строка журнала вида '10:52:28 текст'."""
    if _lang == "ru":
        return line
    head, sep, tail = line.partition(" ")
    if sep and re.match(r"^\d\d:\d\d:\d\d$", head):
        return head + " " + T(tail)
    return T(line)


# ---------------------------------------------------------------- перехват tkinter
_installed = False


def install(code):
    set_lang(code)
    global _installed
    if _lang == "ru" or _installed:
        return
    _installed = True
    import tkinter as tk
    from tkinter import messagebox, ttk

    def tr_opts(d):
        if not isinstance(d, dict):
            return d
        d = dict(d)
        if isinstance(d.get("text"), str):
            d["text"] = T(d["text"])
        if isinstance(d.get("values"), (list, tuple)):
            d["values"] = [T(x) if isinstance(x, str) else x for x in d["values"]]
        return d

    orig_options = tk.Misc._options

    def _options(self, cnf, kw=None):
        if isinstance(self, tk.Canvas):          # текст плашки с переводом не трогаем
            return orig_options(self, cnf, kw)
        return orig_options(self, tr_opts(cnf), tr_opts(kw))

    tk.Misc._options = _options

    orig_set = tk.StringVar.set
    tk.StringVar.set = lambda self, v: orig_set(self, T(v))
    tk.StringVar.initialize = tk.StringVar.set

    orig_add = ttk.Notebook.add

    def add(self, child, **kw):
        return orig_add(self, child, **tr_opts(kw))

    ttk.Notebook.add = add

    orig_cb_set = ttk.Combobox.set
    ttk.Combobox.set = lambda self, v: orig_cb_set(self, T(v))

    orig_show = messagebox._show

    def _show(title=None, message=None, *a, **kw):
        return orig_show(T(title), T(message), *a, **kw)

    messagebox._show = _show


# ---------------------------------------------------------------- выбор языка при первом запуске
def ask_language():
    """Окно выбора языка меню при первом запуске (список языков). Возвращает код языка."""
    import locale
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Language / Язык / Idioma")
    root.resizable(False, False)
    result = {"code": "ru"}
    ttk.Label(root, text="Выберите язык меню · Choose the menu language · Elija el idioma",
              justify="center", font=("Segoe UI", 11)).pack(padx=24, pady=(18, 8))
    frame = ttk.Frame(root)
    frame.pack(padx=24)
    lb = tk.Listbox(frame, height=14, width=30, font=("Segoe UI", 12), exportselection=False, activestyle="none")
    sb = ttk.Scrollbar(frame, command=lb.yview)
    lb.configure(yscrollcommand=sb.set)
    lb.pack(side="left")
    sb.pack(side="right", fill="y")
    for _, name in UI_LANGS:
        lb.insert("end", name)
    try:
        sys_code = (locale.getdefaultlocale()[0] or "ru")[:2].lower()
    except Exception:
        sys_code = "ru"
    codes = [c for c, _ in UI_LANGS]
    start = codes.index(sys_code) if sys_code in codes else 0
    lb.selection_set(start)
    lb.see(start)

    def ok(_=None):
        sel = lb.curselection()
        result["code"] = codes[sel[0]] if sel else "ru"
        root.destroy()

    lb.bind("<Double-Button-1>", ok)
    lb.bind("<Return>", ok)
    ttk.Style().configure("Lang.TButton", font=("Segoe UI", 12, "bold"), padding=(20, 8))
    ttk.Button(root, text="OK", style="Lang.TButton", command=ok).pack(pady=14)
    lb.focus_set()
    root.update_idletasks()
    w, h = root.winfo_reqwidth(), root.winfo_reqheight()
    root.geometry(f"+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 3}")
    root.attributes("-topmost", True)
    root.protocol("WM_DELETE_WINDOW", ok)
    root.mainloop()
    return result["code"]
