import { t } from "./i18n.js";
import { charLabel, weaponLabel, setLabel, statLabel } from "./labels.js";
import { loadDetails, matchesBuildFilters, teamBuilds } from "./db.js";
import { siteURL } from "./paths.js";

const ROLL_VALUE = {
  "hp": 253.94, "hp%": 0.0496, "atk": 16.54, "atk%": 0.0496, "def": 19.68,
  "def%": 0.062, "er": 0.0551, "em": 19.82, "cr": 0.0331, "cd": 0.0662,
};
const isPercent = (stat) => stat.endsWith("%") || ["er", "cr", "cd", "heal"].includes(stat);

function statValue(stat, v) {
  return isPercent(stat) ? `${(v * 100).toFixed(1)}%` : String(Math.round(v));
}

function subValue(stat, rolls) {
  return statValue(stat, (ROLL_VALUE[stat] || 0) * rolls);
}

const fmtRolls = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

const TOTAL_ORDER = ["cr", "cd", "atk%", "atk", "hp%", "hp", "def%", "def", "em", "er", "heal"];
const totalRank = (stat) => {
  const i = TOTAL_ORDER.indexOf(stat);
  return i < 0 ? TOTAL_ORDER.length : i;
};

const SIM_URL = "https://db.kqm.gg/db/";

function videoUrl(src) {
  if (!src) return null;
  if (src.startsWith("yt:")) return "https://www.youtube.com/watch?v=" + src.slice(3);
  if (src.startsWith("bb:")) return "https://www.bilibili.com/video/" + src.slice(3);
  return /^https?:\/\//.test(src) ? src : null;
}

export function sourceLink(team, cls = "td-src") {
  const ys = team.origin === "yshelper";
  const href = ys ? (/^\d+$/.test(team.src) ? "https://www.yshelper.com/#/pages/team_result/team_result?from=view&team_id=" + team.src : null)
    : team.origin ? videoUrl(team.src) : team.src ? SIM_URL + team.src : null;
  if (!href) return null;
  const link = el("a", cls, t(ys ? "team.calculation" : team.origin ? "team.video" : "team.source"));
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.addEventListener("click", (event) => event.stopPropagation());
  return link;
}

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function icon(src, alt, cls) {
  const img = new Image();
  img.loading = "lazy";
  img.decoding = "async";
  img.src = siteURL(src);
  img.alt = alt || "";
  if (cls) img.className = cls;
  img.onerror = () => { img.style.visibility = "hidden"; };
  return img;
}

function kqmBadge(okCons, okArt) {
  const okFull = !!(okCons && okArt);
  const wrap = el("div", "td-kqm");
  for (const [ok, labelKey, hintKey] of [
    [okFull, "team.kqmFull", "team.kqmFullHint"],
    [okArt, "team.kqmArt", "team.kqmArtHint"],
  ]) {
    const b = el("span", `td-flag${ok ? " is-ok" : ""}`);
    b.appendChild(el("span", "td-flag-mark", ok ? "✓" : "✕"));
    b.appendChild(el("span", null, t(labelKey)));
    b.title = `${t(hintKey)}${ok ? "" : " — " + t("team.notKqm")}`;
    wrap.appendChild(b);
  }
  return wrap;
}

function modifierBlock(title, modifiers, weapon, unverified = false) {
  const box = el("div", "td-stats td-modifiers" + (unverified ? " td-unverified" : ""));
  box.appendChild(el("div", "td-stats-title", title));
  if (weapon) box.appendChild(el("div", "td-row-sub", weaponLabel(weapon)));
  const rows = el("div", "td-subs");
  for (const modifier of modifiers) {
    const row = el("div", "td-sub");
    row.appendChild(el("span", "td-sub-name", statLabel(modifier.stat)));
    row.appendChild(el("span", "td-sub-rolls", statValue(modifier.stat, modifier.value)));
    rows.appendChild(row);
  }
  box.appendChild(rows);
  return box;
}

function ysDetails(stats) {
  const box = el("details", "td-stats ys-details");
  box.appendChild(el("summary", "", t("team.ysDetails")));
  const addStats = (rows) => {
    const grid = el("div", "td-subs");
    for (const [stat, value] of rows) {
      const row = el("div", "td-sub");
      row.append(el("span", "td-sub-name", statLabel(stat)), el("span", "td-sub-rolls", statValue(stat, value)));
      grid.appendChild(row);
    }
    box.appendChild(grid);
  };
  addStats(["hp","atk","def","em","cr","cd","er"].map((key,i) => [key, stats.panel[i]]));
  for (const piece of stats.pieces) {
    const type = t("team.ysPieces." + piece.slot);
    const level = piece.level == null ? "" : " +" + piece.level;
    box.appendChild(el("div", "ys-piece", type + level));
    box.appendChild(el("span", "td-main", statLabel(piece.stat) + " " + statValue(piece.stat, piece.value)));
    addStats(piece.subs);
  }
  return box;
}

function memberBlock(slot, stats, real) {
  const card = el("div", "td-member");

  const head = el("div", "td-member-head");
  const portrait = el("div", "td-portrait");
  portrait.appendChild(icon(`characters/${slot.char}.png`, charLabel(slot.char), "td-avatar"));
  portrait.appendChild(el("span", "cons-badge", `C${slot.cons}`));
  head.appendChild(portrait);
  head.appendChild(el("div", "td-member-name", charLabel(slot.char)));
  card.appendChild(head);
  if (stats?.profile) {
    const [level, , ...talents] = stats.profile;
    card.appendChild(el("div", "td-row-sub", t("team.ysProfile", {level, talents: talents.join(" / ")})));
  }

  if (slot.weapon) {
    const row = el("div", "td-row");
    const w = el("div", `td-icon${slot.fiveStar ? " is-five" : ""}`);
    w.appendChild(icon(`weapons/${slot.weapon}.png`, "", ""));
    row.appendChild(w);
    const txt = el("div", "td-row-text");
    txt.appendChild(el("div", "td-row-title", weaponLabel(slot.weapon)));
    if (slot.refine != null) {
      const level = stats?.profile ? t("team.ysWeapon", {level: stats.profile[1]}) + " · " : "";
      txt.appendChild(el("div", "td-row-sub", level + `R${slot.refine}`));
    }
    row.appendChild(txt);
    card.appendChild(row);
  }

  if (slot.sets && slot.sets.length) {
    for (const s of slot.sets) {
      const row = el("div", "td-row");
      const i = el("div", "td-icon");
      i.appendChild(icon(`sets/${s.key}.png`, "", ""));
      row.appendChild(i);
      const txt = el("div", "td-row-text");
      txt.appendChild(el("div", "td-row-title", setLabel(s.key)));
      txt.appendChild(el("div", "td-row-sub", `×${s.pieces}`));
      row.appendChild(txt);
      card.appendChild(row);
    }
  } else {
    card.appendChild(el("div", "td-row td-muted", t(real ? "team.noArtifacts" : "team.noSet")));
  }

  if (stats?.modifierSources?.length || stats?.unverifiedModifiers?.length) {
    for (const source of stats.modifierSources || []) {
      card.appendChild(modifierBlock(t("team.weaponModel"), source.stats, source.weapon));
    }
    if (stats.unverifiedModifiers?.length) {
      card.appendChild(modifierBlock(t("team.unverifiedBonuses"), stats.unverifiedModifiers, null, true));
    }
  } else if (stats?.modifiers?.length) {
    card.appendChild(modifierBlock(t("team.simModifiers"), stats.modifiers));
  }

  if (stats && stats.total && stats.total.length) {
    const box = el("div", "td-stats");
    box.appendChild(el("div", "td-stats-title", t("team.artTotals")));
    const grid = el("div", "td-subs");
    const rows = stats.total.slice().sort((a, b) => totalRank(a.stat) - totalRank(b.stat));
    for (const s of rows) {
      const row = el("div", "td-sub");
      row.appendChild(el("span", "td-sub-name", statLabel(s.stat)));
      row.appendChild(el("span", "td-sub-rolls", statValue(s.stat, s.value)));
      grid.appendChild(row);
    }
    box.appendChild(grid);
    card.appendChild(box);
    return card;
  }

  if (stats && stats.main && stats.main.length) {
    const box = el("div", "td-stats");
    box.appendChild(el("div", "td-stats-title", t("team.mainStats")));
    const line = el("div", "td-mains");
    stats.main.forEach((st, i) => {
      const value = stats.mainValues?.[i];
      line.appendChild(el("span", "td-main", statLabel(st) + (value == null ? "" : " " + statValue(st, value))));
    });
    box.appendChild(line);
    card.appendChild(box);
  }

  const subs = ((stats && stats.subs) || []).filter((s) => s.rolls > 0 || s.value > 0);
  if (subs.length) {
    const box = el("div", "td-stats");
    box.appendChild(el("div", "td-stats-title", t("team.substats")));
    const grid = el("div", "td-subs");
    for (const s of subs.slice().sort((a, b) => b.rolls - a.rolls)) {
      const row = el("div", "td-sub" + (s.rolls > 2 ? " is-rolled" : ""));
      row.appendChild(el("span", "td-sub-name", statLabel(s.stat)));
      const val = el("span", "td-sub-rolls", s.value == null ? subValue(s.stat, s.rolls) : statValue(s.stat, s.value));
      if (s.count != null || s.rolls > 0) val.appendChild(el("span", "td-sub-count", ` (${fmtRolls(s.count ?? s.rolls)})`));
      row.appendChild(val);
      grid.appendChild(row);
    }
    box.appendChild(grid);
    card.appendChild(box);
  }

  if (stats?.panel) card.appendChild(ysDetails(stats));
  return card;
}

export function teamDps(team) {
  const prefix = team.estimated || team.origin === "clear" ? "~" : "";
  return prefix + Math.round(team.dps || 0).toLocaleString("en-US").replace(/,/g, " ");
}

export function markDpsWarning(node, team) {
  if (team.dpsWarning) {
    const hint = t("team.dpsWarning");
    const mark = el("sup", "dps-caution", "*");
    mark.title = hint;
    mark.setAttribute("aria-label", hint);
    node.appendChild(mark);
  }
  return node;
}

function variantsBlock(team, onPick, options, details, query) {
  const variants = teamBuilds(team.teamIndex, options);
  const all = options.allowVariant ? variants.filter(options.allowVariant) : variants;
  if (all.length < 2) return null;
  const box = el("div", "td-variants");
  const title = el("div", "td-stats-title");
  box.appendChild(title);
  const step = 15;
  let builds, first, last;
  const selectedBuild = all.find(v => v.buildIndex === team.buildIndex);
  const normalize = value => value.toLowerCase().replace(/ё/g, "е").trim();
  const search = el("input", "td-weapon-search");
  if (all.length > step && all.some(v => v.weaponVariant)) {
    search.type = "search";
    search.value = query;
    search.placeholder = t("team.searchWeapon");
    search.setAttribute("aria-label", search.placeholder);
    search.addEventListener("input", render);
    box.appendChild(search);
  }
  const list = el("div", "td-variant-list");
  box.appendChild(list);
  function matchingSlot(v, term) {
    return v.build.find(slot => slot.weapon && normalize(weaponLabel(slot.weapon) + " R" + slot.refine).includes(term));
  }
  function variantRow(v) {
    const current = v.buildIndex === team.buildIndex;
    const row = el("button", `td-variant${current ? " is-current" : ""}`);
    row.type = "button";
    row.setAttribute("aria-pressed", String(current));
    const who = el("div", "td-variant-members");
    v.build.forEach((slot) => {
      const cell = el("span", "td-variant-cell");
      const pic = new Image();
      pic.loading = "lazy";
      pic.src = siteURL(`characters/${slot.char}.png`);
      pic.alt = charLabel(slot.char);
      pic.title = `${charLabel(slot.char)} C${slot.cons}`;
      cell.appendChild(pic);
      cell.appendChild(el("span", "td-variant-cons", `C${slot.cons}`));
      if (slot.fiveStar) cell.classList.add("has-five");
      who.appendChild(cell);
    });
    row.appendChild(who);
    const term = normalize(search.value);
    const slot = term ? matchingSlot(v, term) : v.build.find(m => m.char === v.weaponVariant);
    if (slot?.weapon) {
      const weapon = el("span", "td-variant-weapon");
      weapon.title = charLabel(slot.char) + " · " + weaponLabel(slot.weapon) + " R" + slot.refine;
      weapon.append(icon("weapons/" + slot.weapon + ".png", charLabel(slot.char)),
        el("span", "", weaponLabel(slot.weapon)), el("b", "", "R" + slot.refine));
      row.appendChild(weapon);
    }
    if (v.origin === "clear") row.appendChild(el("span", "boss-run-badge", t("team.bossRun")));
    if (v.incomplete) row.appendChild(el("span", "incomplete-badge", "⚑ " + t("team.incomplete")));
    if (v.aboveStandard) row.appendChild(el("span", "td-variant-tag", t("team.aboveStd")));
    if (current) row.appendChild(el("span", "td-variant-tag is-current", t("team.shown")));
    const dps = el("span", "td-variant-dps", teamDps(v));
    row.appendChild(markDpsWarning(dps, v));
    if (!current) row.addEventListener("click", (e) => { e.stopPropagation(); onPick(v, search.value); });
    return row;
  }
  const prev = el("button", "macro-btn");
  const next = el("button", "macro-btn");
  prev.type = next.type = "button";
  function updateButtons() {
    prev.hidden = first === 0;
    next.hidden = last === builds.length;
    prev.textContent = "↑ " + t("views.showMore", {n: first});
    next.textContent = t("views.showMore", {n: builds.length - last}) + " ↓";
  }
  prev.onclick = () => {
    const from = Math.max(first - step, 0);
    prev.after(...builds.slice(from, first).map(variantRow));
    first = from;
    updateButtons();
  };
  next.onclick = () => {
    const end = Math.min(last + step, builds.length);
    next.before(...builds.slice(last, end).map(variantRow));
    last = end;
    updateButtons();
  };
  function render() {
    const term = normalize(search.value);
    builds = term ? all.filter(v => matchingSlot(v, term)) : all;
    title.textContent = t("team.variants", { n: builds.length });
    const start = builds.indexOf(selectedBuild);
    first = Math.floor(Math.max(0, start) / step) * step;
    last = Math.min(first + step, builds.length);
    list.replaceChildren(prev, ...builds.slice(first, last).map(variantRow), next);
    const selected = list.querySelector(".td-variant.is-current");
    if (selected) selected.after(details);
    else if (!term) list.prepend(details);
    updateButtons();
  }
  render();
  return box;
}

let infoId = 0;

async function fillPanel(panel, team, options = {}, focusVariant = false, query = "") {
  const ticket = Symbol();
  panel._ticket = ticket;
  panel.innerHTML = "";

  const head = el("div", "td-head");
  head.appendChild(el("div", "td-title", t("team.details")));
  head.appendChild(kqmBadge(team.kqmCons, team.kqmArt));

  const meta = el("div", "td-meta");
  if (team.incomplete) {
    meta.appendChild(el("span", "td-meta-item incomplete-badge", "⚑ " + t("team.incomplete")));
    const trigger = el("button", "info-tip-trigger", "ⓘ");
    trigger.type = "button";
    trigger.setAttribute("aria-label", t("team.incomplete"));
    const tip = el("span", "info-tip-text", t("team.incompleteInfo"));
    tip.id = "td-incomplete-info-" + (++infoId);
    tip.setAttribute("role", "tooltip");
    trigger.setAttribute("aria-describedby", tip.id);
    meta.append(trigger, tip);
  }
  if (team.origin === "clear") {
    meta.appendChild(el("span", "td-meta-item boss-run-badge", t("team.basedOnClear")));
  } else if (team.origin === "dummy") {
    meta.appendChild(el("span", "td-meta-item td-origin", t("team.originFull.dummy")));
    meta.appendChild(el("span", "td-meta-item", t("team.runs.dummy", { n: team.sims || 1 })));
  } else if (team.estimated || team.weaponVariant) {
    meta.appendChild(el("span", "td-meta-item", t("team.calculation")));
  } else if (team.sims) {
    meta.appendChild(el("span", "td-meta-item", t("team.sims", { n: team.sims })));
  }
  const source = sourceLink(team);
  if (source) meta.appendChild(source);
  head.appendChild(meta);

  const details = el("div", "td-current-detail");
  details.appendChild(head);
  if (team.dpsWarning) {
    details.appendChild(el("div", "td-dps-caution", "* " + t("team.dpsWarning")));
  }
  const grid = el("div", "td-members");
  details.appendChild(grid);
  const variants = variantsBlock(team, (v, term) => fillPanel(panel, v, options, true, term), options, details, query);
  panel.appendChild(variants || details);
  const currentRow = variants?.querySelector(".td-variant.is-current");

  if (focusVariant && currentRow) {
    currentRow.focus({ preventScroll: true });
    currentRow.scrollIntoView({ block: "nearest" });
  }

  const stats = await loadDetails(team.teamIndex, team.buildIndex);
  if (panel._ticket !== ticket) return;
  (team.build || []).forEach((slot, i) => {
    grid.appendChild(memberBlock(slot, stats && stats[i], !!team.origin));
  });
}

export async function buildPanel(team, options = {}) {
  if (!matchesBuildFilters(team, options)) throw new Error("Build excluded from this view");
  const panel = el("div", "team-detail");
  panel.addEventListener("click", (e) => e.stopPropagation());
  await fillPanel(panel, team, options);
  return panel;
}

export async function toggleDetail(row, team, options = {}) {
  const existing = row.nextElementSibling;
  if (existing && existing.classList.contains("team-detail")) {
    existing.remove();
    row.classList.remove("is-open");
    row.setAttribute("aria-expanded", "false");
    return false;
  }
  for (const open of row.parentElement.querySelectorAll(":scope > .team-detail")) open.remove();
  for (const r of row.parentElement.querySelectorAll(":scope > .team-row.is-open")) {
    r.classList.remove("is-open");
    r.setAttribute("aria-expanded", "false");
  }

  row.classList.add("is-open");
  row.setAttribute("aria-expanded", "true");
  const panel = el("div", "team-detail");
  panel.addEventListener("click", (event) => event.stopPropagation());
  row.after(panel);
  await fillPanel(panel, team, options);
  return panel.isConnected && row.classList.contains("is-open");
}
