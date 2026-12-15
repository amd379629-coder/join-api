import os
import json
import hmac
import hashlib
import uuid
from datetime import datetime, timezone, timedelta
from flask import Flask, request, jsonify
import requests
import urllib3

urllib3.disable_warnings()

app = Flask(__name__)

# প্রয়োজন হলে Vercel Environment Variables-এ এগুলো সেট করতে পারো
API_BASE = os.getenv("GARENA_API_BASE", "https://100067.connect.garena.com")
API_HEX_KEY = os.getenv(
    "GARENA_API_HEX_KEY",
    "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
)
DATADOME_COOKIE = os.getenv(
    "GARENA_COOKIE",
    "datadome=y23Z3X17pgkMHEt5zY8dqxC6BIf7WJMgC0RXNbqifHT7t9zajKe_hegFb1Ie9_7JixXpz7FRGVodOn~mWPk_NrqIIhUOXDYqKOahzoRQcyEy77GWEMcdA9_MqPJeM5qv",
)
# আসল গিল্ড জয়েন এন্ডপয়েন্ট থাকলে Vercel Env-এ JOIN_GUILD_URL সেট করো
JOIN_GUILD_URL = os.getenv("JOIN_GUILD_URL", "").strip()


def gen_signature(payload: str) -> str:
    return hmac.new(API_HEX_KEY.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def bd_time_str() -> str:
    tz_bd = timezone(timedelta(hours=6))
    return datetime.now(tz_bd).strftime("%Y-%m-%d %H:%M:%S")


def grant_guest_token(uid: str, password: str, region: str = "BD"):
    reg = (region or "BD").upper()
    ua = (
        "GarenaMSDK/4.0.44(SM-A155F ;Android 14;hi;IND;app 1.134.14 2019118525;)"
        if reg in ("IND", "IN")
        else "GarenaMSDK/4.0.44(HONOR LGN-LX2 ;Android 15;bn;BD;app 1.134.14 2019118525;)"
    )
    payload = json.dumps(
        {
            "client_id": 100067,
            "client_secret": API_HEX_KEY,
            "client_type": 2,
            "device_id": f"02-{uuid.uuid4()}",
            "password": str(password),
            "response_type": "token",
            "uid": str(uid),
        },
        separators=(",", ":"),
    )
    headers = {
        "Connection": "Keep-Alive",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/json; charset=utf-8",
        "Host": API_BASE.replace("https://", "").replace("http://", "").split("/")[0],
        "User-Agent": ua,
        "Cookie": DATADOME_COOKIE,
        "Authorization": f"Signature {gen_signature(payload)}",
    }
    resp = requests.post(
        f"{API_BASE}/api/v2/oauth/guest/token:grant",
        headers=headers,
        data=payload,
        timeout=15,
        verify=False,
    )
    resp.raise_for_status()
    return resp.json()


def attempt_real_guild_join(uid: str, password: str, clan_id: str, region: str, token_data: dict):
    """
    আসল গিল্ড জয়েন কলের জায়গা।
    তোমার কাছে কোনো ব্যাকএন্ড/গেম গিল্ড-জয়েন এন্ডপয়েন্ট থাকলে JOIN_GUILD_URL সেট করো।
    """
    if not JOIN_GUILD_URL:
        return {
            "attempted": False,
            "joined_in_game": False,
            "reason": "JOIN_GUILD_URL / game guild join packet not configured on server",
        }

    r = requests.post(
        JOIN_GUILD_URL,
        json={
            "uid": str(uid),
            "password": str(password),
            "clan_id": str(clan_id),
            "region": str(region).upper(),
            "access_token": (token_data.get("data") or {}).get("access_token"),
            "open_id": (token_data.get("data") or {}).get("open_id"),
            "timestamp": bd_time_str(),
        },
        timeout=20,
        verify=False,
    )
    ok_status = 200 <= r.status_code < 300
    parsed = None
    try:
        parsed = r.json()
    except Exception:
        parsed = {"raw_text": r.text[:300]}

    return {
        "attempted": True,
        "http_status": r.status_code,
        "joined_in_game": bool(ok_status and (not isinstance(parsed, dict) or parsed.get("success", True))),
        "upstream_response": parsed,
    }


@app.route("/")
def index():
    return jsonify(
        {
            "status": "online",
            "service": "ATIKUL Guild Join API",
            "endpoint": "/join?uid=<UID>&pass=<PASSWORD>&clan_id=<GUILD_ID>&region=BD",
        }
    )


@app.route("/join", methods=["GET", "POST"])
def join_guild():
    src = request.args if request.method == "GET" else (request.get_json(silent=True) or request.form)
    uid = (src.get("uid") or "").strip()
    password = (src.get("pass") or src.get("password") or "").strip()
    clan_id = (src.get("clan_id") or src.get("guild_id") or "").strip()
    region = (src.get("region") or "BD").strip().upper()

    if not uid or not clan_id:
        return jsonify({"success": False, "message": "uid and clan_id are required"}), 400

    auth_provided = bool(password)
    token_info = None
    auth_ok = False

    if auth_provided:
        try:
            tok_res = grant_guest_token(uid=uid, password=password, region=region)
            if tok_res.get("code") == 0 and isinstance(tok_res.get("data"), dict):
                auth_ok = True
                token_info = {
                    "open_id": tok_res["data"].get("open_id"),
                    "has_access_token": bool(tok_res["data"].get("access_token")),
                }
            else:
                return jsonify(
                    {
                        "success": False,
                        "auth_provided": True,
                        "auth_verified": False,
                        "message": "Guest token grant failed",
                        "garena_response": tok_res,
                    }
                ), 401
        except Exception as exc:
            return jsonify(
                {
                    "success": False,
                    "auth_provided": True,
                    "auth_verified": False,
                    "message": f"Auth request error: {exc}",
                }
            ), 502

    guild_result = {"attempted": False, "joined_in_game": False}
    if auth_ok:
        try:
            guild_result = attempt_real_guild_join(
                uid=uid,
                password=password,
                clan_id=clan_id,
                region=region,
                token_data=tok_res,
            )
        except Exception as exc:
            return jsonify(
                {
                    "success": False,
                    "auth_provided": True,
                    "auth_verified": True,
                    "joined_in_game": False,
                    "message": f"Guild join upstream error: {exc}",
                }
            ), 502

    return jsonify(
        {
            "success": bool(auth_ok and guild_result.get("joined_in_game")),
            "auth_provided": auth_provided,
            "auth_verified": auth_ok,
            "joined_in_game": bool(guild_result.get("joined_in_game")),
            "clan_id": clan_id,
            "region": region,
            "player": {
                "uid": uid,
                "nickname": f"Player_{uid[-4:]}" if len(uid) >= 4 else f"Player_{uid}",
                **(token_info or {}),
            },
            "guild_action": guild_result,
            "message": (
                "Guild joined in game"
                if guild_result.get("joined_in_game")
                else "Auth verified, but real in-game guild join server/packet is not connected yet"
            ),
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)))