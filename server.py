import base64
import ctypes
import datetime as dt
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STORE = DATA / "state.json"
PORT = 65501
API = "https://api.tacticusgame.com/api/v1"
SYNC_INTERVAL = 3600
ALERT_INTERVAL = 60
DATA.mkdir(exist_ok=True)
lock = threading.RLock()


def fresh():
    now = dt.datetime.now().astimezone()
    return {
        "apiKey": "", "guild": {}, "raid": {}, "syncedAt": None,
        "syncAttemptAt": None, "syncError": "", "nicknames": {},
        "warActions": {}, "warPoints": {}, "records": [], "notifications": [],
        "finalizedSeasons": [], "settings": {
            "warNorm": 5, "raidNorm": 7, "raidBossNorm": 3,
            "warPhase": "preparation", "warBattleStartsAt": "2026-11-28T09:30:00+00:00",
            "warBattleEndAt": "2026-11-29T21:30:00+00:00", "warCycleActive": True,
            "raidSeasonEndAt": "", "warCycleId": "war-" + now.strftime("%Y%m%d-%H%M%S"),
        },
    }


def load():
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return fresh()
    base = fresh()
    base.update(data)
    settings = dict(base.get("settings") or {})
    settings.setdefault("warNorm", 5)
    settings.setdefault("raidNorm", 7)
    settings.setdefault("raidBossNorm", 3)
    settings.setdefault("warPhase", "preparation")
    settings.setdefault("warBattleStartsAt", "2026-11-28T09:30:00+00:00")
    settings.setdefault("warBattleEndAt", "2026-11-29T21:30:00+00:00")
    settings.setdefault("warCycleActive", True)
    settings.setdefault("raidSeasonEndAt", "")
    settings.setdefault("warCycleId", "war-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    base["settings"] = settings
    for field in ("warPoints", "notifications", "finalizedSeasons"):
        if base.get(field) is None:
            base[field] = []
    if not isinstance(base.get("warPoints"), dict):
        base["warPoints"] = {}
    return base


state = load()


class BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def crypt(value, decrypt=False):
    raw = base64.b64decode(value[6:]) if decrypt else value.encode("utf-8")
    buf = ctypes.create_string_buffer(raw)
    src = BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    out = BLOB()
    fn = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    ok = fn(ctypes.byref(src), None if decrypt else "Tacticus Management", None, None, None, 1, ctypes.byref(out))
    if not ok:
        raise OSError("Windows DPAPI encryption error")
    try:
        data = ctypes.string_at(out.pbData, out.cbData)
        return data.decode("utf-8") if decrypt else "dpapi:" + base64.b64encode(data).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def save():
    with lock:
        temp = STORE.with_suffix(".tmp")
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, STORE)


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def parse_time(value):
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value))
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed
    except (TypeError, ValueError):
        return None


def normalize_deadline(value):
    if not value:
        return ""
    parsed = dt.datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return parsed.isoformat(timespec="minutes")


def api(path, key=None):
    if key is None:
        key = crypt(state.get("apiKey", ""), True) if state.get("apiKey") else ""
    if not key:
        raise ValueError("API-ключ ещё не добавлен.")
    request = urllib.request.Request(
        API + path,
        headers={"X-API-KEY": key, "Accept": "application/json", "User-Agent": "TacticusManagement/0.2"},
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError("API отклонил ключ. Проверьте разрешения Guild и Guild Raid; ключ должен принадлежать лидеру или соруководителю.") from None
        raise ValueError("Официальный Tacticus API вернул ошибку HTTP " + str(exc.code) + ".") from None
    except (urllib.error.URLError, TimeoutError):
        raise ValueError("Не удалось связаться с официальным Tacticus API.") from None


def member_map(guild):
    return {str(member.get("userId", "")): member for member in (guild or {}).get("members", []) if member.get("userId") is not None}


def raid_metrics(raid):
    counts, boss_counts, damage = {}, {}, {}
    for entry in (raid or {}).get("entries") or []:
        uid = str(entry.get("userId", ""))
        if not uid:
            continue
        counts[uid] = counts.get(uid, 0) + 1
        if str(entry.get("encounterType", "")).lower() == "boss":
            boss_counts[uid] = boss_counts.get(uid, 0) + 1
        try:
            damage[uid] = damage.get(uid, 0) + int(entry.get("damageDealt") or 0)
        except (TypeError, ValueError):
            pass
    return counts, boss_counts, damage


def action_for_role(role):
    role = str(role or "MEMBER").upper().replace(" ", "_")
    if role in ("LEADER", "CO_LEADER", "COLEADER"):
        return "высказать претензию"
    if role == "OFFICER":
        return "на понижение"
    return "на удаление"


def add_record(kind, user_id, description, record_id, **extra):
    if any(item.get("id") == record_id for item in state.get("records", [])):
        return
    row = {
        "id": record_id, "kind": kind, "userId": str(user_id),
        "playerName": state.get("nicknames", {}).get(str(user_id)) or ("Участник " + str(user_id)[-5:]),
        "description": description, "created": now_iso(), "automatic": True,
    }
    row.update(extra)
    state.setdefault("records", []).insert(0, row)


def add_notification(key, title, body):
    if any(item.get("key") == key for item in state.get("notifications", [])):
        return False
    row = {
        "id": uuid.uuid4().hex, "key": key, "title": title, "body": body,
        "created": now_iso(), "read": False,
    }
    state.setdefault("notifications", []).insert(0, row)
    return True


def ranked(members, values):
    rows = []
    for uid, value in values.items():
        member = members.get(uid)
        if member is None:
            continue
        try:
            value = int(value or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            rows.append((uid, value))
    rows.sort(key=lambda pair: (-pair[1], pair[0]))
    result, prior, rank = [], None, 0
    for position, (uid, value) in enumerate(rows, 1):
        if value != prior:
            rank = position
            prior = value
        if rank <= 3:
            result.append((rank, uid, value))
    return result


def finalize_raid_season(guild, raid, season):
    season_id = str(season)
    if season_id in state.setdefault("finalizedSeasons", []):
        return
    members = member_map(guild)
    counts, boss_counts, damage = raid_metrics(raid)
    settings = state.get("settings", {})
    raid_norm = int(settings.get("raidNorm", 7))
    for uid, member in members.items():
        if counts.get(uid, 0) >= raid_norm:
            continue
        role_action = action_for_role(member.get("role"))
        label = state.get("nicknames", {}).get(uid) or ("Участник " + uid[-5:])
        add_record(
            "violation", uid,
            f"Рейды, сезон {season}: {counts.get(uid, 0)}/{raid_norm} атак — {role_action}.",
            f"auto:raid:{season_id}:violation:{uid}", action=role_action, scope="raid", cycle=str(season),
        )
    for rank, uid, value in ranked(members, counts):
        add_record(
            "achievement", uid,
            f"Рейды, сезон {season}: {rank}-е место по числу атак — {value}.",
            f"auto:raid:{season_id}:attacks:{uid}", metric="raid_attacks", value=value, rank=rank,
            scope="raid", cycle=str(season),
        )
    for rank, uid, value in ranked(members, damage):
        add_record(
            "achievement", uid,
            f"Рейды, сезон {season}: {rank}-е место по урону — {value:,}.",
            f"auto:raid:{season_id}:damage:{uid}", metric="raid_damage", value=value, rank=rank,
            scope="raid", cycle=str(season),
        )
    state.setdefault("finalizedSeasons", []).append(season_id)
    state["finalizedSeasons"] = state["finalizedSeasons"][-30:]


def finish_war(reset=True):
    members = member_map(state.get("guild"))
    settings = state.get("settings", {})
    if not settings.get("warCycleActive", True):
        return False
    norm = int(settings.get("warNorm", 5))
    cycle = str(settings.get("warCycleId") or "war-unknown")
    actions = state.get("warActions", {})
    points = state.get("warPoints", {})
    for uid, member in members.items():
        count = int(actions.get(uid, 0) or 0)
        if count < norm:
            role_action = action_for_role(member.get("role"))
            add_record(
                "violation", uid, f"Война: {count}/{norm} атак — {role_action}.",
                f"auto:{cycle}:violation:{uid}", action=role_action, scope="war", cycle=cycle,
            )
        if count == 10:
            add_record(
                "achievement", uid, "Война: выполнены все 10 из 10 атак.",
                f"auto:{cycle}:ten-attacks:{uid}", metric="war_attacks", value=10, rank=1,
                scope="war", cycle=cycle,
            )
    numeric_points = {}
    for uid, value in points.items():
        try:
            numeric_points[str(uid)] = int(value or 0)
        except (TypeError, ValueError):
            pass
    best = max(numeric_points.values(), default=0)
    if best > 0:
        for uid, value in numeric_points.items():
            if value == best and uid in members:
                add_record(
                    "achievement", uid, f"Война: лучший результат по очкам — {value:,}.",
                    f"auto:{cycle}:war-points:{uid}", metric="war_points", value=value, rank=1,
                    scope="war", cycle=cycle,
                )
    if reset:
        state["warActions"] = {}
        state["warPoints"] = {}
        settings["warCycleId"] = "war-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        settings["warBattleStartsAt"] = ""
        settings["warBattleEndAt"] = ""
        settings["warPhase"] = "preparation"
        settings["warCycleActive"] = False
        state["settings"] = settings
    return True


def evaluate_alerts():
    with lock:
        settings = state.get("settings", {})
        now = dt.datetime.now().astimezone()
        members = member_map(state.get("guild"))
        if not members:
            return
        war_start = parse_time(settings.get("warBattleStartsAt"))
        if settings.get("warPhase") == "preparation" and war_start and now >= war_start:
            settings["warPhase"] = "battle"
            settings["warCycleActive"] = True
            state["settings"] = settings
            save()
        if settings.get("warPhase") == "battle":
            war_end = parse_time(settings.get("warBattleEndAt"))
            if war_end and now >= war_end and settings.get("warCycleActive", True):
                finish_war(reset=True)
                save()
            elif war_end and war_end > now and now >= war_end - dt.timedelta(hours=6):
                below = []
                norm = int(settings.get("warNorm", 5))
                for uid, member in members.items():
                    count = int(state.get("warActions", {}).get(uid, 0) or 0)
                    if count < norm:
                        name = state.get("nicknames", {}).get(uid) or ("Участник " + uid[-5:])
                        below.append(f"{name} — {count}/{norm}")
                if below:
                    cycle = settings.get("warCycleId", "war")
                    key = f"war:{cycle}:six-hours:{settings.get('warBattleEndAt')}"
                    add_notification(key, "Война заканчивается через 6 часов", "Ниже нормы атак: " + "; ".join(below))
        raid_end = parse_time(settings.get("raidSeasonEndAt"))
        if raid_end and raid_end > now:
            counts, boss_counts, _ = raid_metrics(state.get("raid"))
            season = str((state.get("raid") or {}).get("season", "unknown"))
            boss_norm = int(settings.get("raidBossNorm", 3))
            raid_norm = int(settings.get("raidNorm", 7))
            if now >= raid_end - dt.timedelta(days=3):
                below_boss = []
                for uid in members:
                    count = boss_counts.get(uid, 0)
                    if count < boss_norm:
                        name = state.get("nicknames", {}).get(uid) or ("Участник " + uid[-5:])
                        below_boss.append(f"{name} — {count}/{boss_norm}")
                if below_boss:
                    add_notification(
                        f"raid:{season}:three-days:{settings.get('raidSeasonEndAt')}",
                        "Рейды: до конца сезона 3 дня",
                        "Меньше атак по боссам: " + "; ".join(below_boss),
                    )
            if now >= raid_end - dt.timedelta(days=1):
                below_total = []
                for uid in members:
                    count = counts.get(uid, 0)
                    if count < raid_norm:
                        name = state.get("nicknames", {}).get(uid) or ("Участник " + uid[-5:])
                        below_total.append(f"{name} — {count}/{raid_norm}")
                if below_total:
                    add_notification(
                        f"raid:{season}:one-day:{settings.get('raidSeasonEndAt')}",
                        "Рейды: до конца сезона 1 день",
                        "Ниже нормы атак за сезон: " + "; ".join(below_total),
                    )
        elif raid_end and now >= raid_end:
            raid = state.get("raid") or {}
            season = raid.get("season")
            if season is not None:
                finalize_raid_season(state.get("guild") or {}, raid, season)
        save()


def sync():
    with lock:
        state["syncAttemptAt"] = now_iso()
        save()
    try:
        guild = api("/guild").get("guild", {})
        raid = api("/guildRaid")
        with lock:
            previous_guild = state.get("guild") or {}
            previous_raid = state.get("raid") or {}
            previous_season = previous_raid.get("season")
            next_season = raid.get("season")
            if previous_season is not None and next_season is not None and str(previous_season) != str(next_season):
                finalize_raid_season(previous_guild, previous_raid, previous_season)
                settings = dict(state.get("settings", {}))
                settings["raidSeasonEndAt"] = ""
                state["settings"] = settings
            state["guild"] = guild
            state["raid"] = raid
            state["syncedAt"] = now_iso()
            state["syncError"] = ""
            save()
        evaluate_alerts()
        return True
    except Exception as exc:
        with lock:
            state["syncError"] = str(exc)
            save()
        return False


def periodic():
    while True:
        time.sleep(ALERT_INTERVAL)
        with lock:
            last_attempt = parse_time(state.get("syncAttemptAt"))
        if last_attempt is None or (dt.datetime.now().astimezone() - last_attempt).total_seconds() >= SYNC_INTERVAL:
            sync()
        else:
            evaluate_alerts()


def safe_state():
    with lock:
        guild = state.get("guild") or {}
        raid = state.get("raid") or {}
        nicknames = state.get("nicknames", {})
        actions = state.get("warActions", {})
        points = state.get("warPoints", {})
        counts, boss_counts, damage = raid_metrics(raid)
        settings = state.get("settings", {})
        members = []
        for member in guild.get("members", []):
            uid = str(member.get("userId", ""))
            members.append({
                "userId": uid, "nickname": nicknames.get(uid, ""),
                "level": member.get("level", "—"), "role": member.get("role", ""),
                "lastActivityOn": member.get("lastActivityOn"),
                "war": int(actions.get(uid, 0) or 0), "warPoints": int(points.get(uid, 0) or 0),
                "raids": counts.get(uid, 0), "raidBossAttacks": boss_counts.get(uid, 0),
                "raidDamage": damage.get(uid, 0),
            })
        notifications = state.get("notifications", [])
        return {
            "guild": {
                "name": guild.get("name", ""), "tag": guild.get("guildTag", ""),
                "level": guild.get("level", ""), "members": members,
            },
            "season": raid.get("season"), "raidEntries": len(raid.get("entries") or []),
            "syncedAt": state.get("syncedAt"), "syncAttemptAt": state.get("syncAttemptAt"),
            "syncError": state.get("syncError"), "hasKey": bool(state.get("apiKey")),
            "records": state.get("records", []), "settings": settings,
            "notifications": notifications,
            "notificationUnread": sum(1 for item in notifications if not item.get("read")),
        }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        size = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(size) or b"{}")

    def do_GET(self):
        if self.path == "/api/health":
            self.send_response(204)
            self.send_header("X-Application", "Tacticus Management")
            self.end_headers()
            return
        if self.path == "/api/state":
            self.send_json(safe_state())
            return
        if self.path == "/api/notifications":
            with lock:
                items = state.get("notifications", [])
                unread = sum(1 for item in items if not item.get("read"))
                self.send_json({"items": items, "unreadCount": unread})
            return
        if self.path == "/":
            self.path = "/index.html"
        file_path = (ROOT / "static" / self.path.lstrip("/")).resolve()
        if ROOT / "static" not in file_path.parents or not file_path.is_file():
            self.send_error(404)
            return
        data = file_path.read_bytes()
        content_type = "text/html; charset=utf-8" if file_path.suffix == ".html" else (
            "text/javascript; charset=utf-8" if file_path.suffix == ".js" else "text/css; charset=utf-8"
        )
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            data = self.body()
            if self.path == "/api/settings":
                key = str(data.get("apiKey", "")).strip()
                if not key and not state.get("apiKey"):
                    raise ValueError("Введите API-ключ.")
                if key:
                    guild = api("/guild", key).get("guild", {})
                    raid = api("/guildRaid", key)
                    with lock:
                        state["apiKey"] = crypt(key)
                        state["guild"] = guild
                        state["raid"] = raid
                        state["syncedAt"] = now_iso()
                        state["syncAttemptAt"] = state["syncedAt"]
                        state["syncError"] = ""
                        save()
                else:
                    sync()
                self.send_json({"ok": not state.get("syncError"), "state": safe_state()})
                return
            if self.path == "/api/sync":
                ok = sync()
                self.send_json({"ok": ok, "state": safe_state()})
                return
            if self.path == "/api/config":
                with lock:
                    settings = dict(state.get("settings", {}))
                    for field, low, high in (("warNorm", 0, 10), ("raidNorm", 0, 999), ("raidBossNorm", 0, 999)):
                        if field in data:
                            settings[field] = max(low, min(high, int(data[field])))
                    if "warPhase" in data:
                        phase = str(data["warPhase"])
                        if phase not in ("preparation", "battle"):
                            raise ValueError("Выберите подготовку или боевые действия.")
                        settings["warPhase"] = phase
                        if phase == "battle":
                            settings["warCycleActive"] = True
                    if "warBattleStartsAt" in data:
                        settings["warBattleStartsAt"] = normalize_deadline(data["warBattleStartsAt"])
                    if "warBattleEndAt" in data:
                        settings["warBattleEndAt"] = normalize_deadline(data["warBattleEndAt"])
                    if "raidSeasonEndAt" in data:
                        settings["raidSeasonEndAt"] = normalize_deadline(data["raidSeasonEndAt"])
                    state["settings"] = settings
                    save()
                evaluate_alerts()
                self.send_json({"ok": True, "state": safe_state()})
                return
            if self.path == "/api/war":
                uid = str(data.get("userId", ""))
                if not uid:
                    raise ValueError("Нет идентификатора участника.")
                with lock:
                    if "count" in data:
                        state.setdefault("warActions", {})[uid] = max(0, min(10, int(data["count"])))
                    if "points" in data:
                        state.setdefault("warPoints", {})[uid] = max(0, min(999999999, int(data["points"])))
                    state.setdefault("settings", {})["warCycleActive"] = True
                    save()
                self.send_json({"ok": True, "state": safe_state()})
                return
            if self.path in ("/api/war/finish", "/api/war/reset"):
                with lock:
                    finalized = finish_war(reset=True)
                    save()
                self.send_json({"ok": True, "finalized": finalized, "state": safe_state()})
                return
            if self.path == "/api/nickname":
                uid = str(data.get("userId", ""))
                name = str(data.get("nickname", "")).strip()[:40]
                if not uid:
                    raise ValueError("Нет идентификатора участника.")
                with lock:
                    if name:
                        state.setdefault("nicknames", {})[uid] = name
                    else:
                        state.setdefault("nicknames", {}).pop(uid, None)
                    save()
                self.send_json({"ok": True, "state": safe_state()})
                return
            if self.path == "/api/record":
                kind = data.get("kind")
                uid = str(data.get("userId", ""))
                description = str(data.get("description", "")).strip()[:300]
                if kind not in ("violation", "warning", "achievement") or not uid or not description:
                    raise ValueError("Выберите участника и укажите описание.")
                with lock:
                    state.setdefault("records", []).insert(0, {
                        "id": uuid.uuid4().hex, "kind": kind, "userId": uid,
                        "description": description, "created": now_iso(), "automatic": False,
                    })
                    save()
                self.send_json({"ok": True, "state": safe_state()})
                return
            if self.path == "/api/record/delete":
                with lock:
                    state["records"] = [record for record in state.get("records", []) if record.get("id") != str(data.get("id"))]
                    save()
                self.send_json({"ok": True, "state": safe_state()})
                return
            if self.path == "/api/notifications/read":
                with lock:
                    for item in state.get("notifications", []):
                        if item.get("id") == str(data.get("id")):
                            item["read"] = True
                            item["readAt"] = now_iso()
                    save()
                self.send_json({"ok": True, "state": safe_state()})
                return
            if self.path == "/api/notifications/read-all":
                with lock:
                    for item in state.get("notifications", []):
                        item["read"] = True
                        item.setdefault("readAt", now_iso())
                    save()
                self.send_json({"ok": True, "state": safe_state()})
                return
            self.send_error(404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 400)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        if state.get("apiKey"):
            threading.Thread(target=sync, daemon=True).start()
        threading.Thread(target=periodic, daemon=True).start()
        print("Tacticus Management listening on http://127.0.0.1:%d" % PORT, flush=True)
        server.serve_forever()
