
import asyncio
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, FSInputFile
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web


# 🍓 НАСТРОЙКИ НЯШКА-БОТА
BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_PATH = "/telegram-webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

MAX_FILE_SIZE = 45 * 1024 * 1024  # 45 МБ

ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "tiktok.com",
    "www.tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
}

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("nyashka")

if not BOT_TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в переменных окружения!")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def is_allowed_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        return parsed.scheme in ("http", "https") and host in ALLOWED_HOSTS
    except Exception:
        return False


def download_video(url: str):
    """Скачивает публичное видео во временную папку."""
    with tempfile.TemporaryDirectory() as temp_dir:
        options = {
            "outtmpl": os.path.join(temp_dir, "nyashka_video.%(ext)s"),
            "format": (
                "best[ext=mp4][vcodec!=none][acodec!=none]"
                "/best[ext=mp4]/best"
            ),
            "merge_output_format": "mp4",
            "max_filesize": MAX_FILE_SIZE,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": True,
            "socket_timeout": 25,
            "retries": 2,
        }

        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            title = info.get("title") or "Видео от няшки"

        files = [
            p for p in Path(temp_dir).glob("*")
            if p.is_file() and p.suffix.lower() in {
                ".mp4", ".mov", ".webm", ".mkv"
            }
        ]

        if not files:
            raise RuntimeError("Не получилось найти скачанное видео.")

        video_path = max(files, key=lambda p: p.stat().st_size)

        if video_path.stat().st_size > MAX_FILE_SIZE:
            raise RuntimeError("Видео слишком большое. Лимит — 45 МБ.")

        # Копируем файл из временной папки, чтобы он не удалился раньше отправки.
        persistent_path = Path(tempfile.gettempdir()) / (
            f"nyashka_{os.getpid()}_{video_path.name}"
        )
        persistent_path.write_bytes(video_path.read_bytes())

        return str(persistent_path), title


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🍓 мляя зайбала опять ты чо надо няшка!\n\n"
        "Я — Твой великий могущественный венценосный владыка, повелитель властелин король Амир Z. 💗\n"
        "давай мля мне ссылку на видео из етуба, запрещенной сети на территории Российской Федерации инст или тихток, "
        "а я попробую его скачать и отправить тебе.\n\n"
        "✨ Просто кидай ссылочку!"
    )


@dp.message(F.text)
async def handle_link(message: Message):
    text = message.text or ""
    match = re.search(r"https?://\S+", text)

    if not match:
        await message.answer(
            "🥺 Няшка, я не нашёл ссылку!\n"
            "Пришли мне ссылочку на видео."
        )
        return

    url = match.group(0).rstrip(".,!?)]}")

    if not is_allowed_url(url):
        await message.answer(
            "🍓 Я пока умею работать только с YouTube, Instagram и TikTok."
        )
        return

    status = await message.answer(
        "⏳ Няшка уже скачивает видео...\n"
        "Немножко подожди, пожалуйста 💗"
    )

    file_path = None

    try:
        file_path, title = await asyncio.to_thread(download_video, url)

        await message.answer_video(
            video=FSInputFile(file_path),
            caption=f"🍓 Готово, няшка!\n{title[:700]}",
            supports_streaming=True,
        )

        await status.delete()

                except yt_dlp.utils.DownloadError as error:
        logger.error("yt-dlp DownloadError: %s", error, exc_info=True)
        await status.edit_text(
            "🥺 Не получилось скачать это видео.\n"
            "Возможно, платформа временно ограничила загрузку. "
            "Попробуй чуть позже или пришли другую ссылку."
        )

    except Exception as error:
        logger.exception("Ошибка при скачивании: %s", error)
        await status.edit_text(
            "💔 Ой, няшка, что-то пошло не так.\n"
            "Попробуй другую ссылку или видео поменьше."
        )

    finally:
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass


async def on_startup(bot: Bot):
    base_url = (
        os.getenv("RENDER_EXTERNAL_URL")
        or os.getenv("WEBHOOK_URL")
    )

    if not base_url:
        raise RuntimeError(
            "Render не передал адрес сервиса. "
            "Проверь настройки WEBHOOK_URL."
        )

    webhook_url = base_url.rstrip("/") + WEBHOOK_PATH

    await bot.set_webhook(
        url=webhook_url,
        secret_token=WEBHOOK_SECRET or None,
        drop_pending_updates=True,
    )

    logger.info("Няшка-Бот запущен! Webhook: %s", webhook_url)


async def health(request):
    return web.Response(text="Няшка жива 🍓")


def main():
    dp.startup.register(on_startup)

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET or None,
        handle_in_background=True,
    ).register(app, path=WEBHOOK_PATH)

    setup_application(app, dp, bot=bot)

    port = int(os.getenv("PORT", "10000"))

    web.run_app(
        app,
        host="0.0.0.0",
        port=port,
    )


if __name__ == "__main__":
    main()
