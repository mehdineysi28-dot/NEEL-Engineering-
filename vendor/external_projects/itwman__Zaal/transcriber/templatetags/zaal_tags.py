"""
فیلترهای قالب زال — تاریخ شمسی و اعداد فارسی
(بدون هیچ وابستگی خارجی)
"""

import datetime

from django import template
from django.utils import timezone

register = template.Library()

PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
JALALI_MONTHS = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
]
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """الگوریتم استاندارد تبدیل میلادی به جلالی."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


@register.filter
def fa_num(value):
    """تبدیل اعداد انگلیسی به فارسی: 1404 → ۱۴۰۴"""
    if value is None:
        return ""
    return str(value).translate(PERSIAN_DIGITS)


@register.filter
def jdate(value):
    """تاریخ شمسی کوتاه با ساعت: ۲۲ مرداد ۱۴۰۵ - ۱۴:۳۰"""
    if not value:
        return "—"
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
        jy, jm, jd = gregorian_to_jalali(value.year, value.month, value.day)
        out = f"{jd} {JALALI_MONTHS[jm - 1]} {jy} - {value.hour:02d}:{value.minute:02d}"
    elif isinstance(value, datetime.date):
        jy, jm, jd = gregorian_to_jalali(value.year, value.month, value.day)
        out = f"{jd} {JALALI_MONTHS[jm - 1]} {jy}"
    else:
        return fa_num(value)
    return out.translate(PERSIAN_DIGITS)


@register.filter
def jdate_full(value):
    """تاریخ شمسی کامل با روز هفته: پنجشنبه ۲۲ مرداد ۱۴۰۵، ساعت ۱۴:۳۰"""
    if not value:
        return "—"
    if isinstance(value, datetime.datetime) and timezone.is_aware(value):
        value = timezone.localtime(value)
    jy, jm, jd = gregorian_to_jalali(value.year, value.month, value.day)
    weekday = WEEKDAYS[value.weekday()]
    out = f"{weekday} {jd} {JALALI_MONTHS[jm - 1]} {jy}"
    if isinstance(value, datetime.datetime):
        out += f"، ساعت {value.hour:02d}:{value.minute:02d}"
    return out.translate(PERSIAN_DIGITS)
