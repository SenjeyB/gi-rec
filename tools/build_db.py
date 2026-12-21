#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_db.py

Собирает базу отрядов для gi-rec из KQM Sim Database.
Эндпоинт: GET https://db.kqm.gg/api/db?q=<urlencoded JSON>
где JSON = {"query": {...}, "limit": N, "skip": M, "sort": {...}}

ВАЖНО про новый API (бывший simpact.app, он умер — 404):
у него allowlist полей и операторов. Разрешены только
  поля:      summary.mode, summary.target_count, summary.char_names,
             summary.mean_dps_per_target, summary.sim_duration.mean,
             description, submitter, accepted_tags, create_date
  операторы: $in $nin $ne $gt $gte $lt $lte $and $or $regex $options
Запрещены summary.team (и все вложенные), $size, $not, $elemMatch, $exists.
Поэтому фильтровать по созвездиям и оружию на сервере больше НЕЛЬЗЯ —
качаем всё и фильтруем локально. Это и к лучшему: для тогла "отряды на R1
легендарках" и для фильтра по своим пушкам всё равно нужен полный набор.

Выход:
  gi-rec/data/db.json    — структурированная база (отряды -> сборки -> персонажи)
  gi-rec/data/refs.json  — справочник оружия/сетов/персонажей для UI
  gi-rec/teams.json      — старый плоский формат, только с флагом --legacy

Использование:
  py build_db.py                 # скачать и собрать всё
  py build_db.py --icons         # ещё и скачать иконки оружия/сетов
  py build_db.py --cache x.jsonl # работать с локальным кэшем, не дёргая API
"""

import os
import glob
import re
import json
import time
import argparse
import datetime
import urllib.parse
import urllib.request
import urllib.error
from functools import lru_cache
from typing import Dict, List, Tuple, Optional

API_URL = "https://db.kqm.gg/api/db"
SIM_URL = "https://db.kqm.gg/db/{id}"
PAGE_LIMIT = 100          # жёсткий максимум API, больше -> 400 "Invalid page."

YATTA_BASE = "https://gi.yatta.moe/api/v2"
YATTA = YATTA_BASE + "/en"
GCSIM_CHARS = "https://raw.githubusercontent.com/genshinsim/gcsim/main/pkg/shortcut/character.dm.go"

ROOT = os.path.dirname(os.path.abspath(__file__))
# скрипт лежит в gi-rec/tools/ — сайт уровнем выше
SITE = os.environ.get("GIREC_SITE") or os.path.dirname(ROOT)
DATA = os.path.join(SITE, "data")
STYGIAN = os.path.join(ROOT, "stygian_snapshot.json")
COMMUNITY = os.path.join(ROOT, "community_sims.json")
VARIANTS = os.path.join(ROOT, "build_variants.json")
MHYDPS = os.path.join(ROOT, "mhydps_snapshot.json")
YSHELPER = os.path.join(ROOT, "yshelper_snapshot.json")
FREE_WEAPONS = {"exaiphanesblade"}
SET_ALIASES = {"disenchantmentinthedeepshadow": "disenchantmentindeepshadow"}
RU_SET_FALLBACKS = {
    "heartofthefurnace": "Сердце горна",
    "scarletproof": "Багряное доказательство",
}
CATALOG_FALLBACKS = {
    "weapon": {
        "12438": {"rank": 4, "type": "WEAPON_CLAYMORE", "icon": "UI_EquipIcon_Claymore_NatlanEventVennessa",
                  "en": "Blazing Lionfang", "ru": "Пламенный клык льва"},
        "15517": {"rank": 5, "type": "WEAPON_BOW", "icon": "UI_EquipIcon_Bow_Ullr",
                  "en": "Silverdawn", "ru": "Серебряный рассвет"},
        "12517": {"rank": 5, "type": "WEAPON_CLAYMORE", "icon": "UI_EquipIcon_Claymore_Anchor",
                  "en": "Torrents of Spring", "ru": "Вешнее половодье"},
    },
    "reliquary": {
        "15049": {"icon": "UI_RelicIcon_15049_4", "en": "Epochal Advent", "ru": "Эпохальное пришествие"},
    },
}
IN_CI = os.environ.get("GITHUB_ACTIONS") == "true"


def ci_warning(msg: str) -> None:
    """В GitHub Actions предупреждение видно на странице запуска."""
    print(f"::warning::{msg}" if IN_CI else f"ВНИМАНИЕ: {msg}")


def write_json(path: str, obj, **dump) -> bool:
    """Пишет файл, только если содержимое изменилось: иначе автообновление
    коммитило бы каждый запуск. Возвращает True, если файл переписан."""
    text = json.dumps(obj, ensure_ascii=False, **dump)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            if f.read() == text:
                return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def same_except_generated(path: str, obj: dict) -> Optional[str]:
    """Если старый файл совпадает с obj во всём, кроме метки generated, —
    возвращает старую метку: тогда база не считается новой."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            old = json.load(f)
    except Exception:  # noqa: BLE001
        return None
    a = {k: v for k, v in old.items() if k != "generated"}
    b = {k: v for k, v in obj.items() if k != "generated"}
    return old.get("generated") if a == b else None

LANGS = ("en", "ru")
# Статы артефактов выносим из основной базы в шарды: они нужны только когда
# игрок раскрывает карточку отряда, а весят больше самой базы.
SHARD_SIZE = 250

# --- стандарт KQM (compendium.keqingmains.com) -------------------------------
# Артефакты: 40 роллов сабстатов — 20 фиксированных (по 2 на каждый из 10 статов)
# плюс 20 распределяемых. Ниже — цена одного ролла для 5* артефакта.
KQM_ROLL = {
    "def%": 0.062, "def": 19.68, "hp": 253.94, "hp%": 0.0496, "atk": 16.54,
    "atk%": 0.0496, "er": 0.0551, "em": 19.82, "cr": 0.0331, "cd": 0.0662,
}
SUB_KEYS = set(KQM_ROLL)
# фиксированный порядок для компактного хранения в db.json
SUB_ORDER = ["hp", "hp%", "atk", "atk%", "def", "def%", "er", "em", "cr", "cd"]
# Мейн-статы 5* артефакта 20 уровня. Цветок (hp) и перо (atk) фиксированы; по
# значению остальных считаем, сколько деталей отдано под стат (em=561 — три).
MAIN_VALUE = {
    "hp": 4780.0, "atk": 311.0, "hp%": 0.466, "atk%": 0.466, "def%": 0.583,
    "em": 186.5, "er": 0.518, "cr": 0.311, "cd": 0.622, "heal": 0.359,
}
ELEMENTAL_GOBLETS = ("pyro", "hydro", "electro", "cryo", "anemo", "geo", "dendro", "phys")
for _el in ELEMENTAL_GOBLETS:
    MAIN_VALUE.setdefault(_el + "%", 0.583 if _el == "phys" else 0.466)
# стат=значение, возможно с множителями: cr=0.0331*8, def=19.68*2*0.84, atk%=.099
STAT_RE = re.compile(r"([a-z]+(?:-[a-z]+)*%?)\s*=\s*(-?[0-9]*\.?[0-9]+(?:\s*\*\s*-?[0-9]*\.?[0-9]+)*)", re.I)


# ---------------------------------------------------------------- утилиты

def slug(s: str) -> str:
    """Ключ в стиле gcsim: только строчные буквы и цифры."""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def http(url: str, tries: int = 5, timeout: int = 120) -> bytes:
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:120]
            last = f"HTTP {e.code}: {body}"
            if e.code == 400:            # осмысленная ошибка валидации — не ретраим
                raise RuntimeError(f"{last}\nURL: {url[:200]}")
        except Exception as e:           # noqa: BLE001 — сеть, ретраим
            last = str(e)
        if attempt < tries - 1:
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"не удалось скачать {url[:120]}: {last}")


def fetch_json(url: str) -> dict:
    return json.loads(http(url).decode("utf-8"))


# ---------------------------------------------------------- загрузка симов

def fetch_page(query: dict, limit: int, skip: int) -> List[dict]:
    payload = {"query": query, "limit": limit, "skip": skip, "sort": {"create_date": -1}}
    url = API_URL + "?q=" + urllib.parse.quote(json.dumps(payload, ensure_ascii=False))
    return fetch_json(url).get("data") or []


def _stat_values(text: str) -> List[Tuple[str, float]]:
    """Пары (стат, значение) из "add stats ..."; множители перемножаем."""
    out = []
    for stat, expr in STAT_RE.findall(text):
        v = 1.0
        for part in expr.split("*"):
            v *= float(part)
        out.append((stat.lower(), v))
    return out


def _main_pieces(found: List[Tuple[str, float]]) -> Optional[List[str]]:
    """Если строка — мейн-статы (цветок, перо и до трёх деталей песок/кубок/корона),
    возвращает статы песка, кубка и короны. Иначе None: это сабстаты или сумма
    всех статов артефактов разом."""
    hp = [v for s, v in found if s == "hp"]
    atk = [v for s, v in found if s == "atk"]
    if hp or atk:
        # цветок и перо: 5* (4780/311) или 4* (3571/232); больше — уже сумма с сабами
        if len(hp) != 1 or len(atk) != 1 or not (3000 <= hp[0] <= 4800 and 200 <= atk[0] <= 312):
            return None
    pieces: List[str] = []
    for stat, v in found:
        if stat in ("hp", "atk"):
            continue
        base = MAIN_VALUE.get(stat)
        if base is None:                  # плоская защита и т.п. мейном не бывает
            return None
        n = int(round(v / base))
        if n > 3:                         # опечатка в единицах (cr=31.1) — одна деталь
            n = 1
        if n < 1 or v < 0.7 * base * n:   # 4* мейн ~0.75 от 5*, сабы гораздо меньше
            return None
        pieces += [stat] * n
    return pieces if len(pieces) <= 3 else None


def _rolls(stat: str, value: float) -> float:
    """Число роллов по цене KQM; у живых аккаунтов выходит дробным."""
    r = round(value / KQM_ROLL[stat], 1)
    return max(r, 0.0)


def _finish_slot(slot: dict) -> None:
    """Раскладывает строки "add stats" персонажа на мейны, сабы или итог.

    Встречаются три записи: мейны и сабы отдельными строками (сабы бывают одной
    строкой KQM base*N, реальными числами или построчно на каждый артефакт), либо
    одна строка с суммой всех статов артефактов — её на мейны и сабы честно не
    разложить, поэтому она хранится как итог."""
    main: List[str] = []
    rest: Dict[str, float] = {}
    has_main = False
    for found in slot.pop("lines", []):
        pieces = _main_pieces(found)
        if pieces is not None:
            main += pieces
            has_main = True
            continue
        for stat, v in found:
            rest[stat] = rest.get(stat, 0.0) + v
    slot["main"], slot["subs"], slot["total"] = [], {}, None
    if has_main:
        slot["main"] = main
        slot["subs"] = {k: _rolls(k, v) for k, v in rest.items() if k in KQM_ROLL}
    elif rest:
        slot["total"] = {k: round(v, 4) for k, v in rest.items()}


def parse_config(cfg: str) -> Dict[str, dict]:
    """Разбирает текст gcsim-конфига: мейн-статы и сабстаты по персонажам.

    Имя персонажа в конфиге может быть алиасом (raiden вместо raidenshogun),
    поэтому ключи возвращаются как есть — сопоставление делает вызывающий.
    """
    out: Dict[str, dict] = {}
    for raw in (cfg or "").split("\n"):
        line = raw.split("#", 1)[0].strip().rstrip(";").strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        who, rest = parts[0].lower(), parts[1]
        slot = out.setdefault(who, {"lines": [], "lvl": None, "talents": None})

        if rest.startswith("char "):
            m = re.search(r"lvl\s*=\s*(\d+)", rest)
            if m:
                slot["lvl"] = int(m.group(1))
            m = re.search(r"talent\s*=\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", rest)
            if m:
                slot["talents"] = [int(x) for x in m.groups()]
        elif rest.startswith("add stats"):
            slot["lines"].append(_stat_values(rest[len("add stats"):]))
    for slot in out.values():
        _finish_slot(slot)
    return out


def kqm_artifacts(subs: Dict[str, float], sets=None, roll_counts=None) -> bool:
    """Бюджет KQMS с допуском одного ролла и штрафом за 4* артефакты."""
    if not subs or set(subs) != SUB_KEYS:
        return False
    four_star_sets = {"instructor", "theexile", "berserker", "scholar", "gambler", "martialartist",
                      "braveheart", "resolutionofsojourner", "defenderswill", "tinymiracle"}
    four_pieces = min(5, sum(pieces for key, pieces in (sets or {}).items() if key in four_star_sets))
    budget = 40 - 2 * four_pieces
    if four_pieces and not roll_counts:
        for scale in (0.8, 1 - 0.04 * four_pieces):
            counts = {key: value / scale for key, value in subs.items()}
            if (all(abs(n - round(n)) <= 0.08 and round(n) >= 2 for n in counts.values())
                    and abs(sum(round(n) for n in counts.values()) - budget) <= 1):
                return True
        return False
    counts = {**subs, **(roll_counts or {})}
    if set(counts) != SUB_KEYS or any(abs(n - round(n)) > 0.05 or n < 2 for n in counts.values()):
        return False
    if four_pieces and any(not (0.8 * counts[key] - 0.1 <= value <= counts[key] + 0.1) for key, value in subs.items()):
        return False
    return abs(round(sum(counts.values())) - budget) <= 1


def audit_community_sim(sim: dict) -> dict:
    legacy = sim.get("simVersion") in {
        "859270fe6e133da958d9fb01b88b128952c10bb3",
        "06e2259a345b36837ce9f4cf1142e5216c503791",
        "fccc18bf19f80b8d3650f945a1c92f9a30d5c9fe",
    }
    kqm_47a6 = sim.get("simVersion") == "47a6bc7d609dcbc7c790b810638c8907ff9bc558"
    supported = legacy or kqm_47a6 or sim.get("simVersion") in {"0d2fce5ef2d2aa7a254ad023c85c6250544ec9ff", "498f60f0071dfb7c2efea9771a2c440cbcc797b1"}
    config = sim.get("config") or ""
    members = sim.get("team") or []
    kqmsim = sim.get("engine") == "kqmsim"
    danica_c1 = (sim.get("engine") == "soldanto" and len(members) == 4
                 and any(m["name"] == "danica" and m.get("cons", 0) >= 1 for m in members)
                 and all((m.get("mods") or {}).get("atk") == 400
                         for m in members if m["name"] != "danica"))
    remaining, sources = {}, {}

    def original(member):
        return member.get("weaponProxy") or {"weapon": member.get("weapon"), "refine": member.get("refine", 1)}

    def close(a, b):
        return abs(a - b) < 0.001

    def replace_weapon(member, weapon, refine):
        member.setdefault("weaponProxy", dict(original(member)))
        member["weapon"], member["refine"] = weapon, refine

    def allocate(member, weapon, values):
        rest = remaining[member["name"]]
        if any(rest.get(stat, 0) + 0.001 < value for stat, value in values.items()):
            return
        for stat, value in values.items():
            rest[stat] = round(rest.get(stat, 0) - value, 6)
        sources[member["name"]].append({"weapon": weapon, "stats": values, "approximate": True})

    for member in members:
        remaining[member["name"]] = dict(member.get("mods") or {})
        sources[member["name"]] = []
        proxy = original(member)
        if ((legacy or kqm_47a6 or kqmsim) and member["name"] in ("vesna", "odette") and proxy["weapon"] == "ironsting"
                and proxy["refine"] == 5 and close(member.get("mods", {}).get("atk%", 0), 0.32)
                and member.get("mods", {}).get("em", 0) >= 135
                and re.search(rf"{member['name']}\s+add\s+stats[^\n]*крафт\s*[рr]\s*5", config, re.I)):
            replace_weapon(member, "emberwell", 5)
            allocate(member, "emberwell", {"atk%": 0.32, "em": 135})
        if (legacy and member["name"] == "sandrone" and proxy["weapon"] == "earthshaker"
                and proxy["refine"] == 5 and close(member.get("mods", {}).get("em", 0), 128)
                and close(member.get("mods", {}).get("atk%", 0), 0.32)):
            replace_weapon(member, "bladeofatonement", 5)
            allocate(member, "bladeofatonement", {"em": 128, "atk%": 0.32})
        if ((legacy or kqm_47a6) and member["name"] == "linnea" and proxy["weapon"] == "slingshot"
                and proxy["refine"] == 5 and close(member.get("mods", {}).get("em", 0), 128)
                and close(member.get("mods", {}).get("cr", 0), -0.036)
                and re.search(r'linnea\s+add\s+weapon[^\n]*#\s*new bp bow', config, re.I)):
            replace_weapon(member, "jadevista", 1)
            allocate(member, "jadevista", {"em": 128, "cr": -0.036})
        if member["name"] == "odette" and proxy["weapon"] in ("lionsroar", "exaiphanesblade"):
            mods = member.get("mods") or {}
            if ((kqm_47a6 or kqmsim) and proxy == {"weapon": "lionsroar", "refine": 1}
                    and re.search(r"odette\s+add\s+stats[^\n]*\bветвь\b", config, re.I)):
                for reaction in ("stellar-swirl%", "stellar-conduct%"):
                    bonus = {"atk%": -0.233, reaction: 0.24, "cd": 0.551}
                    if all(close(mods.get(stat, 0), value) for stat, value in bonus.items()):
                        replace_weapon(member, "newbough", 1)
                        allocate(member, "newbough", bonus)
                        break
            em = mods.get("em", 0)
            event_r5 = re.search(r"odette\s+add\s+stats[^\n]*ивент\s*[рr]\s*5", config, re.I)
            event_proxy = proxy["weapon"] == "lionsroar" or (
                kqmsim and proxy["refine"] == 5 and close(em, 208))
            labeled = (supported or kqmsim) and event_r5 and any(close(em, n) for n in (204, 208, 309))
            two_stacks = kqmsim and proxy["weapon"] == "lionsroar" and close(em, 208) and set(mods) == {"em"}
            if (event_proxy and labeled) or two_stacks:
                replace_weapon(member, "silverlight", 5)
                allocate(member, "silverlight", {"em": 204 if close(em, 204) else 208})

    bows = [m for m in members if original(m)["weapon"] == "theviridescenthunt"
            and original(m)["refine"] == 1]
    party_em = any(any(close(rest.get("em", 0), n) for n in (101, 150)) for rest in remaining.values())
    if supported and len(bows) == 1 and (close(remaining[bows[0]["name"]].get("er", 0), 0.2) or party_em):
        bow = bows[0]
        replace_weapon(bow, "breezebornerefrain", 1)
        if close(remaining[bow["name"]].get("er", 0), 0.2):
            allocate(bow, "breezebornerefrain", {"er": 0.2})
        for member in members:
            em = remaining[member["name"]].get("em", 0)
            if any(close(em, n) for n in (101, 150)):
                allocate(member, "breezebornerefrain", {"em": em})

    for member in members:
        unknown = {stat: value for stat, value in remaining[member["name"]].items() if abs(value) > 0.001}
        if danica_c1 and member["name"] != "danica":
            unknown.pop("atk")
        if (kqm_47a6 and member["name"] == "albedo" and close(unknown.get("geo%", 0), 0.125)
                and re.search(r"albedo\s+add\s+stats\s+geo%=0\.125;\s*#albedo A1\b", config)):
            unknown.pop("geo%")
        for key, value in (("modifierSources", sources[member["name"]]), ("unverifiedModifiers", unknown)):
            if value:
                member[key] = value
            else:
                member.pop(key, None)
        member["kqmArt"] = member.get("kqmArtOverride") is True or (
            kqm_artifacts(member.get("subs") or {}, member.get("sets"), member.get("rollCounts"))
            and not unknown and not member.get("total")
        )
    if sim.get("reconstructed"):
        sim["assumed"] = True
    elif any(m.get("weaponProxy") for m in members):
        sim.setdefault("assumed", True)
    return sim


def slim(entry: dict, alias: Optional[Dict[str, str]] = None) -> dict:
    """Оставляем только нужное: stats/snapshot — огромные массивы, они не нужны.
    Конфиг разбираем сразу и храним результат, а не исходный текст."""
    s = entry.get("summary") or {}
    cfg = parse_config(entry.get("config") or "")
    # в конфиге персонаж может быть записан алиасом (raiden вместо raidenshogun)
    # Ротация тоже может звать персонажа алиасом (yoi skill) — такой слот пустой и
    # не должен затирать слот со статами, записанный под полным именем.
    def has_stats(sl: dict) -> bool:
        return bool(sl.get("main") or sl.get("subs") or sl.get("total"))

    canon_cfg = {}
    for who, slot in cfg.items():
        canon = (alias or {}).get(who, who)
        cur = canon_cfg.get(canon)
        if cur is None or (has_stats(slot) and not has_stats(cur)):
            canon_cfg[canon] = slot
        canon_cfg.setdefault(who, slot)

    team = []
    for m in (s.get("team") or []):
        name = m.get("name")
        slot = canon_cfg.get((name or "").lower()) or {}
        subs = slot.get("subs") or {}
        team.append({
            "name": name,
            "element": m.get("element"),
            "cons": int(m.get("cons") or 0),
            "weapon": (m.get("weapon") or {}).get("name"),
            "refine": int((m.get("weapon") or {}).get("refine") or 1),
            "sets": m.get("sets") or {},
            "main": list(slot.get("main") or []),
            "subs": subs,
            "total": slot.get("total"),
            "kqmArt": kqm_artifacts(subs, m.get("sets")),
            "talents": slot.get("talents"),
            "lvl": slot.get("lvl"),
        })

    return {
        "id": entry.get("_id"),
        "created": entry.get("create_date"),
        "desc": entry.get("description"),
        "by": entry.get("submitter"),
        "mode": s.get("mode"),
        "targets": s.get("target_count"),
        "chars": s.get("char_names") or [],
        "dps": s.get("mean_dps_per_target") or 0,
        "dur": (s.get("sim_duration") or {}).get("mean"),
        "team": team,
    }


def normalize_sim(s: dict) -> dict:
    """Приводит запись к форме slim(). Кэши, снятые раньше, могли хранить
    оружие вложенным объектом {"name":..., "refine":...} — разворачиваем."""
    for m in s.get("team") or []:
        w = m.get("weapon")
        if isinstance(w, dict):
            m["weapon"] = w.get("name")
            m.setdefault("refine", int(w.get("refine") or 1))
        m["cons"] = int(m.get("cons") or 0)
        m["refine"] = int(m.get("refine") or 1)
        m["sets"] = m.get("sets") or {}
        m["total"] = m.get("total") or None
        if not s.get("origin") and "subs" in m:
            m["kqmArt"] = (kqm_artifacts(m["subs"], m["sets"], m.get("rollCounts"))
                           and not m["total"] and not m.get("unverifiedModifiers"))
    s["chars"] = s.get("chars") or []
    s["dps"] = s.get("dps") or 0
    return s


def fetch_all_sims(alias: Optional[Dict[str, str]] = None, pause: float = 0.12) -> List[dict]:
    # симы против одной цели; размер отряда отфильтруем локально, потому что
    # $size новый API не принимает. Режимов два: старые симы — TTK (mode 2),
    # новые KQM пишет в mode 0 (с середины октября 2026, id вида kqm-<uuid>)
    query = {"summary.mode": {"$in": [0, 2]}, "summary.target_count": 1}
    out: List[dict] = []
    skip = 0
    while True:
        page = fetch_page(query, PAGE_LIMIT, skip)
        out.extend(slim(e, alias) for e in page)
        if skip % 1000 == 0:
            print(f"  skip={skip}: всего {len(out)}", flush=True)
        if len(page) < PAGE_LIMIT:
            break
        skip += PAGE_LIMIT
        time.sleep(pause)
    return out


# -------------------------------------------------------------- справочники

@lru_cache(maxsize=None)
def game_catalog(kind: str):
    localized = {lang: fetch_json(f"{YATTA_BASE}/{lang}/{kind}")["data"]["items"] for lang in LANGS}
    for item_id, item in CATALOG_FALLBACKS.get(kind, {}).items():
        fields = {k: v for k, v in item.items() if k not in LANGS}
        for lang in LANGS:
            localized[lang].setdefault(item_id, {"id": int(item_id), **fields, "name": item[lang]})
    english = {}
    for item_id in sorted(set().union(*(items.keys() for items in localized.values()))):
        primary = localized["en"].get(item_id) or {}
        fallback = localized["ru"].get(item_id) or {}
        name = primary.get("name") or fallback.get("route")
        if not name:
            ci_warning(f"missing English name and route: {kind}/{item_id}")
            continue
        english[item_id] = {**fallback, **primary, "name": name}
    return english, localized


def load_refs() -> Tuple[Dict[str, dict], Dict[str, dict], Dict[str, str]]:
    """Оружие и сеты из игровых данных + алиасы персонажей из gcsim."""
    weapons = {}
    for v in game_catalog("weapon")[0].values():
        # скины оружия (Serpent Devourer - Sublimation и т.п.) — не оружие из
        # инвентаря, в каталоге им делать нечего
        if v.get("isWeaponSkin"):
            continue
        wtype = (v.get("type") or "").replace("WEAPON_", "").replace("_ONE_HAND", "").lower()
        if wtype == "pole":          # в names.json тип копейщиков называется polearm
            wtype = "polearm"
        weapons[slug(v["name"])] = {
            "gameId": v.get("id"),
            "name": v["name"],
            "rarity": v.get("rank"),
            "type": wtype or None,
            "icon": v.get("icon"),
        }
        if slug(v["name"]) in FREE_WEAPONS:
            weapons[slug(v["name"])]["free"] = True
    sets = {}
    for v in game_catalog("reliquary")[0].values():
        sets[slug(v["name"])] = {"name": v["name"], "icon": v.get("icon")}

    cgo = http(GCSIM_CHARS).decode("utf-8")
    alias = {a: g.lower() for a, g in re.findall(r'"([a-z0-9]+)"\s*:\s*keys\.([A-Za-z0-9_]+)', cgo)}
    return weapons, sets, alias


def load_localized() -> Dict[str, Dict[str, Dict[str, str]]]:
    """Локализованные названия: lang -> {'chars'|'weapons'|'sets'} -> ключ -> имя.

    Ключи те же, что в базе (slug английского имени), поэтому подписи можно
    менять на лету, не трогая внутренние идентификаторы.
    """
    out: Dict[str, Dict[str, Dict[str, str]]] = {}
    for lang in LANGS:
        bucket = {"chars": {}, "weapons": {}, "sets": {}}
        en_chars, char_labels = game_catalog("avatar")
        loc_chars = char_labels[lang]
        for cid, v in en_chars.items():
            loc = loc_chars.get(cid)
            bucket["chars"][slug(v["name"])] = (loc or {}).get("name") or v["name"]
        for kind, path in (("weapons", "weapon"), ("sets", "reliquary")):
            en_items, item_labels = game_catalog(path)
            loc_items = item_labels[lang]
            for wid, v in en_items.items():
                key = slug(v["name"])
                label = (loc_items.get(wid) or {}).get("name") or v["name"]
                if lang == "ru" and not re.search("[А-Яа-яЁё]", label):
                    fallback = CATALOG_FALLBACKS.get(path, {}).get(wid, {}).get("ru")
                    label = fallback or (RU_SET_FALLBACKS.get(key, label) if kind == "sets" else label)
                bucket[kind][key] = label
        out[lang] = bucket
        print(f"  {lang}: персонажей {len(bucket['chars'])}, "
              f"оружия {len(bucket['weapons'])}, сетов {len(bucket['sets'])}")
    return out


def single_target(row: dict, *, allow_unknown: bool = False) -> bool:
    counts = (row.get("targets"), row.get("target_count"), row.get("target_details"),
              (row.get("statistics") or {}).get("target_dps"))
    known = [len(v) if isinstance(v, (list, dict)) else v for v in counts if v is not None]
    return all(v in (1, "1") for v in known) if known else allow_unknown


def load_stygian() -> List[dict]:
    """Реальные прохождения Мрачного натиска и прогоны на манекене со stygian.moe
    (разовая выгрузка с разрешения авторов) в том же виде, что и симы. Без
    артефактов, поэтому стандарт KQMS им недоступен. DPS прохождения — HP формы
    босса на этой сложности / время, то есть приблизительный."""
    if not os.path.exists(STYGIAN):
        return []
    with open(STYGIAN, "r", encoding="utf-8") as f:
        snap = json.load(f)
    out = []
    for origin, rows in (("clear", snap.get("clears") or []), ("dummy", snap.get("dummy") or [])):
        for r in rows:
            if not single_target(r, allow_unknown=True):
                continue
            out.append({
                "id": r["u"],
                "origin": origin,
                "dps": r["dps"],
                "chars": list(r["c"]),
                "team": [{"name": c, "cons": k, "weapon": w, "refine": rf, "sets": {}}
                         for c, k, w, rf in zip(r["c"], r["k"], r["w"], r["r"])],
            })
    return out


def short_link(url: str) -> str:
    """Ссылка на видео покороче: yt:<id> и bb:<BV...>, сайт разворачивает их обратно."""
    m = re.search(r"(?:youtube\.com/(?:watch\?v=|shorts/|live/)|youtu\.be/)([\w-]{6,})", url or "")
    if m:
        return "yt:" + m.group(1)
    m = re.search(r"bilibili\.com/video/(BV\w+)", url or "")
    if m:
        return "bb:" + m.group(1)
    return url


def load_mhydps(existing: List[dict]) -> List[dict]:
    if not os.path.exists(MHYDPS):
        return []
    with open(MHYDPS, encoding="utf-8") as f:
        snapshot = json.load(f)
    if snapshot.get("version") != 1:
        raise ValueError("Unsupported mhydps snapshot version")
    seen = {(run["origin"], short_link(run["id"])) for run in existing}
    out = []
    for row in snapshot["runs"]:
        if not single_target(row, allow_unknown=True):
            continue
        origin = row["origin"]
        members = row["team"]
        chars = [m["name"] for m in members]
        if origin not in ("clear", "dummy") or len(chars) != 4 or len(set(chars)) != 4:
            raise ValueError(f"Invalid mhydps run: {row['video']}")
        key = (origin, short_link(row["video"]))
        if key in seen:
            continue
        seen.add(key)
        dps = row["bossHp"] / row["seconds"] if origin == "clear" else row["dps"]
        out.append({"id": row["video"], "source": "mhydps", "origin": origin, "dps": dps,
                    "chars": chars, "team": members})
    return out


def expand_variants(sims, variants):
    if variants.get("version") != 1:
        raise ValueError("Unsupported build variants version")
    by_key = {s["key"]: s for s in sims}
    seen = set()

    def variant(group, change, dps, estimated):
        base = by_key[group["base"]]
        char = group["char"]
        if len(set(base["chars"])) != 4 or char not in base["chars"] or not single_target(base, allow_unknown=True):
            raise ValueError(f"Invalid source build for {char}")
        if not 0 < dps < float("inf"):
            raise ValueError("Invalid variant DPS")
        key = f"{base['key']}-{char}-{change}"
        if key in seen:
            raise ValueError(f"Duplicate variant {key}")
        seen.add(key)
        team = [dict(m) for m in base["team"]]
        member = next(m for m in team if m["name"] == char)
        sim = {"id": None, "key": key, "chars": base["chars"], "team": team, "dps": dps,
               "engine": base.get("engine"), "simVersion": base.get("simVersion", ""),
               "reconstructed": True, "estimated": estimated}
        return sim, member

    for item in variants["constellations"]:
        level = item["cons"]
        sim, member = variant(item, f"c{level}", item["dps"], True)
        if level == member["cons"] or level not in range(7):
            raise ValueError(f"Invalid constellation for {item['char']}")
        member["cons"] = level
        yield sim

    for group in variants["weapons"]:
        base = by_key[group["base"]]
        char = group["char"]
        source = next(m for m in base["team"] if m["name"] == char)
        reference = [source["weapon"], source["refine"]]
        relative = group["relative"]
        if relative:
            anchors = [r[2] for r in group["rows"] if r[:2] == reference]
            if len(anchors) != 1 or anchors[0] <= 0:
                raise ValueError(f"Missing or ambiguous reference weapon for {char}")
        for row in group["rows"]:
            weapon, refine, value, main, *extra = row
            if relative and [weapon, refine] == reference:
                continue
            if not weapon or refine not in range(1, 6) or len(main) not in (0, 3):
                raise ValueError(f"Invalid equipment for {char}")
            dps = base["dps"] * value / anchors[0] if relative else value
            budget = "standard" if group["kqmArt"] else "extra"
            sim, member = variant(group, f"{weapon}-r{refine}-{budget}", dps, relative)
            sim["weaponVariant"] = char
            sim["simVersion"] = f"roster-{base['key']}-{char}-{budget}"
            if group.get("talents"):
                for slot in sim["team"]:
                    slot["talents"] = [group["talents"]] * 3
            for field in ("weaponProxy", "mods", "modifierSources", "unverifiedModifiers",
                          "total", "rollCounts", "subValues", "kqmArtOverride"):
                member.pop(field, None)
            member.update(weapon=weapon, refine=refine, main=main, subs={}, kqmArt=group["kqmArt"])
            if extra:
                rolls, = extra
                if not rolls.keys() <= SUB_KEYS or any(n < 0 for n in rolls.values()):
                    raise ValueError(f"Invalid artifact rolls for {char}")
                member["subs"] = {k: 2 + rolls.get(k, 0) for k in KQM_ROLL}
                if sum(member["subs"].values()) != 40 or not kqm_artifacts(member["subs"], member["sets"]):
                    raise ValueError(f"Invalid KQMS budget for {char}")
            yield sim


def load_community() -> List[dict]:
    if not os.path.exists(COMMUNITY):
        return []
    with open(COMMUNITY, "r", encoding="utf-8") as f:
        snapshot = json.load(f)
    if snapshot.get("version") != 1:
        raise ValueError("Unsupported community simulation snapshot version")
    sims = [audit_community_sim(normalize_sim(s)) for s in snapshot["simulations"]]
    with open(VARIANTS, encoding="utf-8") as f:
        return sims + list(expand_variants(sims, json.load(f)))


def load_names() -> Dict[str, dict]:
    with open(os.path.join(SITE, "names.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def build_char_index(names: Dict[str, dict], alias: Dict[str, str]) -> Dict[str, str]:
    """canonical ключ из API -> ключ в names.json (он же имя файла картинки)."""
    idx: Dict[str, str] = {}
    for short, v in names.items():
        idx[short] = short
        idx.setdefault(slug(v.get("name") or short), short)
        canon = alias.get(short)
        if canon:
            idx.setdefault(canon, short)
    # Итто: в names.json имя сокращено ("Itto"), канон — aratakiitto
    idx.setdefault("aratakiitto", "itto")
    if "anastasya" in names:
        idx.setdefault("tsaritsa", "anastasya")
    # Путешественник: API отдаёт оба пола, в names.json обычно только lumine*.
    # GOOD-экспорты пишут его как TravelerAnemo и т.п.
    for k in list(idx):
        for prefix in ("lumine", "aether"):
            if k.startswith(prefix):
                rest = k[len(prefix):]
                idx.setdefault("lumine" + rest, idx[k])
                idx.setdefault("aether" + rest, idx[k])
                idx.setdefault("traveler" + rest, idx[k])
    return idx


def localized_char_names(names: dict, char_idx: dict, source: dict, lang: str) -> dict:
    chars = {char_idx[key]: label for key, label in source.items() if key in char_idx}
    elements_ru = {"anemo": "Анемо", "cryo": "Крио", "geo": "Гео", "electro": "Электро",
                   "dendro": "Дендро", "hydro": "Гидро", "pyro": "Пиро"}
    for key, entry in names.items():
        if lang == "ru" and entry.get("nameRu"):
            chars[key] = entry["nameRu"]
        elif not chars.get(key):
            traveler = re.match(r"^(?:lumine|aether)(\w+)$", key)
            if traveler and lang == "ru":
                elem = traveler.group(1)
                chars[key] = f"ГГ ({elements_ru.get(elem, elem.title())})"
            else:
                chars[key] = entry.get("name") or key
    return chars


# ----------------------------------------------------------------- сборка

def cons_cap(names: Dict[str, dict]) -> Dict[str, int]:
    """Базовый потолок созвездий: 5* — C0, 4* не ограничены (в симах они обычно C6)."""
    cap = {}
    for short, v in names.items():
        cap[short] = 0 if (v.get("stars") or 0) >= 3 else 6
    return cap


class Interner:
    def __init__(self):
        self.items: List[str] = []
        self._idx: Dict[str, int] = {}

    def __call__(self, key: str) -> int:
        if key not in self._idx:
            self._idx[key] = len(self.items)
            self.items.append(key)
        return self._idx[key]


def _compact(x: float):
    """1.0 -> 1, 10.8 -> 10.8: целые роллы пишем без дробной части."""
    x = round(float(x or 0), 1)
    return int(x) if x == int(x) else x


def build_completeness(members: list, details: dict) -> dict:
    flags = {}
    if len(members) != 4 or any(m.get("weapon") in (None, "") or not m.get("sets") for m in members):
        flags["incomplete"] = True
    stats = details.get("members") or []
    if len(stats) == 4 and all(
        len(m.get("main") or []) == 3 and all(k is not None for k in m["main"])
        and any(roll > 0 for roll in m.get("subs") or [])
        for m in stats
    ):
        flags["hasArtifactStats"] = True
    return flags


def build(sims: List[dict], char_idx: Dict[str, str], weapons: Dict[str, dict],
          names: Optional[Dict[str, dict]] = None):
    """Группируем по составу -> по уникальной сборке; DPS усредняем внутри сборки."""
    unknown_chars, unknown_weapons = set(), set()

    def ckey(api_name: str) -> str:
        k = char_idx.get(api_name)
        if k is None:
            unknown_chars.add(api_name)
            return api_name
        return k

    def is_five(weapon_key: str) -> bool:
        return (weapons.get(weapon_key) or {}).get("rarity") == 5

    def is_free(weapon_key: str) -> bool:
        return weapon_key in FREE_WEAPONS or bool((weapons.get(weapon_key) or {}).get("free"))

    full = [s for s in sims if len(s["chars"]) == 4 and len(s["team"]) == 4
            and single_target(s, allow_unknown=True)]

    # состав -> подпись сборки -> агрегат
    comps: Dict[Tuple[str, ...], dict] = {}
    for s in full:
        members = []
        for m in s["team"]:
            w = m["weapon"] or ""
            if w and w not in weapons:
                unknown_weapons.add(w)
            members.append({
                "char": ckey(m["name"]),
                "cons": m["cons"],
                "weapon": w,
                "refine": m["refine"],
                "sets": sorted((SET_ALIASES.get(k, k), n) for k, n in m["sets"].items()),
                "main": list(m.get("main") or []),
                "subs": dict(m.get("subs") or {}),
                "total": dict(m.get("total") or {}),
                "mods": dict(m.get("mods") or {}),
                "subValues": dict(m.get("subValues") or {}),
                "rollCounts": dict(m.get("rollCounts") or {}),
                "weaponProxy": dict(m.get("weaponProxy") or {}),
                "modifierSources": list(m.get("modifierSources") or []),
                "unverifiedModifiers": dict(m.get("unverifiedModifiers") or {}),
                "kqmArt": bool(m.get("kqmArt")),
            })
        order = [ckey(n) for n in s["chars"]]
        comp = tuple(sorted(order))
        slot = comps.setdefault(comp, {"order": order, "builds": {}})
        # Порядок персонажей внутри сборки выравниваем по порядку состава, а не по
        # порядку в этом симе: иначе members разъедутся с chars у тех сборок, чьи
        # симы перечисляли персонажей иначе, и сборка склеится не с тем персонажем.
        ref_order = slot["order"]
        members.sort(key=lambda m: ref_order.index(m["char"]) if m["char"] in ref_order else 99)

        # реальные прохождения не склеиваются с симами: у них другой смысл DPS.
        # Внутри них сборку определяют только созвездия и 5* оружие — то, на что
        # смотрят фильтры; разное 4* оружие склеивается в одну сборку.
        origin = s.get("origin")
        if s.get("source") == "mhydps":
            sig = (origin, s["id"])
        elif origin:
            sig = (origin,) + tuple(
                (m["char"], m["cons"]) + ((m["weapon"], m["refine"]) if is_five(m["weapon"]) else ("", 0))
                for m in members)
        else:
            sig = ("sim", s.get("engine"), s.get("simVersion", ""), bool(s.get("reconstructed")), bool(s.get("assumed"))) + tuple((m["char"], m["cons"], m["weapon"], m["refine"], tuple(m["sets"]),
                                   tuple(m["main"]), tuple(sorted(m["subs"].items())),
                                   tuple(sorted(m["total"].items())), tuple(sorted(m["mods"].items())),
                                   tuple(sorted(m["subValues"].items())),
                                   tuple(sorted(m["weaponProxy"].items()))) for m in members)
        warning = bool(s.get("dpsWarning")) or (not origin and s.get("engine") == "wfpsim" and "zibai" in comp)
        agg = slot["builds"].setdefault((sig, warning), {"members": members, "dps": [], "ids": [], "keys": [], "origin": origin, "runs": []})
        if s.get("source"):
            agg["source"] = s["source"]
        if s.get("reconstructed"):
            agg["reconstructed"] = True
        if s.get("estimated"):
            agg["estimated"] = True
        if s.get("weaponVariant"):
            agg["weaponVariant"] = s["weaponVariant"]
        if warning:
            agg["dpsWarning"] = True
        agg["dps"].append(s["dps"])
        agg["ids"].append(s["id"])
        if s.get("key"):
            agg["keys"].append(s["key"])
        if origin:
            agg["runs"].append((s["dps"], s["id"], members))

    ch_i, w_i, s_i, st_i = Interner(), Interner(), Interner(), Interner()

    def kqm_cons_ok(char_key: str, cons: int) -> bool:
        """Созвездия по KQMS: Путешественник C0–C6, остальные 5* C0 и 4* C6."""
        if char_key.startswith(("lumine", "aether", "traveler")):
            return 0 <= cons <= 6
        entry = (names or {}).get(char_key) or {}
        if (entry.get("stars") or 0) >= 3:
            return cons == 0
        return cons == 6

    def kqm_weapon_ok(weapon_key: str) -> bool:
        """Оружие до 4* и бесплатный Клинок озарения."""
        rarity = (weapons.get(weapon_key) or {}).get("rarity")
        return not rarity or rarity <= 4 or is_free(weapon_key)

    def pack_members(members: List[dict]) -> List[dict]:
        return [{"cons": m["cons"], "weapon": w_i(m["weapon"]) if m["weapon"] else None,
                 "refine": m["refine"], "sets": [[s_i(k), n] for k, n in m["sets"]]} for m in members]

    def pack_stats(members: List[dict]) -> dict:
        packed = []
        for m in members:
            if m["total"]:
                stats = {"main": [], "subs": [],
                         "tot": [[st_i(k), v] for k, v in sorted(m["total"].items())]}
            else:
                stats = {"main": [st_i(x) for x in m["main"]],
                         "subs": [_compact(m["subs"].get(k, 0)) for k in SUB_ORDER]}
            for key, field in (("mods", "mods"), ("values", "subValues"), ("counts", "rollCounts")):
                if m[field]:
                    stats[key] = [[st_i(k), v] for k, v in sorted(m[field].items())]
            if m["modifierSources"]:
                stats["modSources"] = [
                    {"weapon": source["weapon"], "approximate": source["approximate"],
                     "stats": [[st_i(k), v] for k, v in sorted(source["stats"].items())]}
                    for source in m["modifierSources"]]
            if m["unverifiedModifiers"]:
                stats["unverified"] = [[st_i(k), v] for k, v in sorted(m["unverifiedModifiers"].items())]
            packed.append(stats)
        return {"members": packed}

    teams = []
    stats_by_team = []
    n_builds = 0
    for comp, slot in comps.items():
        order = slot["order"]
        out_builds = []
        out_stats = []
        real = []
        for agg in slot["builds"].values():
            vals = agg["dps"]
            origin = agg["origin"]
            if origin:
                # реальные прохождения: DPS — медиана (устойчивее к выбросам),
                # оружие и видео — лучшего из них
                ordered = sorted(vals)
                best = max(agg["runs"], key=lambda r: r[0])
                record = {"dps": int(round(ordered[len(ordered) // 2])), "sims": len(vals),
                          "src": short_link(best[1]), "origin": origin, "members": best[2]}
                if agg.get("source"):
                    record["source"] = agg["source"]
                if agg.get("dpsWarning"):
                    record["dpsWarning"] = True
                real.append(record)
                continue
            out_builds.append({
                "dps": int(round(sum(vals) / len(vals))),
                "sims": len(vals),
                "src": agg["ids"][0],
                # стандарт KQMS: kqmCons — созвездия и оружие (5* на C0, 4* на C6,
                # оружие до 4* или бесплатное), kqmArt — артефакты; проверяются независимо
                "kqmCons": all(kqm_cons_ok(m["char"], m["cons"]) and kqm_weapon_ok(m["weapon"])
                               for m in agg["members"]),
                "kqmArt": all(m["kqmArt"] for m in agg["members"]),
                "members": pack_members(agg["members"]),
            })
            if agg["keys"]:
                out_builds[-1]["key"] = agg["keys"][0]
            if agg.get("reconstructed"):
                out_builds[-1]["reconstructed"] = True
            for field in ("estimated", "weaponVariant"):
                if field in agg:
                    out_builds[-1][field] = agg[field]
            if agg.get("dpsWarning"):
                out_builds[-1]["dpsWarning"] = True
            out_stats.append(pack_stats(agg["members"]))
            n_builds += 1
        # Сборку, у которой в том же источнике есть не менее сильная с не большими
        # требованиями (созвездия, 5* оружие и его пробуждение), не выберет ни один
        # фильтр — её не храним.
        def covers(a: dict, b: dict) -> bool:
            for ma, mb in zip(a["members"], b["members"]):
                if ma["cons"] > mb["cons"]:
                    return False
                if is_five(ma["weapon"]) and (ma["weapon"] != mb["weapon"] or ma["refine"] > mb["refine"]):
                    return False
            return True
        kept = []
        for b in sorted(real, key=lambda x: (-x["dps"], -x["sims"])):
            if b.get("source") == "mhydps" or not any(
                k["origin"] == b["origin"] and k.get("source") != "mhydps" and covers(k, b) for k in kept
            ):
                kept.append(b)
        for b in kept:
            members = b["members"]
            if b.get("source") == "mhydps":
                b["members"] = pack_members(members)
                out_stats.append(pack_stats(members))
            else:
                b["members"] = [{"cons": m["cons"], "weapon": w_i(m["weapon"]) if m["weapon"] else None,
                                 "refine": m["refine"]} for m in members]
                out_stats.append({"members": []})
            out_builds.append(b)
            n_builds += 1
        for record, details in zip(out_builds, out_stats, strict=True):
            record.update(build_completeness(record["members"], details))
        order_idx = sorted(range(len(out_builds)), key=lambda i: -out_builds[i]["dps"])
        out_builds = [out_builds[i] for i in order_idx]
        out_stats = [out_stats[i] for i in order_idx]
        teams.append({"chars": [ch_i(c) for c in order], "builds": out_builds})
        stats_by_team.append(out_stats)

    # отряды сортируем по лучшей сборке; статы переставляем тем же порядком
    team_order = sorted(range(len(teams)), key=lambda i: -teams[i]["builds"][0]["dps"])
    teams = [teams[i] for i in team_order]
    stats_by_team = [stats_by_team[i] for i in team_order]

    wmeta = []
    for wkey in w_i.items:
        info = weapons.get(wkey) or {}
        wmeta.append({"rarity": info.get("rarity"), "type": info.get("type"),
                      **({"free": True} if is_free(wkey) else {})})

    db = {
        "version": 2,
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {"api": API_URL, "sim": SIM_URL},
        "stats": {"sims": sum(1 for s in full if not s.get("origin")),
                  "real": sum(1 for s in full if s.get("origin")),
                  "teams": len(teams), "builds": n_builds},
        "dict": {"chars": ch_i.items, "weapons": w_i.items, "sets": s_i.items,
                 "stats": st_i.items, "subOrder": SUB_ORDER},
        "weaponMeta": wmeta,
        "teams": teams,
    }
    return db, stats_by_team, full, unknown_chars, unknown_weapons


def merge_yshelper(db, stats_by_team):
    with open(YSHELPER, encoding="utf-8") as f:
        extra = json.load(f)
    if "yshelper" in db or db["dict"]["subOrder"] != extra["dict"]["subOrder"]:
        raise ValueError("Unexpected database state for YSHelper import")
    db["yshelper"] = {"generated": extra["generated"], "shardSize": extra["shardSize"],
                      "stats": extra["dict"]["stats"]}
    db["source"]["yshelper"] = extra["source"]
    maps = {}
    for field in ("chars", "weapons", "sets"):
        dest = db["dict"][field]
        ids = {key: i for i, key in enumerate(dest)}
        maps[field] = []
        for i, key in enumerate(extra["dict"][field]):
            if key not in ids:
                ids[key] = len(dest)
                dest.append(key)
                if field == "weapons":
                    db["weaponMeta"].append(extra["weaponMeta"][i])
            maps[field].append(ids[key])

    teams = db["teams"]
    by_comp = {tuple(sorted(t["chars"])): i for i, t in enumerate(teams)}
    count = 0
    for src in extra["teams"]:
        eligible = [(i, build) for i, build in enumerate(src["builds"])
                    if single_target(build, allow_unknown=True)]
        if not eligible:
            continue
        chars = [maps["chars"][i] for i in src["chars"]]
        comp = tuple(sorted(chars))
        if len(set(chars)) != 4:
            raise ValueError("Invalid YSHelper composition")
        if comp not in by_comp:
            by_comp[comp] = len(teams)
            teams.append({"chars": chars, "builds": []})
            stats_by_team.append([])
        ti = by_comp[comp]
        team, details = teams[ti], stats_by_team[ti]
        order = [chars.index(i) for i in team["chars"]]
        if order != [0, 1, 2, 3]:
            team["ysOrder"] = order
        for bi, build in eligible:
            members = []
            for i in order:
                m = build["members"][i]
                members.append({**m, "weapon": maps["weapons"][m["weapon"]],
                                "sets": [[maps["sets"][s], n] for s, n in m["sets"]]})
            team["builds"].append({**build, "members": members, "ys": src["offset"] + bi})
            details.append(None)
            count += 1
        pairs = sorted(zip(team["builds"], details, strict=True), key=lambda x: -x[0]["dps"])
        team["builds"], stats_by_team[ti] = map(list, zip(*pairs))
    db["stats"]["sims"] += count
    db["stats"]["teams"] = len(teams)
    db["stats"]["builds"] += count
    return count


def legacy_teams(db: dict, cap: Dict[str, int]) -> List[dict]:
    """teams.json в старом формате: базовый вид (потолок созвездий + без 5* оружия),
    один отряд = одна запись, DPS — лучшая подходящая сборка."""
    chars = db["dict"]["chars"]
    wmeta = db["weaponMeta"]
    names = load_names()
    disp = {k: (v.get("name") or k) for k, v in names.items()}

    out = []
    for t in db["teams"]:
        keys = [chars[i] for i in t["chars"]]
        best = None
        for b in t["builds"]:
            ok = True
            for ckey, m in zip(keys, b["members"]):
                if m["cons"] > cap.get(ckey, 6):
                    ok = False
                    break
                w = m["weapon"]
                if w is not None and wmeta[w]["rarity"] == 5 and not wmeta[w].get("free"):
                    ok = False
                    break
            if ok:
                best = b if best is None or b["dps"] > best["dps"] else best
        if best is None:
            continue
        card = {f"character_{i+1}": disp.get(k, k) for i, k in enumerate(keys)}
        card["DPS"] = best["dps"]
        out.append(card)
    out.sort(key=lambda c: c["DPS"], reverse=True)
    return out


# ------------------------------------------------------------------ иконки

def download_icons(refs: dict, weapons: Dict[str, dict], sets: Dict[str, dict], size: int = 64):
    from PIL import Image
    import io

    # оружие: то, что встретилось в симах, плюс весь каталог 5* для раздела "Аккаунт"
    want_weapons = sorted(set(refs["weapons"]) | set(refs["fiveStars"]))
    # у оружия ассеты лежат в /assets/UI/, у артефактов — в /assets/UI/reliquary/
    jobs = [
        ("weapons", want_weapons, weapons, ""),
        ("sets", list(refs["sets"]), sets, "reliquary/"),
    ]
    for folder, used, ref, prefix in jobs:
        dest = os.path.join(SITE, folder)
        os.makedirs(dest, exist_ok=True)
        done = skipped = failed = 0
        for key in used:
            if not key:
                continue
            path = os.path.join(dest, f"{key}.png")
            if os.path.exists(path):
                skipped += 1
                continue
            icon = (ref.get(key) or {}).get("icon")
            if not icon:
                failed += 1
                continue
            try:
                raw = http(f"https://gi.yatta.moe/assets/UI/{prefix}{icon}.png", tries=3, timeout=40)
                img = Image.open(io.BytesIO(raw)).convert("RGBA")
                img.thumbnail((size, size), Image.LANCZOS)
                img.save(path, "PNG", optimize=True)
                done += 1
            except Exception as e:  # noqa: BLE001
                print(f"    ! {key}: {str(e)[:70]}")
                failed += 1
            time.sleep(0.05)
        print(f"  {folder}: скачано {done}, уже было {skipped}, ошибок {failed}")


# -------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Сборка базы отрядов gi-rec из db.kqm.gg")
    ap.add_argument("--cache", help="читать симы из локального .jsonl вместо API")
    ap.add_argument("--save-cache", help="сохранить скачанные симы в .jsonl")
    ap.add_argument("--include-yshelper", action="store_true", help="добавить архив расчётов YSHelper для локальной проверки")
    ap.add_argument("--icons", action="store_true", help="скачать иконки оружия и сетов")
    # С 2.0 сайт читает только data/db.json. teams.json остался как совместимость
    # для внешних потребителей и по умолчанию больше не пишется: он на 600 КБ и
    # давал дифф на 30 тысяч строк при каждом обновлении данных.
    ap.add_argument("--legacy", action="store_true", help="дополнительно записать старый teams.json")
    args = ap.parse_args()

    print("Справочники (оружие, сеты, алиасы gcsim)...")
    weapons, sets, alias = load_refs()
    names = load_names()
    char_idx = build_char_index(names, alias)
    cap = cons_cap(names)

    if args.cache:
        print(f"Симы из кэша {args.cache}")
        with open(args.cache, "r", encoding="utf-8") as f:
            sims = [normalize_sim(json.loads(l)) for l in f if l.strip()]
    else:
        print("Загрузка симов с", API_URL)
        sims = fetch_all_sims(alias)
    print(f"Симов получено: {len(sims)}")
    real = load_stygian()
    print(f"Реальных прохождений (stygian.moe): {len(real)}")
    mhydps = load_mhydps(real)
    print(f"Замеров mhydps: {len(mhydps)}")
    community = load_community()
    print(f"Симуляций сообщества: {len(community)}")

    if args.save_cache:
        with open(args.save_cache, "w", encoding="utf-8") as f:
            for s in sims:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        print("Кэш сохранён в", args.save_cache)

    db, stats_by_team, full, unknown_chars, unknown_weapons = build(sims + community + real + mhydps, char_idx, weapons, names)
    if args.include_yshelper:
        print("YSHelper:", merge_yshelper(db, stats_by_team))
    print(f"Отрядов: {db['stats']['teams']}, сборок: {db['stats']['builds']} (из {len(full)} полных симов)")

    os.makedirs(DATA, exist_ok=True)
    db["shardSize"] = SHARD_SIZE
    # Метка generated — версия базы (по ней фронт версионирует шарды статов).
    # Если отряды не изменились, оставляем старую: файлы остаются байт-в-байт.
    kept = same_except_generated(os.path.join(DATA, "db.json"), db)
    if kept:
        db["generated"] = kept
    changed = write_json(os.path.join(DATA, "db.json"), db, separators=(",", ":"))
    print("db.json: " + ("обновлён" if changed else "без изменений"))

    # Статы артефактов — отдельными файлами по SHARD_SIZE отрядов. Карточку
    # отряда открывают редко, и тащить их в основной загрузке незачем.
    details = os.path.join(DATA, "details")
    os.makedirs(details, exist_ok=True)
    shards = 0
    written = set()
    for start in range(0, len(stats_by_team), SHARD_SIZE):
        chunk = {str(start + i): v for i, v in enumerate(stats_by_team[start:start + SHARD_SIZE])}
        path = os.path.join(details, f"{start // SHARD_SIZE}.json")
        write_json(path, chunk, separators=(",", ":"))
        written.add(os.path.abspath(path))
        shards += 1
    # шардов могло стать меньше — лишние убираем
    for old in glob.glob(os.path.join(details, "*.json")):
        if os.path.abspath(old) not in written:
            os.remove(old)
    total = sum(os.path.getsize(os.path.join(details, f"{i}.json")) for i in range(shards))
    print(f"Статы артефактов: {shards} файлов, всего {total/1024:.0f} KB")

    # В разделе "Аккаунт" игрок отмечает свои легендарки, поэтому каталог 5*
    # берём целиком из игровых данных, а не только то, что встретилось в симах.
    used = {k for k in db["dict"]["weapons"] if k}
    five_stars = {
        k: {**v, "inDb": k in used}
        for k, v in sorted(weapons.items(), key=lambda kv: kv[1]["name"])
        if v.get("rarity") == 5
    }
    refs = {
        "generated": db["generated"],
        # used — множество: без сортировки порядок ключей менялся бы от запуска к запуску
        "weapons": {k: weapons[k] for k in sorted(used) if k in weapons},
        "fiveStars": five_stars,
        "sets": {k: sets[k] for k in db["dict"]["sets"] if k in sets},
        # алиас -> ключ names.json; фронту нужен для импорта GOOD, где персонажи
        # записаны как HuTao / KamisatoAyaka / TravelerAnemo
        "charAliases": {a: k for a, k in sorted(char_idx.items()) if a != k},
    }
    write_json(os.path.join(DATA, "refs.json"), refs, indent=1)

    print("Локализованные названия...")
    localized = load_localized()
    for lang, bucket in localized.items():
        bucket["chars"] = localized_char_names(names, char_idx, bucket["chars"], lang)
        # на сайте только прямые кавычки, а в игровых названиях бывают ёлочки
        plain = lambda s: s.replace(chr(0xAB), '"').replace(chr(0xBB), '"')
        # оставляем только то, что реально встречается на сайте
        trimmed = {
            "chars": {k: plain(v) for k, v in sorted(bucket["chars"].items()) if k in names},
            "weapons": {k: plain(v) for k, v in sorted(bucket["weapons"].items())
                        if k in refs["weapons"] or k in refs["fiveStars"]},
            "sets": {k: plain(v) for k, v in sorted(bucket["sets"].items()) if k in refs["sets"]},
        }
        if lang == "ru":
            missing = [k for k in db["dict"]["sets"] if not re.search("[А-Яа-яЁё]", trimmed["sets"].get(k, ""))]
            if missing:
                ci_warning(f"Нет русского названия набора артефактов: {', '.join(missing)}")
        path = os.path.join(DATA, f"names.{lang}.json")
        write_json(path, trimmed, indent=1)
        print(f"  names.{lang}.json: персонажей {len(trimmed['chars'])}, "
              f"оружия {len(trimmed['weapons'])}, сетов {len(trimmed['sets'])}")

    if args.legacy:
        legacy = legacy_teams(db, cap)
        with open(os.path.join(SITE, "teams.json"), "w", encoding="utf-8") as f:
            json.dump(legacy, f, ensure_ascii=False, indent=2)
        print(f"teams.json (legacy): {len(legacy)} отрядов")

    if args.icons:
        print("Иконки...")
        download_icons(refs, weapons, sets)

    # Новых персонажей сайт не покажет, пока их нет в names.json и characters/ —
    # это правится руками, поэтому в CI выводим заметное предупреждение.
    for label, items in (("персонажей", unknown_chars), ("оружия", unknown_weapons)):
        if items:
            ci_warning(f"неизвестные ключи {label}: {', '.join(sorted(items))}")

    for name in ("data/db.json", "data/refs.json", "teams.json"):
        p = os.path.join(SITE, name)
        if os.path.exists(p):
            print(f"  {name}: {os.path.getsize(p)/1024:.0f} KB")


if __name__ == "__main__":
    main()
