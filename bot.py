import asyncio
import logging
import sqlite3
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, 
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, ChatJoinRequest
)
from aiogram.filters import Command, Filter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

# --- BOT SOZLAMALARI ---
BOT_TOKEN = 
ADMIN_IDS =                 # Admin ID
DB_CHANNEL_ID          # Maxfiy Kino Kanal ID-si
DB_NAME = "bot_database.db"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
logging.basicConfig(level=logging.INFO)


# =====================================================================
# --- MA'LUMOTLAR BAZASI TIZIMI (DATABASE) ---
# =====================================================================

def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                joined_at TEXT
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS movies (
                movie_code TEXT PRIMARY KEY,
                post_id INTEGER
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS channels (
                channel_id TEXT PRIMARY KEY,
                title TEXT,
                link TEXT,
                type TEXT
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS join_requests (
                user_id INTEGER,
                channel_id TEXT,
                approved_at TEXT,
                PRIMARY KEY (user_id, channel_id)
            )
        """)
        conn.commit()

def add_user(user_id, username, full_name):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR IGNORE INTO users (user_id, username, full_name, joined_at) VALUES (?, ?, ?, ?)",
            (user_id, username, full_name, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        conn.commit()

def get_all_users():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users")
        return [row['user_id'] for row in cursor.fetchall()]

def delete_user_from_db(user_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
        conn.commit()

def add_movie(movie_code, post_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("INSERT INTO movies (movie_code, post_id) VALUES (?, ?)", (movie_code, post_id))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

def get_movie(movie_code):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT post_id FROM movies WHERE movie_code = ?", (movie_code,))
        row = cursor.fetchone()
        return row['post_id'] if row else None

def get_all_movies_list():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT movie_code FROM movies")
        return [row['movie_code'] for row in cursor.fetchall()]

def delete_movie(movie_code):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM movies WHERE movie_code = ?", (movie_code,))
        if not cursor.fetchone():
            return False
        cursor.execute("DELETE FROM movies WHERE movie_code = ?", (movie_code,))
        conn.commit()
        return True

def add_channel(channel_id, title, link, ch_type):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("INSERT OR IGNORE INTO channels (channel_id, title, link, type) VALUES (?, ?, ?, ?)", 
                           (str(channel_id), title, link, ch_type))
            conn.commit()
            return cursor.rowcount > 0
        except Exception:
            return False

def get_channels():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT channel_id, title, link, type FROM channels")
        return [(row['channel_id'], row['title'], row['link'], row['type']) for row in cursor.fetchall()]

def delete_channel(channel_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM channels WHERE channel_id = ?", (str(channel_id),))
        conn.commit()
        return cursor.rowcount > 0

# --- ZAYAVKA (JOIN REQUEST) MA'LUMOTLARI ---

def add_join_request(user_id, channel_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR IGNORE INTO join_requests (user_id, channel_id, approved_at) VALUES (?, ?, ?)",
            (user_id, str(channel_id), datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        conn.commit()

def is_join_request_approved(user_id, channel_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM join_requests WHERE user_id = ? AND channel_id = ?", (user_id, str(channel_id)))
        return cursor.fetchone() is not None

def get_stats():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) as count FROM users")
        users_count = cursor.fetchone()['count']
        
        today = datetime.now().strftime("%Y-%m-%d")
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE joined_at LIKE ?", (f"{today}%",))
        today_users = cursor.fetchone()['count']
        
        cursor.execute("SELECT COUNT(*) as count FROM movies")
        movies_count = cursor.fetchone()['count']
        
        cursor.execute("SELECT COUNT(*) as count FROM channels")
        channels_count = cursor.fetchone()['count']
        
        return {
            "users": users_count,
            "today_users": today_users,
            "movies": movies_count,
            "channels": channels_count
        }


# =====================================================================
# --- XAVFSIZ ADMIN FILTRLARI ---
# =====================================================================

class IsAdmin(Filter):
    async def __call__(self, message: Message) -> bool:
        return message.from_user.id in ADMIN_IDS

class IsAdminCallback(Filter):
    async def __call__(self, call: CallbackQuery) -> bool:
        return call.from_user.id in ADMIN_IDS


# =====================================================================
# --- FSM (STATES) ---
# =====================================================================

class MovieStates(StatesGroup):
    waiting_for_code = State()
    waiting_for_post_id = State()
    waiting_for_delete = State()

class ChannelStates(StatesGroup):
    waiting_for_id = State()
    waiting_for_link = State()

class AdminStates(StatesGroup):
    waiting_for_reklama = State()

class UserStates(StatesGroup):
    waiting_for_kino_code = State()


# =====================================================================
# --- REPLY KEYBOARD (PASTKI TUGMALAR) ---
# =====================================================================

def get_admin_reply_keyboard():
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="➕ Kino qo'shish"), KeyboardButton(text="🗑 Kino o'chirish")],
            [KeyboardButton(text="📊 Statistika")],
            [KeyboardButton(text="➕ Obuna qo'shish"), KeyboardButton(text="➖ Obuna bekor qilish")],
            [KeyboardButton(text="➕ Zayafka qo'shish"), KeyboardButton(text="➖ Zayafka bekor qilish")],
            [KeyboardButton(text="📋 Kanallar")],
            [KeyboardButton(text="📢 Reklama")],
            [KeyboardButton(text="⬅️ Orqaga")]
        ],
        resize_keyboard=True
    )
    return keyboard


# =====================================================================
# --- INLINE KEYBOARDS (XABAR TAGIDAGI TUGMALAR) ---
# =====================================================================

def get_admin_main_menu():
    buttons = [
        [InlineKeyboardButton(text="🎬 Kino", callback_data="admin_kino"),
         InlineKeyboardButton(text="📢 Kanallar", callback_data="admin_kanallar")],
        [InlineKeyboardButton(text="📨 Reklama", callback_data="admin_reklama"),
         InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stat")],
        [InlineKeyboardButton(text="🚪 Chiqish", callback_data="admin_quit")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_kino_menu():
    buttons = [
        [InlineKeyboardButton(text="➕ Kino qo'shish", callback_data="kino_add"),
         InlineKeyboardButton(text="🗑 Kino o'chirish", callback_data="kino_del")],
        [InlineKeyboardButton(text="📋 Kinolar ro'yxati", callback_data="kino_list")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_kanallar_menu():
    buttons = [
        [
            InlineKeyboardButton(text="➕ Obuna", callback_data="chan_add_obuna"),
            InlineKeyboardButton(text="➕ Zayavka", callback_data="chan_add_zayavka")
        ],
        [
            InlineKeyboardButton(text="🗑 Obunani o'chirish", callback_data="chan_del_obuna"),
            InlineKeyboardButton(text="🗑 Zayavkani o'chirish", callback_data="chan_del_zayavka")
        ],
        [InlineKeyboardButton(text="📋 Kanallar ro'yxati", callback_data="chan_list")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_channels_delete_keyboard(channels_list, filter_type):
    keyboard_buttons = []
    for ch_id, title, link, ch_type in channels_list:
        if ch_type == filter_type:
            keyboard_buttons.append([
                InlineKeyboardButton(text=f"📢 {title}", url=link),
                InlineKeyboardButton(text="❌ O'chirish", callback_data=f"confirm_del_{ch_id}")
            ])
    keyboard_buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_kanallar")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

def cancel_kino_markup():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_kino")]])

def cancel_channel_markup():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_kanallar")]])

def cancel_reklama_markup():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Bekor qilish", callback_data="back_to_main")]])


# =====================================================================
# --- ZAYAVKANI AVTOMATIK TASDIQLAMAYDIGAN TIZIM ---
# =====================================================================

@dp.chat_join_request()
async def save_join_request_only(request: ChatJoinRequest):
    user_id = request.from_user.id
    chat_id = request.chat.id
    
    try:
        # AVTOMATIK QABUL QILMAYDI! 
        # Faqat foydalanuvchining so'rov yuborganligini bazaga yozib qo'yadi
        add_join_request(user_id, chat_id)
        add_user(user_id, request.from_user.username, request.from_user.full_name)
        
        # Foydalanuvchiga faqat xabar yuboradi (tasdiqlamasdan)
        await bot.send_message(
            chat_id=user_id,
            text=f"📨 <b>{request.chat.title}</b> kanaliga a'zolik so'rovingiz qabul qilindi!\n\n"
                 "Sizning so'rovingiz ro'yxatga olindi. Kino ko'rishni davom ettirishingiz mumkin.",
            parse_mode="HTML"
        )
    except Exception as e:
        logging.error(f"Zayavka qayd etishda xato: {e}")


# =====================================================================
# --- MUKAMMAL OBUNA VA ZAYAVKA TEKSHIRISH TIZIMI ---
# =====================================================================

async def check_user_subscriptions(user_id: int) -> list:
    not_subscribed = []
    channels = get_channels()
    
    for channel_id, title, invite_link, ch_type in channels:
        if ch_type == "zayavka":
            # Agar foydalanuvchi bazada so'rov yuborganlar orasida bo'lmasa, uni majburiy obuna ro'yxatiga qo'shamiz
            if not is_join_request_approved(user_id, channel_id):
                try:
                    member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
                    if member.status in ["left", "kicked"]:
                        not_subscribed.append((title, invite_link, "➕ Zayavka yuborish"))
                except Exception:
                    not_subscribed.append((title, invite_link, "➕ Zayavka yuborish"))
        else:
            try:
                member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
                if member.status in ["left", "kicked"]:
                    not_subscribed.append((title, invite_link, "➕ Obuna bo'lish"))
            except Exception:
                not_subscribed.append((title, invite_link, "➕ Obuna bo'lish"))
            
    return not_subscribed


# =====================================================================
# --- ADMIN /START, /ADMIN VA /EXIT BUYRUQLARI ---
# =====================================================================

@dp.message(Command("admin"), IsAdmin())
async def admin_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🔐 <b>Admin panel va tugmalar faollashtirildi!</b>", 
        reply_markup=get_admin_reply_keyboard(), 
        parse_mode="HTML"
    )
    await message.answer(
        "🛠 <b>Boshqaruv menyusi:</b>",
        reply_markup=get_admin_main_menu(),
        parse_mode="HTML"
    )

@dp.message(Command("exit"), IsAdmin())
async def exit_admin_panel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🚪 <b>Barcha boshqaruv tugmalari yashirildi va panel yopildi!</b>", 
        reply_markup=ReplyKeyboardRemove(),
        parse_mode="HTML"
    )


# =====================================================================
# --- REPLY KEYBOARD (PASTKI TUGMALARNING) FUNKSIYALARI ---
# =====================================================================

@dp.message(F.text == "➕ Kino qo'shish", IsAdmin())
async def reply_kino_add(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("🔢 <b>Yangi kino kodini kiriting:</b>", reply_markup=cancel_kino_markup(), parse_mode="HTML")
    await state.set_state(MovieStates.waiting_for_code)

@dp.message(F.text == "🗑 Kino o'chirish", IsAdmin())
async def reply_kino_del(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("🗑 <b>O'chirmoqchi bo'lgan kino kodini yuboring:</b>", reply_markup=cancel_kino_markup(), parse_mode="HTML")
    await state.set_state(MovieStates.waiting_for_delete)

@dp.message(F.text == "📊 Statistika", IsAdmin())
async def reply_stats(message: Message):
    stats = get_stats()
    text = (
        f"📊 <b>Bot Statistikasi:</b>\n\n"
        f"👥 Foydalanuvchilar: <code>{stats['users']}</code>\n"
        f"📈 Bugun qo'shilganlar: <code>{stats['today_users']}</code>\n"
        f"🎬 Jami kinolar: <code>{stats['movies']}</code>\n"
        f"📢 Obuna kanallari: <code>{stats['channels']}</code>"
    )
    await message.answer(text, parse_mode="HTML")

@dp.message(F.text == "➕ Obuna qo'shish", IsAdmin())
async def reply_add_obuna(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(channel_type="obuna")
    await message.answer("🆔 <b>Kanal ID-sini yuboring (Masalan: -100...):</b>", reply_markup=cancel_channel_markup(), parse_mode="HTML")
    await state.set_state(ChannelStates.waiting_for_id)

@dp.message(F.text == "➖ Obuna bekor qilish", IsAdmin())
async def reply_del_obuna(message: Message):
    channels = get_channels()
    obuna_channels = [c for c in channels if c[3] == 'obuna']
    if not obuna_channels:
        await message.answer("📋 Bazada oddiy obuna kanallari yo'q.", parse_mode="HTML")
        return
    await message.answer(
        "🗑 <b>O'chirmoqchi bo'lgan obuna kanalingizni tanlang:</b>",
        reply_markup=get_channels_delete_keyboard(channels, 'obuna'),
        parse_mode="HTML"
    )

@dp.message(F.text == "➕ Zayafka qo'shish", IsAdmin())
async def reply_add_zayavka(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(channel_type="zayavka")
    await message.answer("🆔 <b>Kanal ID-sini yuboring (Masalan: -100...):</b>", reply_markup=cancel_channel_markup(), parse_mode="HTML")
    await state.set_state(ChannelStates.waiting_for_id)

@dp.message(F.text == "➖ Zayafka bekor qilish", IsAdmin())
async def reply_del_zayavka(message: Message):
    channels = get_channels()
    zayavka_channels = [c for c in channels if c[3] == 'zayavka']
    if not zayavka_channels:
        await message.answer("📋 Bazada zayavka kanallari yo'q.", parse_mode="HTML")
        return
    await message.answer(
        "🗑 <b>O'chirmoqchi bo'lgan zayavka kanalingizni tanlang:</b>",
        reply_markup=get_channels_delete_keyboard(channels, 'zayavka'),
        parse_mode="HTML"
    )

@dp.message(F.text == "📋 Kanallar", IsAdmin())
async def reply_channels_list(message: Message):
    channels = get_channels()
    if not channels:
        await message.answer("📋 Majburiy obuna kanallari yo'q.", parse_mode="HTML")
        return
    text = "📋 <b>Majburiy obuna kanallari:</b>\n\n"
    for idx, (ch_id, title, link, ch_type) in enumerate(channels, 1):
        t_str = "🔑 Zayavka" if ch_type == "zayavka" else "📢 Oddiy"
        text += f"{idx}. <b>{title}</b>\n├ ID: <code>{ch_id}</code>\n├ Turi: {t_str}\n└ Havola: {link}\n\n"
    await message.answer(text, parse_mode="HTML", disable_web_page_preview=True)

@dp.message(F.text == "📢 Reklama", IsAdmin())
async def reply_reklama_start(message: Message, state: FSMContext):
    await message.answer(
        "📨 <b>Reklama xabarini yuboring (Rasm, video yoki matn):</b>",
        reply_markup=cancel_reklama_markup(),
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.waiting_for_reklama)

@dp.message(F.text == "⬅️ Orqaga", IsAdmin())
async def reply_orqaga(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("🔐 <b>Asosiy admin menyusiga qaytdingiz.</b>", reply_markup=get_admin_main_menu(), parse_mode="HTML")


# =====================================================================
# --- FOYDALANUVCHILAR LOGIKASI ---
# =====================================================================

@dp.message(Command("start"))
async def user_start(message: Message, state: FSMContext):
    await state.clear()
    
    add_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name
    )
    
    not_subscribed = await check_user_subscriptions(message.from_user.id)
    
    if not_subscribed:
        keyboard_buttons = []
        for title, invite_link, btn_text in not_subscribed:
            keyboard_buttons.append([InlineKeyboardButton(text=f"{btn_text}", url=invite_link)])
        
        keyboard_buttons.append([InlineKeyboardButton(text="✅ Obunani tekshirish", callback_data="check_sub_start")])
        markup = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await message.answer(
            "⚠️ <b>Botdan to'liq foydalanish uchun quyidagi kanallarga a'zo bo'ling:</b>",
            reply_markup=markup,
            parse_mode="HTML"
        )
    else:
        await message.answer(
            "🎉 <b>Botimiz faol!</b>\n"
            "Kino kodini yozib yuboring (Masalan: 1):",
            parse_mode="HTML"
        )
        await state.set_state(UserStates.waiting_for_kino_code)


@dp.callback_query(F.data.startswith("check_sub_"))
async def check_sub_callback(call: CallbackQuery, state: FSMContext):
    action = call.data.replace("check_sub_", "")
    not_subscribed = await check_user_subscriptions(call.from_user.id)
    
    if not_subscribed:
        await call.answer("❌ Siz hali barcha kanallarga so'rov yubormadingiz yoki a'zo bo'lmadingiz!", show_alert=True)
    else:
        await call.message.delete()
        if action == "start":
            await call.message.answer(
                "🎉 <b>Muvaffaqiyatli tasdiqlandi!</b>\n\n"
                "Kino kodini yozib yuboring (Masalan: 1):",
                parse_mode="HTML"
            )
            await state.set_state(UserStates.waiting_for_kino_code)
        else:
            await process_kino_delivery(call.message, action, state)


@dp.message(UserStates.waiting_for_kino_code, ~F.text.startswith("/"))
async def handle_user_kino_code(message: Message, state: FSMContext):
    code = message.text.strip()
    not_subscribed = await check_user_subscriptions(message.from_user.id)
    
    if not_subscribed:
        keyboard_buttons = []
        for title, invite_link, btn_text in not_subscribed:
            keyboard_buttons.append([InlineKeyboardButton(text=f"{btn_text}", url=invite_link)])
        
        keyboard_buttons.append([InlineKeyboardButton(text="✅ Obunani tekshirish", callback_data=f"check_sub_{code}")])
        markup = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await message.answer(
            "⚠️ <b>Siz majburiy obuna kanallaridan chiqib ketgansiz!</b>\n"
            "Kino ko'rishni davom ettirish uchun qayta a'zo bo'ling yoki so'rov yuborib, pastdagi tugmani bosing.",
            reply_markup=markup,
            parse_mode="HTML"
        )
        await state.clear()
    else:
        await process_kino_delivery(message, code, state)


async def process_kino_delivery(message: Message, movie_code: str, state: FSMContext):
    post_id = get_movie(movie_code)
    
    if post_id:
        try:
            await bot.copy_message(
                chat_id=message.chat.id,
                from_chat_id=DB_CHANNEL_ID,
                message_id=post_id
            )
            await message.answer(
                "🎬 Boshqa kino ko'rishni xohlaysizmi?\n"
                "Yangi kino kodini yozib yuboring:",
                parse_mode="HTML"
            )
            await state.set_state(UserStates.waiting_for_kino_code)
        except Exception as e:
            logging.error(f"Kopyalashda xatolik: {e}")
            await message.answer("⚠️ Kinoni yetkazib berishda xatolik yuz berdi. Post kanaldan o'chirilgan bo'lishi mumkin.")
    else:
        await message.answer(
            "😔 <b>Ushbu kod bilan kino topilmadi!</b>\n\n"
            "Iltimos, kodni tekshirib qayta yuboring:",
            parse_mode="HTML"
        )
        await state.set_state(UserStates.waiting_for_kino_code)


# =====================================================================
# --- INLINE TUGMALAR BOSHQARUVI (CALLBACKS) ---
# =====================================================================

@dp.callback_query(F.data == "back_to_main", IsAdminCallback())
async def back_to_main_menu(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("🔐 <b>Admin panel</b>", reply_markup=get_admin_main_menu(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_kino", IsAdminCallback())
async def admin_kino_section(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("🎬 <b>Kino boshqaruvi bo'limi:</b>", reply_markup=get_kino_menu(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_kanallar", IsAdminCallback())
async def admin_kanallar_section(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("📢 <b>Kanallar boshqaruvi bo'limi</b>", reply_markup=get_kanallar_menu(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_quit", IsAdminCallback())
async def admin_quit_panel(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("🚪 Admin paneldan chiqdingiz. Bot oddiy holatda ishlayapti.", parse_mode="HTML")


# --- KINO QO'SHISH, O'CHIRISH VA RO'YXATI (INLINE) ---

@dp.callback_query(F.data == "kino_add", IsAdminCallback())
async def start_add_movie_inline(call: CallbackQuery, state: FSMContext):
    await call.message.edit_text("🔢 <b>Yangi kino kodini kiriting:</b>", reply_markup=cancel_kino_markup(), parse_mode="HTML")
    await state.set_state(MovieStates.waiting_for_code)

@dp.message(MovieStates.waiting_for_code, IsAdmin())
async def process_movie_code(message: Message, state: FSMContext):
    code = message.text.strip()
    await state.update_data(movie_code=code)
    await message.answer(
        f"🔢 Kod: <b>{code}</b> qabul qilindi.\n\n"
        f"📌 Endi maxfiy kanaldagi ushbu kinoga tegishli postning <b>Post ID (message_id)</b> raqamini yuboring:",
        reply_markup=cancel_kino_markup(),
        parse_mode="HTML"
    )
    await state.set_state(MovieStates.waiting_for_post_id)

@dp.message(MovieStates.waiting_for_post_id, IsAdmin())
async def process_movie_post_id(message: Message, state: FSMContext):
    post_id_raw = message.text.strip()
    if not post_id_raw.isdigit():
        await message.answer("❌ Faqat raqam kiriting. Post ID raqamini qaytadan yuboring:", parse_mode="HTML")
        return

    post_id = int(post_id_raw)
    data = await state.get_data()
    movie_code = data['movie_code']

    try:
        test_msg = await bot.copy_message(chat_id=message.from_user.id, from_chat_id=DB_CHANNEL_ID, message_id=post_id)
        await bot.delete_message(chat_id=message.from_user.id, message_id=test_msg.message_id)

        if add_movie(movie_code, post_id):
            await message.answer(
                f"✅ <b>Kino muvaffaqiyatli saqlandi!</b>\n"
                f"🔑 Kod: <b>{movie_code}</b>\n"
                f"📌 Post ID: <b>{post_id}</b>", 
                reply_markup=get_kino_menu(), 
                parse_mode="HTML"
            )
        else:
            await message.answer(f"❌ Bu kod (<b>{movie_code}</b>) band qilingan! Boshqa kod kiriting.", reply_markup=get_kino_menu(), parse_mode="HTML")
        await state.clear()
    except Exception:
        await message.answer("❌ Maxfiy kanalda bunday post ID topilmadi yoki bot u yerda admin emas. Qayta urinib ko'ring:", parse_mode="HTML")


@dp.callback_query(F.data == "kino_del", IsAdminCallback())
async def start_delete_movie_inline(call: CallbackQuery, state: FSMContext):
    await call.message.edit_text("🗑 <b>O'chirmoqchi bo'lgan kino kodini yuboring:</b>", reply_markup=cancel_kino_markup(), parse_mode="HTML")
    await state.set_state(MovieStates.waiting_for_delete)

@dp.message(MovieStates.waiting_for_delete, IsAdmin())
async def process_delete_movie(message: Message, state: FSMContext):
    code = message.text.strip()
    if delete_movie(code):
        await message.answer(f"✅ Kod <b>{code}</b> bo'lgan kino bazadan o'chirildi.", reply_markup=get_kino_menu(), parse_mode="HTML")
    else:
        await message.answer(f"❌ Kod <b>{code}</b> topilmadi.", reply_markup=get_kino_menu(), parse_mode="HTML")
    await state.clear()


@dp.callback_query(F.data == "kino_list", IsAdminCallback())
async def show_movies_list_inline(call: CallbackQuery):
    movies = get_all_movies_list()
    if not movies:
        await call.answer("📋 Bazada hali bitta ham kino yo'q.", show_alert=True)
        return
    
    text = "🎬 <b>Bazada bor kinolar kodlari:</b>\n\n"
    text += ", ".join([f"<code>{code}</code>" for code in movies])
    await call.message.edit_text(text, reply_markup=get_kino_menu(), parse_mode="HTML")


# --- KANALLAR INTERFEYSI (INLINE) ---

@dp.callback_query(F.data == "chan_list", IsAdminCallback())
async def show_channels_list(call: CallbackQuery):
    channels = get_channels()
    if not channels:
        await call.answer("📋 Majburiy obuna kanallari yo'q.", show_alert=True)
        return
    text = "📋 <b>Majburiy obuna kanallari:</b>\n\n"
    for idx, (ch_id, title, link, ch_type) in enumerate(channels, 1):
        t_str = "🔑 Zayavka" if ch_type == "zayavka" else "📢 Oddiy"
        text += f"{idx}. <b>{title}</b>\n├ ID: <code>{ch_id}</code>\n├ Turi: {t_str}\n└ Havola: {link}\n\n"
    await call.message.edit_text(text, reply_markup=get_kanallar_menu(), parse_mode="HTML", disable_web_page_preview=True)

@dp.callback_query(F.data.in_({"chan_add_obuna", "chan_add_zayavka"}), IsAdminCallback())
async def start_add_channel(call: CallbackQuery, state: FSMContext):
    ch_type = "obuna" if call.data == "chan_add_obuna" else "zayavka"
    await state.update_data(channel_type=ch_type)
    await call.message.edit_text("🆔 <b>Kanal ID-sini yuboring (Masalan: -100...):</b>", reply_markup=cancel_channel_markup(), parse_mode="HTML")
    await state.set_state(ChannelStates.waiting_for_id)

@dp.message(ChannelStates.waiting_for_id, IsAdmin())
async def process_channel_id(message: Message, state: FSMContext):
    ch_id = message.text.strip()
    if not ch_id.startswith("-100"):
        await message.answer("❌ Xato ID format! ID -100 bilan boshlanishi kerak. Qaytadan kiriting:", parse_mode="HTML")
        return
    try:
        chat = await bot.get_chat(chat_id=ch_id)
        await state.update_data(channel_id=ch_id, title=chat.title)
        await message.answer(f"✅ Kanal topildi: <b>{chat.title}</b>\n🔗 Endi kanal <b>Taklif havolasini (Link)</b> yuboring:", reply_markup=cancel_channel_markup(), parse_mode="HTML")
        await state.set_state(ChannelStates.waiting_for_link)
    except Exception:
        await message.answer("❌ Bot bu kanalda admin emas yoki xato ID kiritildi. Qaytadan urinib ko'ring:", parse_mode="HTML")

@dp.message(ChannelStates.waiting_for_link, IsAdmin())
async def process_channel_link(message: Message, state: FSMContext):
    link = message.text.strip()
    
    is_valid = (
        link.startswith("https://t.me/") or 
        link.startswith("t.me/") or 
        link.startswith("https://telegram.me/") or 
        link.startswith("telegram.me/") or
        link.startswith("@")
    )
    
    if not is_valid:
        await message.answer("❌ To'g'ri Telegram havolasini yuboring:", parse_mode="HTML")
        return
        
    data = await state.get_data()
    if add_channel(data['channel_id'], data['title'], link, data['channel_type']):
        await message.answer("✅ Kanal muvaffaqiyatli qo'shildi!", reply_markup=get_kanallar_menu(), parse_mode="HTML")
    else:
        await message.answer("❌ Bu kanal allaqachon ro'yxatda bor.", reply_markup=get_kanallar_menu(), parse_mode="HTML")
    await state.clear()


@dp.callback_query(F.data == "chan_del_obuna", IsAdminCallback())
async def show_obuna_delete_list(call: CallbackQuery):
    channels = get_channels()
    obuna_channels = [c for c in channels if c[3] == 'obuna']
    if not obuna_channels:
        await call.answer("📋 Bazada oddiy obuna kanallari yo'q.", show_alert=True)
        return
    await call.message.edit_text(
        "🗑 <b>O'chirmoqchi bo'lgan obuna kanalingizni tanlang:</b>",
        reply_markup=get_channels_delete_keyboard(channels, 'obuna'),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "chan_del_zayavka", IsAdminCallback())
async def show_zayavka_delete_list(call: CallbackQuery):
    channels = get_channels()
    zayavka_channels = [c for c in channels if c[3] == 'zayavka']
    if not zayavka_channels:
        await call.answer("📋 Bazada zayavka kanallari yo'q.", show_alert=True)
        return
    await call.message.edit_text(
        "🗑 <b>O'chirmoqchi bo'lgan zayavka kanalingizni tanlang:</b>",
        reply_markup=get_channels_delete_keyboard(channels, 'zayavka'),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("confirm_del_"), IsAdminCallback())
async def delete_channel_callback(call: CallbackQuery):
    channel_id = call.data.replace("confirm_del_", "")
    channels = get_channels()
    channel_type = "obuna"
    for ch_id, title, link, ch_type in channels:
        if str(ch_id) == str(channel_id):
            channel_type = ch_type
            break
            
    if delete_channel(channel_id):
        await call.answer("✅ Kanal muvaffaqiyatli o'chirildi!", show_alert=True)
        updated_channels = get_channels()
        await call.message.edit_text(
            f"🗑 <b>Kanal o'chirildi.</b> Qolgan {channel_type} kanallari:",
            reply_markup=get_channels_delete_keyboard(updated_channels, channel_type),
            parse_mode="HTML"
        )
    else:
        await call.answer("❌ O'chirishda xatolik yuz berdi.", show_alert=True)


# --- REKLAMA (INLINE) ---

@dp.callback_query(F.data == "admin_reklama", IsAdminCallback())
async def start_reklama(call: CallbackQuery, state: FSMContext):
    await call.message.edit_text(
        "📨 <b>Reklama xabarini yuboring (Rasm, video yoki matn):</b>",
        reply_markup=cancel_reklama_markup(),
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.waiting_for_reklama)

@dp.message(AdminStates.waiting_for_reklama, IsAdmin())
async def send_reklama_to_all(message: Message, state: FSMContext):
    await state.clear()
    users = get_all_users()
    
    if not users:
        await message.answer("❌ Bazada foydalanuvchilar topilmadi.", reply_markup=get_admin_main_menu(), parse_mode="HTML")
        return

    progress_msg = await message.answer("⏳ <b>Reklama yuborilmoqda...</b>", parse_mode="HTML")
    success_count = 0
    blocked_count = 0
    
    for user_id in users:
        try:
            await bot.copy_message(chat_id=user_id, from_chat_id=message.chat.id, message_id=message.message_id)
            success_count += 1
            await asyncio.sleep(0.05)
        except TelegramForbiddenError:
            delete_user_from_db(user_id)
            blocked_count += 1
        except Exception:
            blocked_count += 1

    await progress_msg.delete()
    await message.answer(
        f"📊 <b>Yuborish statistikasi:</b>\n\n"
        f"✅ Muvaffaqiyatli: <code>{success_count}</code>\n"
        f"❌ Xato/Blok: <code>{blocked_count}</code>",
        reply_markup=get_admin_main_menu(),
        parse_mode="HTML"
    )


# --- STATISTIKA (INLINE) ---

@dp.callback_query(F.data == "admin_stat", IsAdminCallback())
async def show_stats_inline(call: CallbackQuery):
    stats = get_stats()
    text = (
        f"📊 <b>Bot Statistikasi:</b>\n\n"
        f"👥 Foydalanuvchilar: <code>{stats['users']}</code>\n"
        f"📈 Bugun qo'shilganlar: <code>{stats['today_users']}</code>\n"
        f"🎬 Jami kinolar: <code>{stats['movies']}</code>\n"
        f"📢 Obuna kanallari: <code>{stats['channels']}</code>"
    )
    await call.message.edit_text(text, reply_markup=get_admin_main_menu(), parse_mode="HTML")


# --- BOTNI ISHGA TUSHIRISH ---
async def main():
    init_db()
    await bot.delete_webhook(drop_pending_updates=True)
    print("Bot muvaffaqiyatli ishga tushdi!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
