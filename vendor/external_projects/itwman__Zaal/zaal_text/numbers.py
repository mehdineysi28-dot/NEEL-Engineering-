"""
تبدیل عدد به حروف فارسی — پروژهٔ زال

>>> to_words(1405)
'هزار و چهارصد و پنج'
>>> to_words(3.25)
'سه و بیست و پنج صدم'
"""

from __future__ import annotations

_ONES = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"]
_TEENS = ["ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده",
          "شانزده", "هفده", "هجده", "نوزده"]
_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_HUNDREDS = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد",
             "ششصد", "هفتصد", "هشتصد", "نهصد"]
_SCALES = ["", "هزار", "میلیون", "میلیارد", "تریلیون", "کوادریلیون"]

_ORDINAL_SPECIAL = {"یک": "یکم", "سه": "سوم", "سی": "سی‌ام"}

_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def to_ascii_digits(s: str) -> str:
    return s.translate(_FA_DIGITS)


def _three(n: int) -> str:
    parts = []
    h, rem = divmod(n, 100)
    if h:
        parts.append(_HUNDREDS[h])
    if 10 <= rem < 20:
        parts.append(_TEENS[rem - 10])
    else:
        t, o = divmod(rem, 10)
        if t:
            parts.append(_TENS[t])
        if o:
            parts.append(_ONES[o])
    return " و ".join(parts)


def int_to_words(n: int) -> str:
    if n == 0:
        return "صفر"
    if n < 0:
        return "منفی " + int_to_words(-n)
    groups = []
    i = 0
    while n > 0:
        n, g = divmod(n, 1000)
        if g:
            if i >= len(_SCALES):
                raise ValueError("عدد بیش از حد بزرگ است")
            w = _three(g)
            if i == 1 and g == 1:
                w = "هزار"           # «هزار» نه «یک هزار»
            elif _SCALES[i]:
                w = f"{w} {_SCALES[i]}"
            groups.append(w)
        i += 1
    return " و ".join(reversed(groups))


_FRACTION_NAMES = {1: "دهم", 2: "صدم", 3: "هزارم", 4: "ده‌هزارم", 5: "صدهزارم", 6: "میلیونیم"}


def to_words(value) -> str:
    """عدد صحیح یا اعشاری (یا رشتهٔ عددی با ارقام فارسی/لاتین) → حروف."""
    s = to_ascii_digits(str(value)).replace(",", "").replace("٬", "").strip()
    neg = s.startswith("-")
    s = s.lstrip("+-")
    if "." in s:
        ip, fp = s.split(".", 1)
        fp = fp.rstrip("0")
        ip_n = int(ip or "0")
        words = int_to_words(ip_n)
        if fp and len(fp) in _FRACTION_NAMES:
            frac = f"{int_to_words(int(fp))} {_FRACTION_NAMES[len(fp)]}"
            words = frac if ip_n == 0 else f"{words} و {frac}"
        elif fp:
            words += " ممیز " + " ".join(_ONES[int(d)] or "صفر" for d in fp)
    else:
        words = int_to_words(int(s))
    return ("منفی " + words) if neg else words


def ordinal(n: int) -> str:
    """عدد ترتیبی: ۱ → یکم، ۳ → سوم، ۲۳ → بیست و سوم"""
    w = int_to_words(n)
    last = w.split(" ")[-1]
    if last in _ORDINAL_SPECIAL:
        return w[: -len(last)] + _ORDINAL_SPECIAL[last]
    if last.endswith("ی"):
        return w + "‌ام"
    return w + "م"


def digits_one_by_one(s: str) -> str:
    """خواندن رقم‌به‌رقم (برای تلفن، کد ملی، کد پستی)."""
    s = to_ascii_digits(s)
    return " ".join(_ONES[int(d)] if d != "0" else "صفر" for d in s if d.isdigit())
