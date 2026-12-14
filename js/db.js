import { siteURL } from "./paths.js";

let db = null;
let refs = null;
let names = {};
let baseCap = {};

const FREE_C1 = new Set([
  "albedo", "ayaka", "ayato", "baizhu", "chiori", "clorinde", "cyno", "dehya",
  "diluc", "emilie", "eula", "ganyu", "hutao", "itto", "jean", "keqing", "klee",
  "kokomi", "lyney", "mizuki", "mona", "navia", "nilou", "qiqi", "shenhe",
  "sigewinne", "tartaglia", "tighnari", "wanderer", "wriothesley", "xianyun",
  "xiao", "yaemiko", "yoimiya",
]);

async function loadJSON(path) {
  const resp = await fetch(siteURL(path), { cache: "no-cache" });
  if (!resp.ok) throw new Error(`${path}: ${resp.status}`);
  return resp.json();
}

export async function init(namesJson) {
  names = namesJson || {};
  baseCap = {};
  for (const k of Object.keys(names)) {
    const e = names[k] || {};
    baseCap[k] = (e.stars || 0) >= 3 ? 0 : 6;
  }
  [db, refs] = await Promise.all([
    loadJSON("data/db.json"),
    loadJSON("data/refs.json"),
  ]);
  return { teams: db.teams.length, builds: db.stats.builds, generated: db.generated };
}

export function ready() { return !!db; }
export function meta() { return db ? { ...db.stats, generated: db.generated, hasYSHelper: !!db.yshelper } : null; }
export function references() { return refs; }

let examplesRequest;
export function loadTeamExamples() {
  examplesRequest ??= loadJSON("data/team-examples.json").catch((error) => {
    examplesRequest = null;
    throw error;
  });
  return examplesRequest;
}

let extraExamples;
export async function builderExamples(mode, slot, season) {
  extraExamples ??= loadJSON("data/yshelper/examples.json").catch(() => {
    extraExamples = null;
    return null;
  });
  const [base, extra] = await Promise.all([loadTeamExamples(), extraExamples]);
  const ordinary = base.map(members => ({members, example: true}));
  if (!extra) return ordinary;
  const abyss = mode === "abyss";
  const current = season && season === extra.start[mode];
  const rows = [];
  for (const [members, halves, bosses, past] of extra.teams) {
    const counts = abyss ? halves : bosses;
    if (!counts && !(abyss && past)) continue;
    const uses = current && counts ? counts[slot] : 0;
    const total = counts ? counts.reduce((a, b) => a + b, 0) : 0;
    rows.push({members, example: true, uses, total, past});
  }
  rows.sort((a,b) => b.uses - a.uses || b.total - a.total || b.past - a.past);
  return [...rows.filter(r => r.uses), ...ordinary, ...rows.filter(r => !r.uses)];
}

export function charactersInDb() {
  const out = new Set();
  if (!db) return out;
  for (const t of db.teams) for (const i of t.chars) out.add(db.dict.chars[i]);
  return out;
}

export function weaponKey(idx) {
  return idx == null ? null : db.dict.weapons[idx];
}
export function setKey(idx) { return db.dict.sets[idx]; }

export function hasCompleteEquipment(members) {
  return members?.length === 4 && members.every(member =>
    member.weapon != null && member.weapon !== "" && member.sets?.length > 0);
}

export function matchesBuildFilters(build, opts) {
  return (!opts.kqmArt || !!build.kqmArt)
    && (!opts.kqmFull || (build.kqmCons && build.kqmArt))
    && (!opts.completeBuilds || !build.incomplete)
    && (!opts.completeStats || !!build.hasArtifactStats)
    && (opts.showBossRuns !== false || build.origin !== "clear");
}

function isFiveStar(weaponIdx) {
  if (weaponIdx == null) return false;
  const m = db.weaponMeta[weaponIdx];
  return !!m && m.rarity === 5;
}

function expandBuild(team, build) {
  return build.members.map((m, i) => ({
    char: db.dict.chars[team.chars[i]],
    cons: m.cons,
    weapon: weaponKey(m.weapon),
    refine: m.refine,
    fiveStar: isFiveStar(m.weapon),
    freeWeapon: !!db.weaponMeta[m.weapon]?.free,
    sets: (m.sets || []).map(([si, pieces]) => ({ key: db.dict.sets[si], pieces })),
  }));
}

export function query(opts = {}, onlyTeam = null) {
  if (!db) return [];
  if (onlyTeam !== null && !db.teams[onlyTeam]) return [];
  const invCons = opts.cons || {};
  const invWeapons = opts.weapons || {};
  const fiveMode = opts.onlyMyWeapons ? "mine" : (opts.fiveStar || (opts.allowFiveStar ? "r1" : "none"));
  const allowFive = fiveMode !== "none";
  const onlyMine = fiveMode === "mine";
  const refineCap = fiveMode === "r1" ? 1 : 5;
  const strict = !!opts.strictCons;
  const consMode = opts.consMode || "mine";
  const source = opts.source || "all";

  const capFor = (charKey) => {
    const base = baseCap[charKey] === undefined ? 6 : baseCap[charKey];
    if (consMode === "any" && !strict) return 6;
    if (consMode === "standard" && !strict) return base;
    if (consMode === "free-c1" && !strict) return FREE_C1.has(charKey) ? 1 : base;
    const own = invCons[charKey];
    if (own === undefined) return base;
    const fiveStar = base < 6;
    if (strict && fiveStar) return own;
    return Math.max(base, own);
  };

  const out = [];
  const end = onlyTeam === null ? db.teams.length : onlyTeam + 1;
  for (let teamIndex = onlyTeam ?? 0; teamIndex < end; teamIndex++) {
    const team = db.teams[teamIndex];
    const charKeys = team.chars.map((i) => db.dict.chars[i]);
    const matches = [];

    for (let bi = 0; bi < team.builds.length; bi++) {
      const build = team.builds[bi];
      if (!matchesBuildFilters(build, opts)) continue;
      const real = build.origin === "clear" || build.origin === "dummy";
      if (source === "kqm" && real) continue;
      if (source === "real" && !real) continue;
      let ok = true;
      const needed = onlyMine ? {} : null;
      for (let i = 0; i < build.members.length; i++) {
        const m = build.members[i];
        if (m.cons > capFor(charKeys[i])) { ok = false; break; }
        if (fiveMode !== "any" && build.source === "mhydps" && m.weapon == null) { ok = false; break; }
        if (isFiveStar(m.weapon)) {
          const key = weaponKey(m.weapon);
          if (!db.weaponMeta[m.weapon]?.free && (!allowFive || (m.refine ?? 5) > refineCap)) { ok = false; break; }
          if (needed && m.refine == null) { ok = false; break; }
          if (needed) (needed[key] ||= []).push(m.refine);
        }
      }
      if (ok && needed && !haveCopies(needed, invWeapons)) ok = false;
      if (!ok) continue;
      matches.push([build, bi]);
      if (!opts.allBuilds) break;
    }
    for (const [best, bestIndex] of matches) out.push({
      teamIndex,
      buildIndex: bestIndex,
      chars: charKeys,
      display: charKeys.map((k) => (names[k] && names[k].name) || k),
      dps: best.dps,
      sims: best.sims,
      dpsWarning: !!best.dpsWarning,
      src: best.src,
      key: best.key || "",
      incomplete: !!best.incomplete,
      hasArtifactStats: !!best.hasArtifactStats,
      origin: best.origin || null,
      source: best.source || null,
      kqmCons: !!best.kqmCons,
      kqmArt: !!best.kqmArt,
      build: expandBuild(team, best),
      buildCount: team.builds.length,
    });
  }
  if (onlyTeam === null) out.sort((a, b) => b.dps - a.dps);
  return out;
}

function ownedRefines(have) {
  if (have == null) return [];
  if (typeof have === "number") return Array(have).fill(5);
  if (!Array.isArray(have)) return [Number(have.refine) || 1];
  return have;
}

export function haveCopies(needed, owned) {
  for (const [key, refines] of Object.entries(needed)) {
    const have = ownedRefines(owned[key]);
    if (!have.length) return false;
    if (have.length < refines.length) return false;
    const need = refines.slice().sort((a, b) => b - a);
    const got = have.slice().sort((a, b) => b - a);
    for (let i = 0; i < need.length; i++) if (got[i] < need[i]) return false;
  }
  return true;
}

export function copiesNeeded(build) {
  const need = {};
  for (const m of build || []) {
    if (m && m.fiveStar && m.weapon) (need[m.weapon] ||= []).push(m.refine || 1);
  }
  return need;
}

export function subtractCopies(owned, needed) {
  const out = {};
  for (const [k, v] of Object.entries(owned || {})) out[k] = ownedRefines(v).slice();
  for (const [key, refines] of Object.entries(needed || {})) {
    const have = (out[key] || []).slice().sort((a, b) => a - b);
    for (const r of refines.slice().sort((a, b) => b - a)) {
      const i = have.findIndex((x) => x >= r);
      if (i < 0) return null;
      have.splice(i, 1);
    }
    out[key] = have;
  }
  return out;
}

const shardCache = new Map();
const shardPending = new Map();

async function loadShard(n, isYS) {
  const v = encodeURIComponent((isYS ? db.yshelper : db).generated || "");
  const path = siteURL(`data/${isYS ? "yshelper/" : ""}details/${n}.json?v=${v}`);
  if (shardCache.has(path)) return shardCache.get(path);
  if (shardPending.has(path)) return shardPending.get(path);
  const task = fetch(path, { cache: "force-cache" })
    .then((r) => (r.ok ? r.json() : {}))
    .catch(() => ({}))
    .then((data) => { shardCache.set(path, data); shardPending.delete(path); return data; });
  shardPending.set(path, task);
  return task;
}

export async function loadDetails(teamIndex, buildIndex) {
  if (!db || teamIndex == null || buildIndex == null || buildIndex < 0) return null;
  const team = db.teams[teamIndex];
  const build = team?.builds[buildIndex];
  if (!build) return null;
  const isYS = build.ys != null;
  const size = isYS ? db.yshelper.shardSize : db.shardSize || 250;
  const index = isYS ? build.ys : teamIndex;
  const shard = await loadShard(Math.floor(index / size), isYS);
  const entry = isYS ? shard[index % size] : shard[teamIndex]?.[buildIndex];
  if (!entry) return null;
  const order = db.dict.subOrder || [];
  const keys = isYS ? db.yshelper.stats : db.dict.stats;
  const members = isYS && team.ysOrder ? team.ysOrder.map(i => entry.members[i]) : entry.members;
  return members.map((m) => ({
    profile: m.profile,
    mainValues: m.mainValues,
    panel: m.panel,
    pieces: m.pieces?.map(([slot, level, stat, value, ...subs]) => ({
      slot, level, stat, value,
      subs: Array.from({length: subs.length / 2}, (_, i) => [order[subs[i*2]], subs[i*2+1]]),
    })),
    main: (m.main || []).map((si) => keys[si]),
    subs: order.map((stat, k) => ({ stat, rolls: (m.subs || [])[k] || 0,
      count: (m.counts || []).find(([si]) => keys[si] === stat)?.[1],
      value: (m.values || []).find(([si]) => keys[si] === stat)?.[1] })),
    total: m.tot ? m.tot.map(([si, value]) => ({ stat: keys[si], value })) : null,
    modifiers: (m.mods || []).map(([si, value]) => ({ stat: keys[si], value })),
    modifierSources: (m.modSources || []).map((source) => ({
      weapon: source.weapon,
      stats: source.stats.map(([si, value]) => ({ stat: keys[si], value })),
    })),
    unverifiedModifiers: (m.unverified || []).map(([si, value]) => ({ stat: keys[si], value })),
  }));
}

export function teamBuilds(teamIndex, options = {}) {
  if (!Number.isInteger(teamIndex)) return [];
  const variants = query({ consMode: "any", fiveStar: "any", ...options, allBuilds: true }, teamIndex);
  return variants.map(team => ({
    ...team,
    aboveStandard: team.build.some(slot => slot.cons > (baseCap[slot.char] ?? 6)),
  }));
}
