"""Khayal's WhatsApp booking conversation (Egyptian Arabic + English).

Pure logic, no I/O: `handle_message()` takes the customer's current state
plus their new message and returns the replies to send, the new state, and
(once the customer confirms) a booking to save. The webhook route does the
database and WhatsApp API work around it.

The conversation is deliberately calm: short messages, one question at a
time, tappable buttons, and the full details of a service only when the
customer asks for that service.

    menu ─┬─ تمرين وكورسات ─▶ level (مبتدئ / القدرة والتحمل) ─┐
          ├─ ركوب خيل ──────────────────────────────────────────┼─▶ details ─"احجز"─▶ package? ─▶ name
          └─ رحلات ─────────────────────────────────────────────┘
    name ─▶ day ─▶ time (skipped when fixed) ─▶ people ─▶ summary ─"تأكيد"─▶ saved as pending

At any point: "القائمة" / "menu" goes back to the menu, "إلغاء" / "cancel"
drops the booking in progress, and "موظف" / "staff" hands the chat to a
person.

Service details and prices live in SERVICES below: edit them there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

MAX_DAYS_AHEAD = 60
HANDOFF_HOURS = 12

# Button ids (stable, language independent).
BTN_TRAINING = "training"
BTN_STAFF = "staff"
BTN_MENU = "menu"
BTN_BOOK = "book_now"
BTN_TODAY = "date_today"
BTN_TOMORROW = "date_tomorrow"
BTN_NEXT_WEEKDAY = "date_next_weekday"
BTN_YES = "confirm_yes"
BTN_EDIT = "confirm_edit"
BTN_CANCEL = "confirm_cancel"


@dataclass
class BotSettings:
    business_name: str = "Khayal"
    business_name_ar: str = "خيال"
    contact_phone: str = ""  # digits, international format, e.g. 201001692749
    opening_hours: str = ""
    location: str = ""
    max_party_size: int = 20


@dataclass
class Reply:
    text: str
    buttons: list[tuple[str, str]] | None = None


@dataclass
class Result:
    state: str
    data: dict
    lang: str
    replies: list[Reply] = field(default_factory=list)
    reservation: dict | None = None
    handoff_requested: bool = False


# ---------------------------------------------------------------------------
# Services — what Khayal offers. Edit details/prices here.
# ---------------------------------------------------------------------------
#
# title      button / summary label (WhatsApp buttons: max 20 characters)
# details    sent once, when the customer picks the service
# packages   optional choices asked right after "احجز" (id, label)
# weekday    optional: only this weekday can be booked (0 = Monday … 5 = Saturday)
# time       optional fixed start time; the time question is then skipped
# more_info  optional: add "want to know more? call us on <contact number>"

SERVICES = {
    "beginner": {
        "title": {"ar": "تمرين مبتدئين", "en": "Beginner training"},
        "details": {
            "ar": (
                "🌱 مستوى «Zero to Hero» — من الصفر\n\n"
                "📍 جنب الأهرامات: ٤ سيشن — ٢٠٠٠ جنيه\n"
                "📍 مدينتي (Level One): ٤ سيشن — ٢٥٠٠ جنيه، أو ٨ سيشن — ٣٥٠٠ جنيه\n\n"
                "📅 متاح كل يوم، وبنظبط الميعاد معاك قبلها\n"
                "🧒 الأطفال من سن ٥ سنين"
            ),
            "en": (
                "🌱 \"Zero to Hero\" — from scratch\n\n"
                "📍 By the Pyramids: 4 sessions — 2000 EGP\n"
                "📍 Madinaty (Level One): 4 sessions — 2500 EGP, or 8 sessions — 3500 EGP\n\n"
                "📅 Available every day, we arrange the time with you\n"
                "🧒 Kids from age 5"
            ),
        },
        "packages": [
            ("pyramids_4", {"ar": "الأهرامات ٤ سيشن", "en": "Pyramids 4 sessions"}),
            ("madinaty_4", {"ar": "مدينتي ٤ سيشن", "en": "Madinaty 4 sessions"}),
            ("madinaty_8", {"ar": "مدينتي ٨ سيشن", "en": "Madinaty 8 sessions"}),
        ],
    },
    "endurance": {
        "title": {"ar": "القدرة والتحمل", "en": "Endurance"},
        "details": {
            "ar": (
                "🏇 القدرة والتحمل — لو بتعرف تروت وكانتر\n\n"
                "📅 كل سبت الساعة ٨ الصبح\n"
                "💰 ٤ سيشن — ٤٥٠٠ جنيه، أو السيشن — ١٥٠٠ جنيه"
            ),
            "en": (
                "🏇 Endurance — if you can already trot and canter\n\n"
                "📅 Every Saturday at 8 AM\n"
                "💰 4 sessions — 4500 EGP, or 1500 EGP per session"
            ),
        },
        "packages": [
            ("endurance_4", {"ar": "٤ سيشن", "en": "4 sessions"}),
            ("endurance_1", {"ar": "سيشن واحدة", "en": "Single session"}),
        ],
        "weekday": 5,
        "time": "08:00",
    },
    "ride": {
        "title": {"ar": "ركوب خيل", "en": "Horse riding"},
        "details": {
            "ar": (
                "🐎 ركوب خيل حر\n\n"
                "💰 بيبدأ من ٥٠٠ جنيه، وفيه ٨٠٠ و ١٥٠٠ جنيه\n"
                "على حسب الوقت والحصان"
            ),
            "en": (
                "🐎 Free horse riding\n\n"
                "💰 From 500 EGP, with 800 and 1500 EGP options\n"
                "depending on the time and the horse"
            ),
        },
        "more_info": True,
    },
    "trip": {
        "title": {"ar": "رحلات خيل", "en": "Horse trips"},
        "details": {
            "ar": (
                "🏜️ رحلات خيل في مصر\n\n"
                "📍 جوه الأهرامات\n"
                "📍 الفيوم\n"
                "📍 راس سدر\n\n"
                "وإحنا بنظبط الرحلة معاك على حسب اللي يناسبك"
            ),
            "en": (
                "🏜️ Horse trips in Egypt\n\n"
                "📍 Inside the Pyramids area\n"
                "📍 Fayoum\n"
                "📍 Ras Sudr\n\n"
                "We arrange each trip with you to suit you"
            ),
        },
        "more_info": True,
    },
}

# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

T = {
    "welcome": {
        "ar": "أهلاً بيك في {name} 🐎\nتحب تعرف عن إيه؟",
        "en": "Welcome to {name} 🐎\nWhat would you like to know about?",
    },
    "welcome_footer": {
        "ar": "ولو حابب تكلم حد من الفريق، اكتب «موظف».",
        "en": "To talk to someone from the team, type \"staff\".",
    },
    "btn_training": {"ar": "تمرين وكورسات", "en": "Training"},
    "btn_ride": {"ar": "ركوب خيل", "en": "Horse riding"},
    "btn_trip": {"ar": "رحلات", "en": "Trips"},
    "ask_level": {"ar": "حلو 🐎 إنت مستواك إيه؟", "en": "Great 🐎 What's your level?"},
    "btn_beginner": {"ar": "مبتدئ", "en": "Beginner"},
    "btn_endurance": {"ar": "القدرة والتحمل", "en": "Endurance"},
    "btn_menu": {"ar": "القائمة", "en": "Menu"},
    "btn_book": {"ar": "احجز", "en": "Book"},
    "book_question": {"ar": "تحب نحجزلك؟", "en": "Would you like to book?"},
    "ask_package": {"ar": "تمام 👌 تحب أنهي باقة؟", "en": "Sure 👌 Which package would you like?"},
    "pick_button": {"ar": "اختار من الاختيارات اللي تحت 👇", "en": "Please pick one of the options below 👇"},
    "ask_name": {"ar": "الحجز يبقى باسم مين؟", "en": "What name should the booking be under?"},
    "bad_name": {"ar": "اكتبلي الاسم من فضلك 🙏", "en": "Please send the name 🙏"},
    "ask_date": {
        "ar": "أهلاً يا {customer} 😊\nتحب تيجي يوم إيه؟ (مثلاً بكرة، الجمعة، أو ١٥/١٢)",
        "en": "Nice to meet you, {customer} 😊\nWhich day suits you? (e.g. tomorrow, Friday or 15/12)",
    },
    "ask_date_weekday": {
        "ar": "أهلاً يا {customer} 😊\nالتمرين ده يوم {weekday} بس. أنهي {weekday}؟",
        "en": "Nice to meet you, {customer} 😊\nThis one runs on {weekday}s only. Which {weekday}?",
    },
    "btn_today": {"ar": "النهارده", "en": "Today"},
    "btn_tomorrow": {"ar": "بكرة", "en": "Tomorrow"},
    "btn_next_weekday": {"ar": "{weekday} الجاي", "en": "Next {weekday}"},
    "bad_date": {
        "ar": "معلش مفهمتش التاريخ 🙏 اكتبه كده: ١٥/١٢ أو «بكرة» أو «الجمعة».",
        "en": "Sorry, I couldn't read that date 🙏 Try 15/12, \"tomorrow\" or \"Friday\".",
    },
    "wrong_weekday": {"ar": "التمرين ده يوم {weekday} بس 🙏 اختار يوم {weekday}.", "en": "This one is on {weekday}s only 🙏 Please pick a {weekday}."},
    "past_date": {"ar": "اليوم ده عدّى 🙂 اختار يوم جاي.", "en": "That day has passed 🙂 Please pick an upcoming day."},
    "far_date": {
        "ar": "بنحجز لحد {days} يوم قدام بس. اختار تاريخ أقرب 🙏",
        "en": "We book up to {days} days ahead. Please pick an earlier date 🙏",
    },
    "ask_time": {"ar": "تمام، {date} 👍\nتحب الساعة كام؟ (مثلاً ٤ العصر)", "en": "{date} 👍\nWhat time suits you? (e.g. 4 pm)"},
    "bad_time": {"ar": "اكتب الوقت كده: ٤ العصر، ١٠ الصبح، أو 16:00", "en": "Please send a time like 4 pm, 10 am or 16:00"},
    "past_time": {"ar": "الوقت ده عدّى النهارده 🙂 اختار وقت بعد كده.", "en": "That time has passed today 🙂 Please pick a later time."},
    "ask_people": {"ar": "هتكونوا كام فرد؟", "en": "How many people?"},
    "bad_people": {"ar": "اكتب عدد الأفراد كرقم من ١ لـ {max}.", "en": "Please send the number of people (1 to {max})."},
    "too_many_people": {
        "ar": "للمجموعات أكبر من {max} فرد، اكتب «موظف» وحد من الفريق هيظبطلك 🙏",
        "en": "For groups larger than {max}, type \"staff\" and the team will arrange it 🙏",
    },
    "summary": {
        "ar": "خلّيني أراجع معاك 📋\n\n🐎 {service}\n👤 {customer}\n📅 {date}\n🕘 {time}\n👥 عدد الأفراد: {people}\n\nكله تمام؟",
        "en": "Let me check with you 📋\n\n🐎 {service}\n👤 {customer}\n📅 {date}\n🕘 {time}\n👥 People: {people}\n\nAll correct?",
    },
    "btn_yes": {"ar": "تأكيد ✅", "en": "Confirm ✅"},
    "btn_edit": {"ar": "تعديل ✏️", "en": "Edit ✏️"},
    "btn_cancel": {"ar": "إلغاء", "en": "Cancel"},
    "confirm_hint": {"ar": "اضغط «تأكيد» أو «تعديل» أو «إلغاء» 👇", "en": "Tap Confirm, Edit or Cancel 👇"},
    "received": {
        "ar": "تمام، طلبك وصلنا ✅\nهنراجع المواعيد ونبعتلك التأكيد قريب.",
        "en": "Done, we've got your request ✅\nWe'll check availability and send you a confirmation soon.",
    },
    "more_info": {"ar": "عايز تعرف أكتر؟ كلّمنا على {phone} 📞", "en": "Want to know more? Call us on {phone} 📞"},
    "call_us": {"ar": "ولو محتاج أي حاجة كلّمنا على {phone} 📞", "en": "If you need anything, call us on {phone} 📞"},
    "cancelled": {"ar": "تمام، لغينا الطلب. إحنا موجودين في أي وقت 🐎", "en": "Okay, cancelled. We're here whenever you need us 🐎"},
    "info": {
        "ar": "🕘 المواعيد:\n{hours}\n\n📍 العنوان:\n{location}",
        "en": "🕘 Opening hours:\n{hours}\n\n📍 Location:\n{location}",
    },
    "info_missing": {"ar": "هنبعتهالك قريب", "en": "Coming soon"},
    "handoff": {
        "ar": "تمام 🙏 حد من فريق {name} هيرد عليك هنا في أقرب وقت.",
        "en": "Sure 🙏 Someone from the {name} team will reply here shortly.",
    },
    "handoff_back": {"ar": "(وللرجوع للقائمة اكتب «القائمة»)", "en": "(Type \"menu\" to go back to the menu)"},
    "status_confirmed": {
        "ar": "حجزك اتأكد ✅\n\n🐎 {service}\n📅 {date}\n🕘 {time}\n👥 عدد الأفراد: {people}\n\nمستنيينك في {name}!",
        "en": "Your booking is confirmed ✅\n\n🐎 {service}\n📅 {date}\n🕘 {time}\n👥 People: {people}\n\nSee you at {name}!",
    },
    "status_declined": {
        "ar": "معلش 🙏 الميعاد ده ({date} — {time}) مش متاح.\nاكتب «احجز» ونختار ميعاد تاني.",
        "en": "Sorry 🙏 that slot ({date} — {time}) isn't available.\nType \"book\" to choose another time.",
    },
}

AR_WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
EN_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
EN_WEEKDAYS_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def t(key: str, lang: str, **kwargs) -> str:
    return T[key][lang].format(**kwargs)


def weekday_name(weekday: int, lang: str) -> str:
    return (AR_WEEKDAYS if lang == "ar" else EN_WEEKDAYS_FULL)[weekday]


def format_phone(digits: str) -> str:
    """201001692749 -> +20 100 169 2749 (Egyptian grouping), else +digits."""

    digits = re.sub(r"\D", "", digits or "")
    if digits.startswith("20") and len(digits) == 12:
        return f"+20 {digits[2:5]} {digits[5:8]} {digits[8:]}"
    return f"+{digits}" if digits else ""


def service_label(service: str, package: str | None, lang: str) -> str:
    info = SERVICES[service]
    label = info["title"][lang]
    for package_id, names in info.get("packages", []):
        if package_id == package:
            label += f" — {names[lang]}"
    return label


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ARABIC_LETTER = re.compile(r"[؀-ۿ]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")


def normalize(text: str) -> str:
    """Lowercase, Western digits, unify alef/ya/ta-marbuta variants, trim."""

    text = (text or "").translate(_DIGITS).strip().lower()
    text = re.sub("[إأآ]", "ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه")
    text = re.sub("[ً-ْ]", "", text)  # tashkeel
    return text


def detect_lang(text: str, fallback: str) -> str:
    if _ARABIC_LETTER.search(text or ""):
        return "ar"
    if _LATIN_LETTER.search(text or ""):
        return "en"
    return fallback


def _has_any(text: str, words: list[str]) -> bool:
    return any(word in text for word in words)



TODAY_WORDS = ["today", "tonight", "اليوم", "الليله"]
TOMORROW_WORDS = ["tomorrow", "tmrw", "بكره", "بكرا", "بكرة", "غدا", "باكر", "بعد بكره"]

_EN_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_AR_DAYS = ["اثنين", "ثلاثاء", "اربعاء", "خميس", "جمعه", "سبت", "احد"]


def parse_date(text: str, today: date) -> date | None:
    text = normalize(text)
    if not text:
        return None

    if "بعد بكره" in text or "بعد بكرا" in text or "day after tomorrow" in text:
        return today + timedelta(days=2)
    if _has_any(text, TOMORROW_WORDS):
        return today + timedelta(days=1)
    if _has_any(text, TODAY_WORDS):
        return today

    for weekday, (en, ar) in enumerate(zip(_EN_DAYS, _AR_DAYS)):
        if en in text or en[:3] == text[:3] and len(text) <= 4 or ar in text:
            return today + timedelta(days=(weekday - today.weekday()) % 7)

    match = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", text)
    if match:
        year, month, day = (int(g) for g in match.groups())
        return _safe_date(year, month, day)

    # Day first (15/11, 15-11-2026, 15.11.26) — the common format in the region.
    match = re.search(r"\b(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{2,4}))?\b", text)
    if match:
        day, month = int(match.group(1)), int(match.group(2))
        if match.group(3):
            year = int(match.group(3))
            year = year + 2000 if year < 100 else year
            return _safe_date(year, month, day)
        candidate = _safe_date(today.year, month, day)
        if candidate and candidate < today:
            candidate = _safe_date(today.year + 1, month, day)
        return candidate

    return None


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


_PM_WORDS = ["pm", "p.m", "م", "مساء", "مسا", "بالليل", "ليلا", "العصر", "الظهر", "بليل"]
_AM_WORDS = ["am", "a.m", "ص", "صباحا", "الصبح", "صباح", "الفجر"]


def parse_time(text: str) -> str | None:
    """Return "HH:MM" (24h). Without am/pm, 1–11 is read as evening — the
    summary shows the result so the customer can correct it."""

    text = normalize(text)
    match = re.search(r"(\d{1,2})(?:\s*[:.]\s*(\d{2}))?", text)
    if not match:
        if _has_any(text, ["noon", "الظهر"]):
            return "12:00"
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    rest = " " + text[match.end():] + " "
    is_pm = _has_any(rest, [f" {w}" for w in _PM_WORDS]) or re.search(r"\d\s*(pm|م)\b", text)
    is_am = _has_any(rest, [f" {w}" for w in _AM_WORDS]) or re.search(r"\d\s*(am|ص)\b", text)

    if minute > 59 or hour > 23:
        return None
    if hour <= 12:
        if is_am:
            hour = 0 if hour == 12 else hour
        elif is_pm or (1 <= hour <= 11):
            hour = hour if hour == 12 else hour + 12
    return f"{hour:02d}:{minute:02d}"


_GUEST_WORDS = {
    "واحد": 1, "شخص": 1, "لحالي": 1, "one": 1, "just me": 1,
    "شخصين": 2, "اثنين": 2, "اثنان": 2, "ثنين": 2, "two": 2, "couple": 2,
    "ثلاثه": 3, "three": 3, "اربعه": 4, "four": 4, "خمسه": 5, "five": 5,
    "سته": 6, "six": 6, "سبعه": 7, "seven": 7, "ثمانيه": 8, "eight": 8,
    "تسعه": 9, "nine": 9, "عشره": 10, "ten": 10,
}


def parse_guests(text: str) -> int | None:
    text = normalize(text)
    match = re.search(r"\d+", text)
    if match:
        return int(match.group())
    # Longest phrase first so "شخصين" wins over "شخص".
    for word in sorted(_GUEST_WORDS, key=len, reverse=True):
        if word in text:
            return _GUEST_WORDS[word]
    return None


def format_date(iso: str, lang: str) -> str:
    d = date.fromisoformat(iso)
    weekday = (AR_WEEKDAYS if lang == "ar" else EN_WEEKDAYS)[d.weekday()]
    return f"{weekday} {d.day:02d}/{d.month:02d}/{d.year}"


def format_time(hhmm: str, lang: str) -> str:
    hour, minute = (int(x) for x in hhmm.split(":"))
    suffix = ("ص" if hour < 12 else "م") if lang == "ar" else ("AM" if hour < 12 else "PM")
    return f"{(hour % 12) or 12}:{minute:02d} {suffix}"


# Words that route the conversation (compared after normalize()).
STAFF_WORDS = ["staff", "human", "agent", "موظف", "حد من الفريق", "خدمه العملاء", "اكلم حد"]
MENU_WORDS = ["menu", "start", "القائمه", "قائمه", "البدايه", "رجوع"]
CANCEL_WORDS = ["cancel", "stop", "الغاء", "الغي", "وقف"]
YES_WORDS = ["yes", "yep", "ok", "okay", "confirm", "correct", "نعم", "اه", "ايوه", "ايوا", "تمام", "اكيد", "صح", "تاكيد", "موافق", "ماشي"]
EDIT_WORDS = ["edit", "change", "no", "تعديل", "عدل", "غير", "لا"]
BOOK_WORDS = ["book", "reserv", "حجز", "احجز", "عايز احجز"]
TRAINING_WORDS = ["train", "course", "lesson", "تمرين", "تدريب", "كورس", "اتعلم", "بندرب"]
BEGINNER_WORDS = ["beginner", "zero", "first time", "مبتدئ", "مبتدا", "من الصفر", "اول مره", "اطفال", "kid"]
ENDURANCE_WORDS = ["endurance", "canter", "trot", "القدره", "التحمل", "كانتر", "تروت"]
RIDE_WORDS = ["ride", "riding", "ركوب", "اركب", "رکوب"]
TRIP_WORDS = ["trip", "tour", "رحله", "رحلات", "سفاري"]
INFO_WORDS = ["hour", "open", "location", "address", "where", "موقع", "عنوان", "مواعيد", "فين", "مكان"]


# ---------------------------------------------------------------------------
# Conversation
# ---------------------------------------------------------------------------


def _with_phone(text: str, lang: str, settings: BotSettings) -> str:
    if settings.contact_phone:
        return text + "\n" + t("call_us", lang, phone=format_phone(settings.contact_phone))
    return text


def _name(lang: str, settings: BotSettings) -> str:
    return settings.business_name_ar if lang == "ar" and settings.business_name_ar else settings.business_name


def menu_reply(lang: str, settings: BotSettings) -> Reply:
    return Reply(
        t("welcome", lang, name=_name(lang, settings)) + "\n\n" + t("welcome_footer", lang),
        [(BTN_TRAINING, t("btn_training", lang)), ("ride", t("btn_ride", lang)), ("trip", t("btn_trip", lang))],
    )


def info_reply(lang: str, settings: BotSettings) -> Reply:
    missing = t("info_missing", lang)
    text = t("info", lang, hours=settings.opening_hours or missing, location=settings.location or missing)
    return Reply(_with_phone(text, lang, settings))


def _level_question(lang: str) -> Reply:
    return Reply(
        t("ask_level", lang),
        [("beginner", t("btn_beginner", lang)), ("endurance", t("btn_endurance", lang)), (BTN_MENU, t("btn_menu", lang))],
    )


def _service_details(service: str, lang: str, settings: BotSettings) -> list[Reply]:
    # Two short messages instead of one wall of text: the details, then the question.
    details = SERVICES[service]["details"][lang]
    if SERVICES[service].get("more_info") and settings.contact_phone:
        details += "\n\n" + t("more_info", lang, phone=format_phone(settings.contact_phone))
    return [
        Reply(details),
        Reply(t("book_question", lang), [(BTN_BOOK, t("btn_book", lang)), (BTN_MENU, t("btn_menu", lang))]),
    ]


def _package_question(service: str, lang: str) -> Reply:
    return Reply(t("ask_package", lang), [(pid, names[lang]) for pid, names in SERVICES[service]["packages"]])


def _date_question(lang: str, data: dict, today: date) -> Reply:
    weekday = SERVICES[data["service"]].get("weekday")
    if weekday is not None:
        day = weekday_name(weekday, lang)
        return Reply(
            t("ask_date_weekday", lang, customer=data["name"], weekday=day),
            [(BTN_NEXT_WEEKDAY, t("btn_next_weekday", lang, weekday=day))],
        )
    return Reply(
        t("ask_date", lang, customer=data["name"]),
        [(BTN_TODAY, t("btn_today", lang)), (BTN_TOMORROW, t("btn_tomorrow", lang))],
    )


def _summary(lang: str, data: dict) -> Reply:
    return Reply(
        t(
            "summary",
            lang,
            service=service_label(data["service"], data.get("package"), lang),
            customer=data["name"],
            date=format_date(data["date"], lang),
            time=format_time(data["time"], lang),
            people=data["people"],
        ),
        [(BTN_YES, t("btn_yes", lang)), (BTN_EDIT, t("btn_edit", lang)), (BTN_CANCEL, t("btn_cancel", lang))],
    )


def status_message(status: str, reservation: dict, settings: BotSettings) -> str | None:
    """Text sent to the customer when staff confirm/decline in the dashboard."""

    if status not in ("confirmed", "declined"):
        return None
    lang = reservation.get("lang") or "ar"
    text = t(
        f"status_{status}",
        lang,
        name=_name(lang, settings),
        service=service_label(reservation["service"], reservation.get("package"), lang)
        if reservation.get("service") in SERVICES
        else "",
        date=format_date(reservation["date"], lang),
        time=format_time(reservation["time"], lang),
        people=reservation["people"],
    )
    return _with_phone(text, lang, settings)


def _next_weekday(today: date, weekday: int) -> date:
    return today + timedelta(days=(weekday - today.weekday()) % 7)


def _pick_service(norm: str, button: str) -> str | None:
    """Map a free-text message or button to a service (or 'training')."""

    if button in SERVICES or button == BTN_TRAINING:
        return button
    if _has_any(norm, ENDURANCE_WORDS):
        return "endurance"
    if _has_any(norm, BEGINNER_WORDS):
        return "beginner"
    if _has_any(norm, TRAINING_WORDS):
        return BTN_TRAINING
    if _has_any(norm, TRIP_WORDS):
        return "trip"
    if _has_any(norm, RIDE_WORDS):
        return "ride"
    return None


def handle_message(
    state: str,
    data: dict,
    lang: str,
    text: str,
    button_id: str | None,
    now: datetime,
    settings: BotSettings,
) -> Result:
    data = dict(data or {})
    norm = normalize(text)
    button = button_id or ""

    # Language follows the customer, except mid-booking where a name or a
    # bare number shouldn't flip it.
    if state in ("new", "menu", "handoff") and not button:
        lang = detect_lang(text, lang or "ar")
    lang = lang if lang in ("ar", "en") else "ar"

    def result(new_state: str, *replies: Reply, **extra) -> Result:
        return Result(state=new_state, data=data, lang=lang, replies=list(replies), **extra)

    def start_service(service: str) -> Result:
        data.clear()
        if service == BTN_TRAINING:
            return result("training_level", _level_question(lang))
        data["service"] = service
        return result("service_info", *_service_details(service, lang, settings))

    def handoff() -> Result:
        data.clear()
        data["handoff_at"] = now.isoformat()
        text_ = _with_phone(t("handoff", lang, name=_name(lang, settings)), lang, settings)
        return result("handoff", Reply(text_ + "\n" + t("handoff_back", lang)), handoff_requested=True)

    # --- global commands -------------------------------------------------
    if button == BTN_MENU or norm in MENU_WORDS or norm == "0":
        data.clear()
        return result("menu", menu_reply(lang, settings))

    if state not in ("new", "menu", "handoff"):
        if button == BTN_CANCEL or norm in CANCEL_WORDS:
            data.clear()
            return result("menu", Reply(t("cancelled", lang)))
        if button == BTN_STAFF or norm in STAFF_WORDS:
            return handoff()

    # --- human handoff: stay quiet so staff can answer --------------------
    if state == "handoff":
        since = data.get("handoff_at")
        if since and now - datetime.fromisoformat(since) < timedelta(hours=HANDOFF_HOURS):
            return result("handoff")
        data.clear()
        state = "menu"

    # --- choosing what they want ----------------------------------------
    if state == "training_level":
        choice = _pick_service(norm, button)
        if choice in ("beginner", "endurance"):
            return start_service(choice)
        return result("training_level", Reply(t("pick_button", lang)), _level_question(lang))

    if state == "service_info":
        if button == BTN_BOOK or norm in YES_WORDS or _has_any(norm, BOOK_WORDS):
            if SERVICES[data["service"]].get("packages"):
                return result("ask_package", _package_question(data["service"], lang))
            return result("ask_name", Reply(t("ask_name", lang)))
        other = _pick_service(norm, button)
        if other:
            return start_service(other)
        return result("service_info", *_service_details(data["service"], lang, settings)[1:])

    if state == "ask_package":
        packages = SERVICES[data["service"]]["packages"]
        chosen = next((pid for pid, _ in packages if pid == button), None)
        if chosen is None:  # typed answer: "1", "2" or the package name
            for index, (pid, names) in enumerate(packages, start=1):
                if norm == str(index) or normalize(names["ar"]) in norm or normalize(names["en"]) in norm:
                    chosen = pid
                    break
        if chosen is None:
            return result("ask_package", Reply(t("pick_button", lang)), _package_question(data["service"], lang))
        data["package"] = chosen
        return result("ask_name", Reply(t("ask_name", lang)))

    # --- booking details ---------------------------------------------------
    if state == "ask_name":
        name = " ".join(text.split())
        if len(name) < 2 or len(name) > 60 or name.isdigit():
            return result("ask_name", Reply(t("bad_name", lang)))
        data["name"] = name
        return result("ask_date", _date_question(lang, data, now.date()))

    if state == "ask_date":
        today = now.date()
        service = SERVICES[data["service"]]
        weekday = service.get("weekday")
        if button == BTN_TODAY:
            chosen_date = today
        elif button == BTN_TOMORROW:
            chosen_date = today + timedelta(days=1)
        elif button == BTN_NEXT_WEEKDAY and weekday is not None:
            chosen_date = _next_weekday(today, weekday)
        else:
            chosen_date = parse_date(text, today)
        if chosen_date is None:
            return result("ask_date", Reply(t("bad_date", lang)))
        if chosen_date < today:
            return result("ask_date", Reply(t("past_date", lang)))
        if chosen_date > today + timedelta(days=MAX_DAYS_AHEAD):
            return result("ask_date", Reply(t("far_date", lang, days=MAX_DAYS_AHEAD)))
        if weekday is not None and chosen_date.weekday() != weekday:
            return result("ask_date", Reply(t("wrong_weekday", lang, weekday=weekday_name(weekday, lang))))
        data["date"] = chosen_date.isoformat()
        if service.get("time"):
            data["time"] = service["time"]
            if data["date"] == today.isoformat() and data["time"] <= now.strftime("%H:%M"):
                return result("ask_date", Reply(t("past_date", lang)))
            return result("ask_people", Reply(t("ask_people", lang)))
        return result("ask_time", Reply(t("ask_time", lang, date=format_date(data["date"], lang))))

    if state == "ask_time":
        hhmm = parse_time(text)
        if hhmm is None:
            return result("ask_time", Reply(t("bad_time", lang)))
        if data.get("date") == now.date().isoformat() and hhmm <= now.strftime("%H:%M"):
            return result("ask_time", Reply(t("past_time", lang)))
        data["time"] = hhmm
        return result("ask_people", Reply(t("ask_people", lang)))

    if state == "ask_people":
        people = parse_guests(text)
        if people is None or people < 1:
            return result("ask_people", Reply(t("bad_people", lang, max=settings.max_party_size)))
        if people > settings.max_party_size:
            return result("ask_people", Reply(t("too_many_people", lang, max=settings.max_party_size)))
        data["people"] = people
        return result("confirm", _summary(lang, data))

    if state == "confirm":
        if button == BTN_YES or norm in YES_WORDS:
            reservation = {key: data.get(key) for key in ("service", "package", "name", "date", "time", "people")}
            reservation["lang"] = lang
            data.clear()
            return result("menu", Reply(_with_phone(t("received", lang), lang, settings)), reservation=reservation)
        if button == BTN_EDIT or norm in EDIT_WORDS:
            kept = {key: data[key] for key in ("service", "package") if key in data}
            data.clear()
            data.update(kept)
            return result("ask_name", Reply(t("ask_name", lang)))
        return result("confirm", Reply(t("confirm_hint", lang)), _summary(lang, data))

    # --- menu ------------------------------------------------------------
    if button == BTN_STAFF or _has_any(norm, STAFF_WORDS):
        return handoff()

    service = _pick_service(norm, button)
    if service:
        return start_service(service)

    if _has_any(norm, BOOK_WORDS):  # "I want to book" without saying what
        return result("menu", menu_reply(lang, settings))

    if _has_any(norm, INFO_WORDS):
        return result("menu", info_reply(lang, settings))

    return result("menu", menu_reply(lang, settings))
