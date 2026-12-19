"""Единая база языков Super Translation: один список для Video Translation и Subtitle Voice.
Добавили язык здесь — он появился везде: перевод (NLLB-200), озвучка, распознавание, чтение с экрана."""

# код: (название по-русски, родное название, английское, код NLLB, основной код языка Windows, голоса Edge [женский, мужской],
#       распознавание Windows, пакет Windows OCR, коды langdetect, фраза для проверки голоса)
TABLE = {
    'ru': ('Русский', 'Русский', 'Russian', 'rus_Cyrl', 0x19, ['ru-RU-SvetlanaNeural', 'ru-RU-DmitryNeural'], 'ru', 'ru-RU', ['ru'], 'Здравствуй, незнакомец. Это проверка голоса.'),
    'en': ('Английский', 'English', 'English', 'eng_Latn', 0x09, ['en-US-AriaNeural', 'en-US-GuyNeural'], 'en-US', 'en-US', ['en'], 'Hello, stranger. This is a voice test.'),
    'es': ('Испанский', 'Español', 'Spanish', 'spa_Latn', 0x0A, ['es-ES-ElviraNeural', 'es-ES-AlvaroNeural'], 'es-ES', 'es-ES', ['es'], 'Hola, forastero. Esto es una prueba de voz.'),
    'de': ('Немецкий', 'Deutsch', 'German', 'deu_Latn', 0x07, ['de-DE-KatjaNeural', 'de-DE-ConradNeural'], 'de-DE', 'de-DE', ['de'], 'Hallo, Fremder. Das ist ein Stimmtest.'),
    'fr': ('Французский', 'Français', 'French', 'fra_Latn', 0x0C, ['fr-FR-DeniseNeural', 'fr-FR-HenriNeural'], 'fr-FR', 'fr-FR', ['fr'], 'Bonjour, étranger. Ceci est un test de voix.'),
    'it': ('Итальянский', 'Italiano', 'Italian', 'ita_Latn', 0x10, ['it-IT-ElsaNeural', 'it-IT-DiegoNeural'], 'it-IT', 'it-IT', ['it'], 'Ciao, straniero. Questo è un test della voce.'),
    'pt': ('Португальский', 'Português', 'Portuguese', 'por_Latn', 0x16, ['pt-BR-FranciscaNeural', 'pt-BR-AntonioNeural'], 'pt-BR', 'pt-BR', ['pt'], 'Olá, estranho. Isto é um teste de voz.'),
    'pl': ('Польский', 'Polski', 'Polish', 'pol_Latn', 0x15, ['pl-PL-ZofiaNeural', 'pl-PL-MarekNeural'], 'pl-PL', 'pl-PL', ['pl'], 'Witaj, nieznajomy. To jest test głosu.'),
    'tr': ('Турецкий', 'Türkçe', 'Turkish', 'tur_Latn', 0x1F, ['tr-TR-EmelNeural', 'tr-TR-AhmetNeural'], 'tr-TR', 'tr-TR', ['tr'], 'Merhaba, yabancı. Bu bir ses testidir.'),
    'uk': ('Украинский', 'Українська', 'Ukrainian', 'ukr_Cyrl', 0x22, ['uk-UA-PolinaNeural', 'uk-UA-OstapNeural'], 'uk-UA', 'uk-UA', ['uk'], 'Привіт, незнайомцю. Це перевірка голосу.'),
    'cs': ('Чешский', 'Čeština', 'Czech', 'ces_Latn', 0x05, ['cs-CZ-VlastaNeural', 'cs-CZ-AntoninNeural'], 'cs-CZ', 'cs-CZ', ['cs'], 'Ahoj, cizinče. Toto je test hlasu.'),
    'nl': ('Нидерландский', 'Nederlands', 'Dutch', 'nld_Latn', 0x13, ['nl-NL-ColetteNeural', 'nl-NL-MaartenNeural'], 'nl-NL', 'nl-NL', ['nl'], 'Hallo, vreemdeling. Dit is een stemtest.'),
    'sv': ('Шведский', 'Svenska', 'Swedish', 'swe_Latn', 0x1D, ['sv-SE-SofieNeural', 'sv-SE-MattiasNeural'], 'sv-SE', 'sv-SE', ['sv'], 'Hej, främling. Det här är ett rösttest.'),
    'da': ('Датский', 'Dansk', 'Danish', 'dan_Latn', 0x06, ['da-DK-ChristelNeural', 'da-DK-JeppeNeural'], 'da-DK', 'da-DK', ['da'], 'Hej, fremmede. Dette er en stemmetest.'),
    'fi': ('Финский', 'Suomi', 'Finnish', 'fin_Latn', 0x0B, ['fi-FI-NooraNeural', 'fi-FI-HarriNeural'], 'fi-FI', 'fi-FI', ['fi'], 'Hei, vieras. Tämä on äänitesti.'),
    'nb': ('Норвежский', 'Norsk', 'Norwegian', 'nob_Latn', 0x14, ['nb-NO-PernilleNeural', 'nb-NO-FinnNeural'], 'nb-NO', 'nb-NO', ['no'], 'Hei, fremmed. Dette er en stemmetest.'),
    'hu': ('Венгерский', 'Magyar', 'Hungarian', 'hun_Latn', 0x0E, ['hu-HU-NoemiNeural', 'hu-HU-TamasNeural'], 'hu-HU', 'hu-HU', ['hu'], 'Szia, idegen. Ez egy hangteszt.'),
    'ro': ('Румынский', 'Română', 'Romanian', 'ron_Latn', 0x18, ['ro-RO-AlinaNeural', 'ro-RO-EmilNeural'], 'ro-RO', 'ro-RO', ['ro'], 'Salut, străine. Acesta este un test vocal.'),
    'bg': ('Болгарский', 'Български', 'Bulgarian', 'bul_Cyrl', 0x02, ['bg-BG-KalinaNeural', 'bg-BG-BorislavNeural'], 'bg-BG', 'bg-BG', ['bg'], 'Здравей, непознати. Това е тест на гласа.'),
    'el': ('Греческий', 'Ελληνικά', 'Greek', 'ell_Grek', 0x08, ['el-GR-AthinaNeural', 'el-GR-NestorasNeural'], 'el-GR', 'el-GR', ['el'], 'Γεια σου, ξένε. Αυτή είναι μια δοκιμή φωνής.'),
    'sk': ('Словацкий', 'Slovenčina', 'Slovak', 'slk_Latn', 0x1B, ['sk-SK-ViktoriaNeural', 'sk-SK-LukasNeural'], 'sk-SK', 'sk-SK', ['sk'], 'Ahoj, cudzinec. Toto je test hlasu.'),
    'hr': ('Хорватский', 'Hrvatski', 'Croatian', 'hrv_Latn', 0x1A, ['hr-HR-GabrijelaNeural', 'hr-HR-SreckoNeural'], 'hr-HR', 'hr-HR', ['hr'], 'Bok, strancu. Ovo je test glasa.'),
    'sl': ('Словенский', 'Slovenščina', 'Slovenian', 'slv_Latn', 0x24, ['sl-SI-PetraNeural', 'sl-SI-RokNeural'], 'sl-SI', 'sl-SI', ['sl'], 'Živjo, tujec. To je test glasu.'),
    'ar': ('Арабский', 'العربية', 'Arabic', 'arb_Arab', 0x01, ['ar-SA-ZariyahNeural', 'ar-SA-HamedNeural'], 'ar-SA', 'ar-SA', ['ar'], 'مرحبا أيها الغريب. هذا اختبار للصوت.'),
    'ja': ('Японский', '日本語', 'Japanese', 'jpn_Jpan', 0x11, ['ja-JP-NanamiNeural', 'ja-JP-KeitaNeural'], 'ja-JP', 'ja-JP', ['ja'], 'こんにちは、見知らぬ人。これは音声テストです。'),
    'ko': ('Корейский', '한국어', 'Korean', 'kor_Hang', 0x12, ['ko-KR-SunHiNeural', 'ko-KR-InJoonNeural'], 'ko-KR', 'ko-KR', ['ko'], '안녕하세요, 낯선 사람. 음성 테스트입니다.'),
    'zh': ('Китайский (упрощённый)', '中文', 'Chinese', 'zho_Hans', 0x04, ['zh-CN-XiaoxiaoNeural', 'zh-CN-YunxiNeural'], 'zh-Hans-CN', 'zh-CN', ['zh-cn', 'zh-tw'], '你好，陌生人。这是语音测试。'),
    'hi': ('Хинди', 'हिन्दी', 'Hindi', 'hin_Deva', 0x39, ['hi-IN-SwaraNeural', 'hi-IN-MadhurNeural'], None, None, ['hi'], 'नमस्ते, अजनबी। यह आवाज़ का परीक्षण है।'),
    'id': ('Индонезийский', 'Bahasa Indonesia', 'Indonesian', 'ind_Latn', 0x21, ['id-ID-GadisNeural', 'id-ID-ArdiNeural'], None, None, ['id'], 'Halo, orang asing. Ini adalah tes suara.'),
    'he': ('Иврит', 'עברית', 'Hebrew', 'heb_Hebr', 0x0D, ['he-IL-HilaNeural', 'he-IL-AvriNeural'], None, None, ['he'], 'שלום, זר. זוהי בדיקת קול.'),
    'th': ('Тайский', 'ไทย', 'Thai', 'tha_Thai', 0x1E, ['th-TH-PremwadeeNeural', 'th-TH-NiwatNeural'], None, None, ['th'], 'สวัสดี คนแปลกหน้า นี่คือการทดสอบเสียง'),
    'vi': ('Вьетнамский', 'Tiếng Việt', 'Vietnamese', 'vie_Latn', 0x2A, ['vi-VN-HoaiMyNeural', 'vi-VN-NamMinhNeural'], None, None, ['vi'], 'Xin chào, người lạ. Đây là bài kiểm tra giọng nói.'),
    'ca': ('Каталанский', 'Català', 'Catalan', 'cat_Latn', 0x03, ['ca-ES-JoanaNeural', 'ca-ES-EnricNeural'], None, None, ['ca'], 'Hola, foraster. Aquesta és una prova de veu.'),
    'et': ('Эстонский', 'Eesti', 'Estonian', 'est_Latn', 0x25, ['et-EE-AnuNeural', 'et-EE-KertNeural'], None, None, ['et'], 'Tere, võõras. See on hääle test.'),
    'fa': ('Персидский', 'فارسی', 'Persian', 'pes_Arab', 0x29, ['fa-IR-DilaraNeural', 'fa-IR-FaridNeural'], None, None, ['fa'], 'سلام، غریبه. این یک آزمایش صدا است.'),
    'lt': ('Литовский', 'Lietuvių', 'Lithuanian', 'lit_Latn', 0x27, ['lt-LT-OnaNeural', 'lt-LT-LeonasNeural'], None, None, ['lt'], 'Sveikas, nepažįstamasis. Tai balso testas.'),
    'lv': ('Латышский', 'Latviešu', 'Latvian', 'lvs_Latn', 0x26, ['lv-LV-EveritaNeural', 'lv-LV-NilsNeural'], None, None, ['lv'], 'Sveiki, svešiniek. Šis ir balss tests.'),
    'ms': ('Малайский', 'Bahasa Melayu', 'Malay', 'zsm_Latn', 0x3E, ['ms-MY-YasminNeural', 'ms-MY-OsmanNeural'], None, None, [], 'Helo, orang asing. Ini ialah ujian suara.'),
    'sq': ('Албанский', 'Shqip', 'Albanian', 'als_Latn', 0x1C, ['sq-AL-AnilaNeural', 'sq-AL-IlirNeural'], None, None, ['sq'], 'Përshëndetje, i huaj. Ky është një test zëri.'),
    'ga': ('Ирландский', 'Gaeilge', 'Irish', 'gle_Latn', 0x3C, ['ga-IE-OrlaNeural', 'ga-IE-ColmNeural'], None, None, [], 'Dia duit, a strainséir. Is tástáil gutha é seo.'),
    'az': ('Азербайджанский', 'Azərbaycan', 'Azerbaijani', 'azj_Latn', 0x2C, ['az-AZ-BanuNeural', 'az-AZ-BabekNeural'], None, None, [], 'Salam, yad adam. Bu səs testidir.'),
    'ur': ('Урду', 'اردو', 'Urdu', 'urd_Arab', 0x20, ['ur-PK-GulNeural', 'ur-PK-AsadNeural'], None, None, ['ur'], 'ہیلو، اجنبی۔ یہ آواز کا ٹیسٹ ہے۔'),
    'tl': ('Филиппинский', 'Filipino', 'Filipino', 'tgl_Latn', 0x64, ['fil-PH-BlessicaNeural', 'fil-PH-AngeloNeural'], None, None, ['tl'], 'Kumusta, estranghero. Ito ay isang pagsubok ng boses.'),
    'sr': ('Сербский', 'Српски', 'Serbian', 'srp_Cyrl', 0x1A, ['sr-RS-SophieNeural', 'sr-RS-NicholasNeural'], None, None, [], 'Здраво, странче. Ово је тест гласа.'),
}

# код языка -> код Whisper (распознавание речи) и обратно
WHISPER_CODE = {"nb": "no"}
WHISPER_BACK = {"no": "nb", "iw": "he", "jw": "id"}
NO_WHISPER = {"ga"}            # Whisper не распознаёт ирландский: на него можно переводить и озвучивать, но не слушать


def vt_langs(old=None):
    """Словарь языков в формате Video Translation: код -> (название, код NLLB, код Windows, голоса Edge).
    Языки, которые уже были в программе, сохраняют прежние названия и голоса (old)."""
    out = dict(old or {})
    for code, t in TABLE.items():
        if code not in out:
            out[code] = (t[1], t[3], t[4], list(t[5]))
    return out


def sv_langs():
    """Словарь языков в формате Subtitle Voice."""
    out = {}
    for code, t in TABLE.items():
        out[code] = {"name": t[0], "name_en": t[2], "ocr": t[6], "cap": t[7], "argos": code, "nllb": t[3],
                     "edge": t[5][1], "detect": t[8], "sample": t[9]}
    return out
