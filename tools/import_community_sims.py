import argparse
import copy
import json
import math
import posixpath
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_db import (MAIN_VALUE, STAT_RE, SUB_KEYS, _rolls, _stat_values, audit_community_sim,
                      build_char_index, kqm_artifacts, load_names, single_target)

NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
STAT_ORDER = ["", "def%", "def", "hp", "hp%", "atk", "atk%", "er", "em", "cr", "cd",
              "heal", "pyro%", "hydro%", "cryo%", "electro%", "anemo%", "geo%",
              "dendro%", "phys%", "atkspd%", "dmg%", "", "base_hp", "base_atk", "base_def"]
SHARE_HOSTS = {"wfpsim.com", "www.wfpsim.com", "sim.kqm.gg", "gcsim.app", "soldanto.com"}
FOUR_STAR_MAIN = {"hp%": 0.348, "atk%": 0.348, "def%": 0.435, "em": 139.3,
                  "er": 0.387, "cr": 0.232, "cd": 0.464, "heal": 0.268,
                  **{s: 0.348 for s in ("pyro%", "hydro%", "cryo%", "electro%", "anemo%", "geo%", "dendro%")},
                  "phys%": 0.435}
FIXED_MAIN = {"hp": (4780, 3571, 3824), "atk": (311, 232, 248.8)}


def workbook_cells(path, sheet_names=None, first_only=False):
    with zipfile.ZipFile(path) as book:
        wb = ET.fromstring(book.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))}
        strings = (["".join(si.itertext()) for si in ET.fromstring(book.read("xl/sharedStrings.xml"))]
                   if "xl/sharedStrings.xml" in book.namelist() else [])
        sheets = wb.findall("s:sheets/s:sheet", NS)
        if first_only:
            sheets = sheets[:1]
        if sheet_names:
            missing = set(sheet_names) - {s.get("name") for s in sheets}
            if missing:
                raise ValueError(f"Worksheet not found: {', '.join(sorted(missing))}")
            sheets = [s for s in sheets if s.get("name") in sheet_names]
        for selected in sheets:
            target = rels[selected.get(RID)]
            sheet_path = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            sheet = ET.fromstring(book.read(sheet_path))
            rel_path = posixpath.dirname(sheet_path) + "/_rels/" + posixpath.basename(sheet_path) + ".rels"
            sheet_rels = ({r.get("Id"): r.get("Target") for r in ET.fromstring(book.read(rel_path))}
                          if rel_path in book.namelist() else {})
            cells = {h.get("ref"): {"url": sheet_rels.get(h.get(RID), "")}
                     for h in sheet.findall("s:hyperlinks/s:hyperlink", NS)}
            for c in sheet.findall("s:sheetData/s:row/s:c", NS):
                value = c.findtext("s:v", "", NS)
                if c.get("t") == "s":
                    value = strings[int(value)] if value else ""
                elif c.get("t") == "inlineStr":
                    value = "".join(c.find("s:is", NS).itertext())
                cells.setdefault(c.get("r"), {}).update(value=value, formula=c.findtext("s:f", "", NS))
            yield selected.get("name"), cells


def share_url(candidate):
    url = urllib.parse.urlsplit(candidate)
    if url.scheme == "https" and url.netloc in SHARE_HOSTS:
        clean_path = url.path.rstrip("/").rstrip(").,;]")
        if not re.fullmatch(r"/sh/[\w-]+", clean_path, re.ASCII) and not (
                url.hostname == "soldanto.com" and re.fullmatch(r"/db/[\w-]+", clean_path, re.ASCII)):
            return None
        return urllib.parse.urlunsplit((url.scheme, url.netloc, clean_path, "", ""))
    return None


def cell_links(cell):
    return [cell.get("url", ""), *re.findall(r'https://[^\s"<>]+', cell.get("value", "") + " " + cell.get("formula", ""))]


def workbook_links(path, sheet_names=None, first_only=False):
    out = []
    for _, cells in workbook_cells(path, sheet_names, first_only):
        for cell in cells.values():
            for candidate in cell_links(cell):
                clean = share_url(candidate)
                if clean and clean not in out:
                    out.append(clean)
    return out


def first_sheet_links(path):
    return workbook_links(path, first_only=True)


def workbook_variants(path, simulations, names, sheet_names=None, excluded=()):
    def label_key(value):
        return re.sub(r"[^\w]", "", value.casefold().replace("ё", "е"))

    localized_path = Path(__file__).resolve().parents[1] / "data" / "names.ru.json"
    localized = json.loads(localized_path.read_text(encoding="utf-8"))["chars"] if localized_path.exists() else {}
    aliases = {}
    for key, entry in names.items():
        for label in (key, entry.get("name"), entry.get("nameRu"), localized.get(key)):
            if label:
                aliases[label_key(label)] = key
    aliases.update({"алеша": "alyosha", "криогг": "luminecryo", "чичи": "qiqi"})
    pattern = re.compile(r"(.+?)\s+[cс]\s*([0-6])\s+(\d+(?:[.,]\d+)?)\s*([кk]?)", re.I)
    variants = []
    for sheet, cells in workbook_cells(path, sheet_names):
        rows = defaultdict(list)
        for ref, cell in cells.items():
            match = re.fullmatch(r"[A-Z]+(\d+)", ref)
            if match:
                rows[int(match[1])].append((ref, cell))
        for row_index in sorted(rows):
            row = rows[row_index]
            urls = {url for _, cell in row for candidate in cell_links(cell)
                    if (url := share_url(candidate))}
            if urls and urls.issubset(excluded):
                continue
            parents = urls.intersection(simulations)
            for ref, cell in row:
                for note in re.split(r"[;\n]", cell.get("value", "")):
                    match = pattern.fullmatch(note.strip())
                    if not match:
                        continue
                    if len(parents) != 1:
                        raise ValueError(f"{sheet}!{ref}: variant needs one available base simulation")
                    parent = simulations[next(iter(parents))]
                    char = aliases.get(label_key(match[1]))
                    if char not in parent["chars"]:
                        raise ValueError(f"{sheet}!{ref}: variant character is not in the base team: {match[1]}")
                    cons = int(match[2])
                    dps = float(match[3].replace(",", ".")) * (1000 if match[4] else 1)
                    if not math.isfinite(dps) or dps <= 0:
                        raise ValueError(f"{sheet}!{ref}: variant needs positive DPS")
                    variant = copy.deepcopy(parent)
                    member = next(m for m in variant["team"] if m["name"] == char)
                    if member["cons"] == cons:
                        raise ValueError(f"{sheet}!{ref}: variant does not change the constellation")
                    before = member["cons"]
                    member["cons"] = cons
                    variant["dps"] = dps
                    variant.pop("iterations", None)
                    variant["reportedVariant"] = {"base": parent["key"], "char": char, "from": before, "to": cons}
                    config = variant.get("config") or ""
                    declaration = re.compile(rf"(?m)^(\s*{re.escape(char)}\s+char\b[^;\n]*?\bcons\s*=\s*)\d+")
                    config, changed = declaration.subn(lambda m: m[1] + str(cons), config)
                    if config and changed != 1:
                        raise ValueError(f"{sheet}!{ref}: cannot update the constellation in the base config")
                    variant["config"] = config
                    fingerprint = sha256(json.dumps([parent["key"], char, cons, dps]).encode()).hexdigest()[:20]
                    variant["key"] = "community-" + fingerprint
                    variants.append(variant)
    return variants


def read_result(url, cache):
    clean = share_url(url)
    if not clean:
        raise ValueError("Invalid simulation URL")
    parts = urllib.parse.urlsplit(clean)
    key = parts.path.rsplit("/", 1)[1]
    database = parts.path.startswith("/db/")
    path = cache / (("db-" if database else "") + key + ".json") if cache else None
    if path and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    route = "/api/share/db/" if database else "/api/share/"
    endpoint = urllib.parse.urlunsplit((parts.scheme, parts.netloc, route + key, "", ""))
    for attempt in range(3):
        try:
            req = urllib.request.Request(endpoint, headers={"User-Agent": "gi-rec-import/1.0"})
            with urllib.request.urlopen(req, timeout=40) as response:
                raw = response.read()
            result = json.loads(raw)
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            return result
        except urllib.error.HTTPError as error:
            if error.code in (404, 410) or attempt == 2:
                raise
            time.sleep(attempt + 1)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def normalize_result(result, names, url=None):
    members = result.get("character_details") or []
    targets = result.get("target_details") or []
    statistics = result.get("statistics") or {}
    if len(members) != 4 or len(targets) != 1 or not single_target(result):
        raise ValueError("Import requires four characters and one target")
    dps = (statistics.get("dps") or {}).get("mean")
    if not isinstance(dps, (int, float)) or not math.isfinite(dps) or dps <= 0:
        raise ValueError("Missing positive mean DPS")
    index = build_char_index(names, {})
    member_keys = [index.get(m["name"], m["name"]) for m in members]
    if len(set(member_keys)) != 4 or any(k not in names for k in member_keys):
        raise ValueError("Unknown or duplicate character")

    def canonical(who):
        key = index.get(who, who)
        if key in member_keys:
            return key
        matches = [k for k in member_keys if len(who) >= 3 and k.startswith(who)]
        if len(matches) == 1:
            return matches[0]
        raise ValueError(f"Unknown or ambiguous config alias: {who}")

    slots = {k: {"main": [], "subs": defaultdict(float), "mods": defaultdict(float),
                 "sum": defaultdict(float), "rollCounts": defaultdict(float)} for k in member_keys}
    config = result.get("config_file") or ""
    for raw in config.splitlines():
        line = re.split(r"#|//", raw, maxsplit=1)[0].strip()
        match = re.match(r"(\w+)\s+add\s+stats\s+(.+)", line)
        if not match:
            continue
        slot = slots[canonical(match[1].lower())]
        values = _stat_values(match[2])
        for stat, value in values:
            slot["sum"][stat] += value
        stat_keys = {s for s, _ in values}
        fixed_main = [(stat, value) for stat, value in values if value in FIXED_MAIN.get(stat, ())]
        has_substats = stat_keys == SUB_KEYS or (stat_keys <= SUB_KEYS and len(stat_keys) >= 5 and {"cr", "cd"} <= stat_keys)
        if has_substats and not fixed_main:
            for stat, value in values:
                slot["subs"][stat] += value
            for stat, expr in STAT_RE.findall(match[2]):
                factors = [float(v) for v in expr.split("*")]
                count = math.prod(v for v in factors[1:] if v >= 1) if len(factors) > 1 else _rolls(stat, factors[0])
                slot["rollCounts"][stat] += count
            continue
        pieces, extras = [], []
        for stat, value in values:
            if (stat, value) in fixed_main:
                continue
            matched = False
            bases = [MAIN_VALUE.get(stat), FOUR_STAR_MAIN.get(stat)]
            if stat not in ("hp", "atk") and MAIN_VALUE.get(stat):
                bases.append(MAIN_VALUE[stat] * 0.75)
                if ("hp", 3824) in fixed_main and ("atk", 248.8) in fixed_main:
                    bases.append(MAIN_VALUE[stat] * 0.8)
            for base in filter(None, bases):
                n = round(value / base)
                tolerance = 0.51 * max(n, 1) if stat == "em" else 0.001
                if 1 <= n <= 3 and abs(value - n * base) < tolerance:
                    pieces += [stat] * n
                    matched = True
                    break
            if not matched:
                extras.append((stat, value))
        if len(pieces) == 3 and not slot["main"]:
            slot["main"] = pieces
            values = extras
        elif fixed_main and re.search(r"(?:#|//)\s*main\b", raw, re.I):
            slot["unparsedMain"] = True
        for stat, value in values:
            slot["mods"][stat] += value

    team = []
    for member, key in zip(members, member_keys):
        slot = slots[key]
        if len(slot["main"]) not in (0, 3):
            raise ValueError(f"Ambiguous artifact main stats for {key}")
        for stat, value in zip(STAT_ORDER, member.get("stats") or []):
            if stat and abs(value - slot["sum"].get(stat, 0)) > 0.005:
                raise ValueError(f"Config/result stat mismatch for {key}: {stat}")
        if any(abs(v) > 0.005 for v in (member.get("stats") or [])[len(STAT_ORDER):]):
            raise ValueError(f"Unsupported result stat for {key}")
        if any(stat not in STAT_ORDER and stat not in ("stellar-swirl%", "stellar-conduct%") for stat in slot["sum"]):
            raise ValueError(f"Unknown stat for {key}")
        subs = {s: _rolls(s, v) for s, v in slot["subs"].items()}
        total = None
        if any(value < 0 for value in slot["subs"].values()):
            slot["unparsedMain"] = True
            slot["main"] = []
        if not slot["main"]:
            if slot["subs"] and not slot.get("unparsedMain"):
                total = {s: round(v, 6) for s, v in sorted(slot["subs"].items())}
            else:
                total = {s: round(v, 6) for s, v in sorted(slot["sum"].items())}
                slot["mods"] = {}
            subs = {}
        weapon = member.get("weapon") or {}
        talents = member.get("talents") or {}
        team.append({
            "name": key, "element": member.get("element"), "cons": int(member.get("cons") or 0),
            "weapon": weapon.get("name"), "refine": int(weapon.get("refine") or 1),
            "sets": member.get("sets") or {}, "main": slot["main"], "subs": subs,
            "subValues": {s: round(v, 6) for s, v in sorted(slot["subs"].items())} if slot["main"] else {},
            "rollCounts": {s: round(v, 1) for s, v in sorted(slot["rollCounts"].items())
                           if slot["main"] and abs(v - subs.get(s, 0)) > 0.05},
            "total": total,
            "mods": {s: round(v, 6) for s, v in sorted(slot["mods"].items())},
            "kqmArt": kqm_artifacts(subs, member.get("sets")), "lvl": member.get("level"),
            "talents": [talents.get(k) for k in ("attack", "skill", "burst")],
        })
    fingerprint = sha256((config + "\n" + repr(dps)).encode("utf-8")).hexdigest()[:20]
    host = urllib.parse.urlsplit(url).hostname if url else None
    engine = {"wfpsim.com": "wfpsim", "www.wfpsim.com": "wfpsim", "sim.kqm.gg": "kqmsim",
              "soldanto.com": "soldanto", "gcsim.app": "gcsim"}.get(host)
    return audit_community_sim({"id": None, "key": "community-" + fingerprint, "simulator": "sim",
            **({"engine": engine} if engine else {}),
            "simVersion": result.get("sim_version"), "mode": result.get("mode"), "targets": 1,
            "chars": member_keys, "dps": dps, "dur": (statistics.get("duration") or {}).get("mean"),
            "iterations": statistics.get("iterations"), "team": team,
            "config": re.sub(r'https?://\S+', "[link removed]", config)})


def main():
    parser = argparse.ArgumentParser(description="Append simulation builds from Excel workbooks")
    parser.add_argument("workbook", type=Path, nargs="+")
    parser.add_argument("--sheet", action="append", help="only read the selected worksheet (repeatable)")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--skip-unavailable", action="store_true", help="skip shares that return HTTP 404 or 410")
    parser.add_argument("--reviewed", action="store_true", help="equipment is reviewed; keep artifact checks independent")
    parser.add_argument("--supplement", type=Path, action="append", default=[], help="additional normalized reconstructed builds")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("community_sims.json"))
    args = parser.parse_args()
    links = list(dict.fromkeys(url for path in args.workbook for url in workbook_links(path, args.sheet)))
    if not links:
        raise ValueError("The selected worksheets contain no supported simulation links")
    names = load_names()
    def download(url):
        try:
            return read_result(url, args.cache)
        except urllib.error.HTTPError as error:
            if args.skip_unavailable and error.code in (404, 410):
                print(f"Unavailable share: {urllib.parse.urlsplit(url).path.rsplit('/', 1)[1]}")
                return None
            raise
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(download, links))
    excluded = {url for url, result in zip(links, results) if result and not single_target(result, allow_unknown=True)}
    if excluded:
        print(f"Skipped simulations with invalid target counts: {len(excluded)}")
    by_url = {url: normalize_result(result, names, url) for url, result in zip(links, results)
              if url not in excluded and result and len(result.get("character_details") or []) == 4}
    sims = list(by_url.values())
    variants = [sim for path in args.workbook for sim in workbook_variants(path, by_url, names, args.sheet, excluded)]
    sims.extend(variants)
    for path in args.supplement:
        for extra in json.loads(path.read_text(encoding="utf-8")):
            if not single_target(extra, allow_unknown=True):
                continue
            if (not extra.get("reconstructed") or len(extra.get("chars") or []) != 4
                    or {m.get("name") for m in extra.get("team") or []} != set(extra["chars"])
                    or not math.isfinite(extra.get("dps", 0)) or extra["dps"] <= 0):
                raise ValueError("Invalid reconstructed build")
            for member in extra["team"]:
                if member["name"] not in names or not 0 <= member["cons"] <= 6 or not 1 <= member["refine"] <= 5:
                    raise ValueError("Invalid reconstructed equipment or constellation")
                member["kqmArt"] = kqm_artifacts(member.get("subs") or {}, member.get("sets"), member.get("rollCounts"))
            extra["id"], extra["simulator"] = None, "sim"
            sims.append(extra)
    previous = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {"version": 1, "simulations": []}
    if previous.get("version") != 1:
        raise ValueError("Unsupported simulation snapshot version")
    merged = {s["key"]: {**s, "simulator": "sim"} for s in previous["simulations"]}
    superseded = {s["rerunOf"] for s in merged.values() if s.get("rerunOf")}
    sims = [s for s in sims if s["key"] not in superseded]
    added = sum(s["key"] not in merged for s in {s["key"]: s for s in sims}.values())
    for sim in sims:
        if args.reviewed and not sim.get("reconstructed"):
            sim["assumed"] = False
        existing = merged.get(sim["key"], {})
        if existing.get("assumed") is False:
            sim["assumed"] = False
        overrides = {m["name"] for m in existing.get("team", []) if m.get("kqmArtOverride") is True}
        for member in sim["team"]:
            if member["name"] in overrides:
                member["kqmArtOverride"] = True
        merged[sim["key"]] = sim
    for sim in merged.values():
        audit_community_sim(sim)
    snapshot = {"version": 1, "simulations": list(merged.values())}
    text = json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n"
    if not args.output.exists() or args.output.read_text(encoding="utf-8") != text:
        args.output.write_text(text, encoding="utf-8", newline="\n")
    compliant = sum(all(m["kqmArt"] for m in s["team"]) for s in sims)
    small = sum(r is not None and len(r.get("character_details") or []) != 4 for r in results)
    print(f"Read {len(sims)} builds ({len(variants)} constellation variants); added {added}; total {len(merged)}; ignored non-four-character teams: {small}; KQMS artifacts: {compliant}/{len(sims)}")


if __name__ == "__main__":
    main()
