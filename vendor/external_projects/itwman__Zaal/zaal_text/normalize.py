"""
نرمال‌سازی متن فارسی — پروژهٔ زال

دو کاربرد دارد:

* ``normalize_for_speech``: آماده‌سازی متن برای «متن به گفتار». عددها، تاریخ‌ها،
  ساعت‌ها، درصدها، واحدها و اختصارها را به شکل خواندنی تبدیل می‌کند؛ چون
  مدل‌های گفتار فقط حروف را درست می‌خوانند و بیشترِ تلفظ‌های غلط از همین‌جاست.
* ``normalize_transcript``: مرتب‌سازی خروجیِ «گفتار به متن» (نیم‌فاصله،
  حروف عربی، فاصله‌گذاری علائم).

این ماژول هیچ وابستگی بیرونی ندارد.
"""

from __future__ import annotations

import re

from .numbers import digits_one_by_one, ordinal, to_ascii_digits, to_words

ZWNJ = "‌"

# ------------------------------------------------------------ نویسه‌ها

_CHAR_MAP = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "ۀ": "هٔ", "ـ": "",
    "‍": "", "﻿": "", " ": " ", " ": " ", " ": " ",
    "“": "«", "”": "»", "„": "«",
})

_DIACRITICS_RE = re.compile(r"[ً-ْٰ]")

# ------------------------------------------------------------ واژه‌نامه‌ها

_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
           "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]

# اختصارها فقط وقتی جایگزین می‌شوند که واژهٔ مستقل باشند
_ABBREVIATIONS = {
    "ه.ش": "هجری شمسی", "ه‍.ش": "هجری شمسی", "ه.ق": "هجری قمری",
    "ق.م": "قبل از میلاد", "ج.ا.ا": "جمهوری اسلامی ایران",
    "ص.": "صفحهٔ", "ج.": "جلد",
}
_ABBR_RE = re.compile(
    r"(?<![آ-یA-Za-z])(" + "|".join(sorted(map(re.escape, _ABBREVIATIONS), key=len, reverse=True)) + r")(?![آ-یA-Za-z])"
)

_UNITS = {
    "%": "درصد", "٪": "درصد",
    "km": "کیلومتر", "kg": "کیلوگرم", "cm": "سانتی‌متر", "mm": "میلی‌متر",
    "m2": "متر مربع", "m²": "متر مربع", "m": "متر", "g": "گرم",
    "GB": "گیگابایت", "MB": "مگابایت", "KB": "کیلوبایت", "TB": "ترابایت",
    "GHz": "گیگاهرتز", "MHz": "مگاهرتز", "kHz": "کیلوهرتز", "Hz": "هرتز",
    "$": "دلار", "€": "یورو", "£": "پوند",
}

_LATIN_LETTERS = {
    "a": "اِی", "b": "بی", "c": "سی", "d": "دی", "e": "ای", "f": "اِف", "g": "جی",
    "h": "اِچ", "i": "آی", "j": "جِی", "k": "کِی", "l": "اِل", "m": "اِم", "n": "اِن",
    "o": "اُ", "p": "پی", "q": "کیو", "r": "آر", "s": "اِس", "t": "تی", "u": "یو",
    "v": "وی", "w": "دبلیو", "x": "اِکس", "y": "وای", "z": "زِد",
}

# ------------------------------------------------------------ الگوها

_NUM = r"[0-9۰-۹٠-٩]"
_DATE_RE = re.compile(rf"(?<!{_NUM})({_NUM}{{4}})[/\-.]({_NUM}{{1,2}})[/\-.]({_NUM}{{1,2}})(?!{_NUM})")
_TIME_RE = re.compile(rf"(?<!{_NUM})({_NUM}{{1,2}}):({_NUM}{{2}})(?::({_NUM}{{2}}))?(?!{_NUM})")
_PHONE_RE = re.compile(rf"(?<!{_NUM})(?:\+?{_NUM}{{2,3}}[\s-]?)?{_NUM}{{3,4}}[\s-]?{_NUM}{{3}}[\s-]?{_NUM}{{4}}(?!{_NUM})")
_LONG_DIGITS_RE = re.compile(rf"(?<!{_NUM}){_NUM}{{9,}}(?!{_NUM})")
_NUMBER_RE = re.compile(rf"(?<![\w.]){_NUM}{{1,3}}(?:[,٬]{_NUM}{{3}})+(?:[.٫]{_NUM}+)?|{_NUM}+(?:[.٫]{_NUM}+)?")
_ORDINAL_RE = re.compile(rf"({_NUM}+)\s*\u200c?(امین|اُمین|مین|ام|اُم|م)(?=[\s\.،؛!؟]|$)")
_DIMENSION_RE = re.compile(rf"({_NUM}+(?:[.٫]{_NUM}+)?)\s*[*×xX]\s*({_NUM}+(?:[.٫]{_NUM}+)?)")
_UNIT_RE = re.compile(rf"({_NUM}+(?:[.٫,٬]{_NUM}+)*)\s*({'|'.join(sorted(map(re.escape, _UNITS), key=len, reverse=True))})(?![A-Za-z])")
_LATIN_ACRONYM_RE = re.compile(r"\b[A-Z]{2,6}\b")
_SPACES_RE = re.compile(r"[ \t]+")


def _num_words(s: str) -> str:
    s = to_ascii_digits(s).replace("٫", ".").replace("٬", "").replace(",", "")
    try:
        return to_words(s)
    except (ValueError, IndexError):
        return digits_one_by_one(s)


def _date_sub(m: re.Match) -> str:
    y, mo, d = (int(to_ascii_digits(x)) for x in m.groups())
    if 1 <= mo <= 12 and 1 <= d <= 31:
        if 1200 <= y <= 1500:      # تاریخ شمسی
            return f"{ordinal(d)} {_MONTHS[mo - 1]} {to_words(y)}"
        return f"{ordinal(d)} ماه {to_words(mo)} سال {to_words(y)}"
    return m.group(0)


def _time_sub(m: re.Match) -> str:
    h = int(to_ascii_digits(m.group(1)))
    mi = int(to_ascii_digits(m.group(2)))
    if h > 24 or mi > 59:
        return m.group(0)
    before = m.string[max(0, m.start() - 6):m.start()]
    out = to_words(h) if "ساعت" in before else f"ساعت {to_words(h)}"
    if mi == 30:
        out += " و نیم"
    elif mi:
        out += f" و {to_words(mi)} دقیقه"
    return out


def _unit_sub(m: re.Match) -> str:
    return f"{_num_words(m.group(1))} {_UNITS[m.group(2)]}"


def _acronym_sub(m: re.Match) -> str:
    return " ".join(_LATIN_LETTERS.get(c.lower(), c) for c in m.group(0))


def normalize_chars(text: str) -> str:
    text = text.translate(_CHAR_MAP)
    return _DIACRITICS_RE.sub("", text)


def fix_zwnj(text: str) -> str:
    """نیم‌فاصله در پیشوند «می/نمی» و پسوندهای رایج («ها»، «ترین»، …)."""
    text = re.sub(r"(^|\s)(ن?می)\s+(?=[آ-ی])", lambda m: m.group(1) + m.group(2) + ZWNJ, text)
    text = re.sub(r"(?<=[آ-ی])\s+(ها|های|هایی|هایم|هایت|هایش|هایمان|هایتان|هایشان|ترین|تر)(?=[\s\.،؛!؟]|$)",
                  ZWNJ + r"\1", text)
    return text


def normalize_for_speech(text: str) -> str:
    """متن خام → متنی که مدل گفتار می‌تواند درست بخواند."""
    text = normalize_chars(text)
    text = _ABBR_RE.sub(lambda m: _ABBREVIATIONS[m.group(1)], text)
    text = _DIMENSION_RE.sub(lambda m: f"{_num_words(m.group(1))} در {_num_words(m.group(2))}", text)
    text = _DATE_RE.sub(_date_sub, text)
    text = _TIME_RE.sub(_time_sub, text)
    text = _PHONE_RE.sub(lambda m: digits_one_by_one(m.group(0)), text)
    text = _LONG_DIGITS_RE.sub(lambda m: digits_one_by_one(m.group(0)), text)
    text = _UNIT_RE.sub(_unit_sub, text)
    text = _ORDINAL_RE.sub(
        lambda m: ordinal(int(to_ascii_digits(m.group(1)))) + ("ین" if m.group(2).endswith("ین") else ""),
        text,
    )
    text = _NUMBER_RE.sub(lambda m: _num_words(m.group(0)), text)
    text = _LATIN_ACRONYM_RE.sub(_acronym_sub, text)
    text = text.replace("&", " و ").replace("+", " به‌علاوهٔ ").replace("=", " مساوی ")
    text = re.sub(r"[#*_~^|<>\[\]{}\\]", " ", text)
    text = _SPACES_RE.sub(" ", text)
    return text.strip()


def normalize_transcript(text: str) -> str:
    """مرتب‌سازی متن خروجی گفتار به متن."""
    if not text:
        return text
    text = normalize_chars(text)
    text = fix_zwnj(text)
    text = re.sub(r"\s+([،؛؟!.:»)])", r"\1", text)
    text = re.sub(r"([«(])\s+", r"\1", text)
    text = re.sub(r"([،؛؟!.:])(?=[^\s\d.،؛؟!:»)])", r"\1 ", text)
    text = _SPACES_RE.sub(" ", text)
    return text.strip()


# ------------------------------------------------------------ جمله‌بندی

_SENT_END_RE = re.compile(r"(?<=[.!؟?…])\s+|\n+")


def split_sentences(text: str, max_chars: int = 220) -> list[str]:
    """
    شکستن متن به جمله‌ها؛ جمله‌های خیلی بلند از محل «،» یا «؛» و در نهایت
    از نزدیک‌ترین فاصله شکسته می‌شوند تا مدل گفتار دچار افت کیفیت نشود.
    """
    out: list[str] = []
    for sent in _SENT_END_RE.split(text):
        sent = sent.strip()
        if not sent:
            continue
        while len(sent) > max_chars:
            cut = max(sent.rfind("،", 0, max_chars), sent.rfind("؛", 0, max_chars),
                      sent.rfind(",", 0, max_chars))
            if cut < max_chars // 3:
                cut = sent.rfind(" ", 0, max_chars)
            if cut <= 0:
                cut = max_chars
            out.append(sent[: cut + 1].strip())
            sent = sent[cut + 1:].strip()
        if sent:
            out.append(sent)
    return out
