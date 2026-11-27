"""Bot Discord (Python) + API nhỏ cho trang bio.
Trang bio gọi GET /api/discord -> trả avatar / tên / trạng thái / hoạt động của DISCORD_USER_ID.

Yêu cầu:
  1) Bot ở CHUNG ÍT NHẤT 1 SERVER với tài khoản của bạn (để thấy online/idle/dnd + hoạt động).
  2) Developer Portal -> Bot -> bật "Presence Intent" và "Server Members Intent".
"""
import asyncio
import os
import time

import discord
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_BOT_TOKEN")
USER_ID = int(os.getenv("DISCORD_USER_ID", "0") or 0)
ORIGIN = os.getenv("ALLOW_ORIGIN", "*")
PORT = int(os.getenv("PORT", "3000"))

if not TOKEN or not USER_ID:
    raise SystemExit("Thiếu DISCORD_BOT_TOKEN hoặc DISCORD_USER_ID trong .env")

intents = discord.Intents.default()
intents.members = True      # cần bật "Server Members Intent" trong Developer Portal
intents.presences = True    # cần bật "Presence Intent" trong Developer Portal

cache = {
    "discord_user": None,
    "discord_status": "offline",
    "activities": [],
    "listening_to_spotify": False,
    "spotify": None,
    "updated": 0,
    "ready": False,
}
_last_user_fetch = 0.0


def map_activity(a):
    """Đổi activity của discord.py sang dạng JSON mà trang bio đọc được."""
    t = a.type.value if hasattr(a.type, "value") else int(a.type)
    out = {
        "type": t,
        "name": getattr(a, "name", None),
        "details": getattr(a, "details", None),
        "state": getattr(a, "state", None),
        "emoji": None,
        "application_id": getattr(a, "application_id", None),
        "image_url": None,
    }
    if isinstance(a, discord.CustomActivity):
        out["state"] = getattr(a, "state", None) or a.name
        if a.emoji:
            out["emoji"] = {"name": a.emoji.name, "id": a.emoji.id}
    elif isinstance(a, discord.Spotify):
        out.update(name="Spotify", details=a.title, state=a.artist, image_url=a.album_cover_url)
    else:
        out["image_url"] = getattr(a, "large_image_url", None)
    return out


class BioBot(discord.Client):
    async def setup_hook(self):
        app = web.Application(middlewares=[cors])
        app.router.add_get("/", lambda r: web.json_response({"ok": True}))
        app.router.add_get("/api/discord", api_discord)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()
        print(f"API chạy ở cổng {PORT}")
        asyncio.create_task(self.poll())

    async def on_ready(self):
        print("Bot đăng nhập:", self.user)
        await refresh(force=True)

    async def on_presence_update(self, before, after):
        if after.id == USER_ID:
            await refresh()

    async def on_user_update(self, before, after):
        if after.id == USER_ID:
            await refresh(force=True)

    async def poll(self):  # dự phòng: cập nhật mỗi 30 giây
        await self.wait_until_ready()
        while not self.is_closed():
            await asyncio.sleep(30)
            await refresh()


client = BioBot(intents=intents)


async def refresh(force=False):
    global _last_user_fetch
    try:
        if force or cache["discord_user"] is None or time.time() - _last_user_fetch > 600:
            u = await client.fetch_user(USER_ID)   # lấy avatar/tên trực tiếp theo ID
            _last_user_fetch = time.time()
            cache["discord_user"] = {
                "id": str(u.id),
                "username": u.name,
                "global_name": u.global_name,
                "avatar": u.avatar.key if u.avatar else None,
            }

        member = None
        for g in client.guilds:
            member = g.get_member(USER_ID)
            if member:
                break

        if member:
            cache["discord_status"] = str(member.status)   # online / idle / dnd / offline
            acts = [map_activity(a) for a in member.activities]
            spotify = next((a for a in member.activities if isinstance(a, discord.Spotify)), None)
        else:
            cache["discord_status"] = "offline"
            acts, spotify = [], None

        cache["activities"] = acts
        cache["listening_to_spotify"] = spotify is not None
        cache["spotify"] = (
            {"song": spotify.title, "artist": spotify.artist, "album_art_url": spotify.album_cover_url}
            if spotify else None
        )
        cache["updated"] = int(time.time() * 1000)
        cache["ready"] = True
    except Exception as e:  # noqa: BLE001
        print("refresh lỗi:", e)


@web.middleware
async def cors(request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except web.HTTPException as e:
            resp = e
    resp.headers["Access-Control-Allow-Origin"] = ORIGIN
    resp.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    resp.headers["Cache-Control"] = "no-store"
    return resp


async def api_discord(request):
    if not cache["ready"]:
        return web.json_response({"success": False, "error": "bot chưa sẵn sàng"}, status=503)
    return web.json_response({"success": True, "data": cache})


if __name__ == "__main__":
    client.run(TOKEN)
