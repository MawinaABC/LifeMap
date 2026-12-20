"""Reply and inline keyboard builders for the LifeMap Telegram bot."""

from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

BTN_CHECKIN = "📍 Отметиться здесь"
BTN_MAP = "🗺 Моя карта"
BTN_WISHLIST = "📌 Хочу зайти"
BTN_NEARBY = "🎲 Случайное рядом"
BTN_POSTER = "🖼 Постер итогов"
BTN_PRIVACY = "🛡 Приватность"

MENU_BUTTON_TEXTS = frozenset(
    {BTN_CHECKIN, BTN_MAP, BTN_WISHLIST, BTN_NEARBY, BTN_POSTER, BTN_PRIVACY}
)


def main_reply_kb(webapp_url: str | None) -> ReplyKeyboardMarkup:
    map_btn = (
        KeyboardButton(text=BTN_MAP, web_app=WebAppInfo(url=webapp_url))
        if webapp_url and webapp_url.startswith("https://")
        else KeyboardButton(text=BTN_MAP)
    )
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_CHECKIN, request_location=True), map_btn],
            [KeyboardButton(text=BTN_WISHLIST), KeyboardButton(text=BTN_NEARBY)],
            [KeyboardButton(text=BTN_POSTER), KeyboardButton(text=BTN_PRIVACY)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Скинь геопозицию для мгновенной отметки…",
    )


def location_prompt_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Отправить текущую локацию", request_location=True)],
            [KeyboardButton(text="↩️ Отмена")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def checkin_card_kb(checkin_id: int, webapp_url: str | None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if webapp_url and webapp_url.startswith("https://"):
        rows.append(
            [InlineKeyboardButton(text="🗺 Открыть на карте", web_app=WebAppInfo(url=webapp_url))]
        )
    rows.append(
        [
            InlineKeyboardButton(text="📌 В «Хочу зайти»", callback_data=f"mv_wish:{checkin_id}"),
            InlineKeyboardButton(text="🗑 Отменить", callback_data=f"del_chk:{checkin_id}"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def wishlist_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Добавить место", callback_data="wish:add"),
                InlineKeyboardButton(text="🎲 Случайное рядом", callback_data="wish:nearby"),
            ]
        ]
    )


def radius_picker_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="1 км", callback_data="nearby_r:1"),
                InlineKeyboardButton(text="3 км", callback_data="nearby_r:3"),
                InlineKeyboardButton(text="5 км", callback_data="nearby_r:5"),
            ],
            [
                InlineKeyboardButton(text="10 км", callback_data="nearby_r:10"),
                InlineKeyboardButton(text="Любой радиус", callback_data="nearby_r:0"),
            ],
        ]
    )


def nearby_result_kb(wishlist_id: int, radius_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎲 Ещё вариант", callback_data=f"nearby_reroll:{radius_key}:{wishlist_id}"
                ),
                InlineKeyboardButton(
                    text="✅ Я уже здесь!", callback_data=f"wish_visit:{wishlist_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🗑 Убрать из списка", callback_data=f"wish_del:{wishlist_id}"
                )
            ],
        ]
    )


def poster_options_kb(period: str, fmt: str, mask_private: bool) -> InlineKeyboardMarkup:
    def mark(active: bool, text: str) -> str:
        return f"• {text} •" if active else text

    mask_label = "🛡 Скрыть Дом/Работа: ВКЛ" if mask_private else "⚠️ Скрыть Дом/Работа: ВЫКЛ"
    m_flag = "1" if mask_private else "0"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=mark(period == "month", "Месяц"),
                    callback_data=f"pst_set:month:{fmt}:{m_flag}",
                ),
                InlineKeyboardButton(
                    text=mark(period == "year", "Год"), callback_data=f"pst_set:year:{fmt}:{m_flag}"
                ),
                InlineKeyboardButton(
                    text=mark(period == "all", "Всё время"),
                    callback_data=f"pst_set:all:{fmt}:{m_flag}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=mark(fmt == "stories", "Stories 9:16"),
                    callback_data=f"pst_set:{period}:stories:{m_flag}",
                ),
                InlineKeyboardButton(
                    text=mark(fmt == "feed", "Пост 4:5"),
                    callback_data=f"pst_set:{period}:feed:{m_flag}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=mask_label,
                    callback_data=f"pst_set:{period}:{fmt}:{'0' if mask_private else '1'}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🖼 Сгенерировать постер (0 ₽)",
                    callback_data=f"pst_go:{period}:{fmt}:{m_flag}",
                )
            ],
        ]
    )


def privacy_menu_kb(zones: list[tuple[int, str, int]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="🏠 Добавить Дом", callback_data="priv_add:Дом"),
            InlineKeyboardButton(text="💼 Добавить Работа", callback_data="priv_add:Работа"),
        ]
    ]
    for zone_id, label, radius_m in zones:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🗑 Удалить «{label}» ({radius_m} м)",
                    callback_data=f"priv_del:{zone_id}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def privacy_radius_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="500 м", callback_data="priv_r:500"),
                InlineKeyboardButton(text="1000 м", callback_data="priv_r:1000"),
            ],
            [
                InlineKeyboardButton(text="1500 м", callback_data="priv_r:1500"),
                InlineKeyboardButton(text="2000 м", callback_data="priv_r:2000"),
            ],
        ]
    )


def memories_settings_kb(enabled: bool, hour: int, tz_offset_min: int) -> InlineKeyboardMarkup:
    toggle_text = "🔔 Напоминания: ВКЛ" if enabled else "🔕 Напоминания: ВЫКЛ"
    tz_h = tz_offset_min // 60
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=toggle_text, callback_data="mem_toggle")],
            [
                InlineKeyboardButton(
                    text=("• 09:00 •" if hour == 9 else "09:00"), callback_data="mem_h:9"
                ),
                InlineKeyboardButton(
                    text=("• 10:00 •" if hour == 10 else "10:00"), callback_data="mem_h:10"
                ),
                InlineKeyboardButton(
                    text=("• 12:00 •" if hour == 12 else "12:00"), callback_data="mem_h:12"
                ),
                InlineKeyboardButton(
                    text=("• 19:00 •" if hour == 19 else "19:00"), callback_data="mem_h:19"
                ),
            ],
            [
                InlineKeyboardButton(
                    text=("• UTC+2 •" if tz_h == 2 else "UTC+2"), callback_data="mem_tz:120"
                ),
                InlineKeyboardButton(
                    text=("• UTC+3 •" if tz_h == 3 else "UTC+3"), callback_data="mem_tz:180"
                ),
                InlineKeyboardButton(
                    text=("• UTC+5 •" if tz_h == 5 else "UTC+5"), callback_data="mem_tz:300"
                ),
                InlineKeyboardButton(
                    text=("• UTC+7 •" if tz_h == 7 else "UTC+7"), callback_data="mem_tz:420"
                ),
            ],
        ]
    )
