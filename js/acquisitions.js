const traveler = key => /^(lumine|aether|traveler)/.test(key);

export const MAX_ACQUISITIONS = 4;

export function acquisitionTargets(plan) {
  const changes = [...plan.characters, ...plan.constellations, ...plan.weapons];
  return [...new Set(changes.map(item => item.char))];
}

export function weaponAcquisitions(required, owned) {
  const need = required.slice().sort((a, b) => b.refine - a.refine);
  const have = (owned || []).slice().sort((a, b) => b - a).slice(0, need.length);
  const memo = new Map();
  function solve(index, used) {
    if (index === need.length) return { cost: 0, changes: [] };
    const key = `${index}:${used}`;
    if (memo.has(key)) return memo.get(key);
    const slot = need[index];
    const tail = solve(index + 1, used);
    let best = { cost: slot.refine + tail.cost,
      changes: [{ char: slot.char, weapon: slot.weapon, from: 0, to: slot.refine, cost: slot.refine }, ...tail.changes] };
    for (let i = 0; i < have.length; i++) {
      if (used & (1 << i)) continue;
      const cost = Math.max(0, slot.refine - have[i]);
      const next = solve(index + 1, used | (1 << i));
      if (cost + next.cost <= best.cost) {
        best = { cost: cost + next.cost, changes: [...(cost ? [
          { char: slot.char, weapon: slot.weapon, from: have[i], to: slot.refine, cost },
        ] : []), ...next.changes] };
      }
    }
    memo.set(key, best);
    return best;
  }
  return solve(0, 0);
}

export function acquisitionPlan(team, inventory, names, options = {}) {
  const characters = [], constellations = [], weapons = [];
  const required = {}, weaponComparison = {};
  for (const slot of team.build || []) {
    if (team.source === "mhydps" && (!slot.weapon || (slot.fiveStar && !slot.freeWeapon && slot.refine == null))) return null;
    const key = slot.char;
    const have = inventory.characters?.[key];
    const five = (names[key]?.stars || 0) >= 3 && !traveler(key);
    if (have === undefined) {
      if (options.characters === false) return null;
      characters.push({ char: key, to: slot.cons, cost: 1 });
    }
    const from = have?.cons || 0;
    if (five && slot.cons > from) {
      if (!options.constellations) return null;
      constellations.push({ char: key, from, to: slot.cons, cost: slot.cons - from });
    }
    if (slot.fiveStar && !slot.freeWeapon && slot.weapon) (required[slot.weapon] ||= []).push(slot);
  }
  for (const [key, slots] of Object.entries(required)) {
    const additions = weaponAcquisitions(slots, inventory.weapons?.[key] || []);
    if (additions.cost && !options.weapons) return null;
    weapons.push(...additions.changes);
    if (additions.cost) weaponComparison[key] = {
      owned: (inventory.weapons?.[key] || []).slice(),
      required: slots.map(slot => slot.refine),
    };
  }
  const cost = [...characters, ...constellations, ...weapons].reduce((sum, item) => sum + item.cost, 0);
  const signature = JSON.stringify({
    characters: characters.map(x => x.char).sort(),
    constellations: constellations.map(x => [x.char, x.from, x.to]).sort(),
    weapons: weapons.map(x => [x.weapon, x.from, x.to]).sort(),
  });
  return { characters, constellations, weapons, cost, signature, weaponComparison };
}

function comparisonKey(team) {
  if ((team.origin && team.origin !== "dummy" && team.origin !== "yshelper") || !team.build?.length || !(team.dps > 0) || !Number.isFinite(team.dps)) return null;
  return JSON.stringify([team.origin || "sim", !!team.incomplete, !!team.dpsWarning, team.build.map(slot => slot.char).sort()]);
}

export function comparisonBaseline(team, baselines, options = {}) {
  const consChanges = new Map((team.acquisition?.constellations || []).map(change => [change.char, change]));
  const weaponChanges = new Map((team.acquisition?.weapons || []).map(change => [change.char, change]));
  const targetKey = comparisonKey(team);
  if (!targetKey) return null;
  let best = null;
  for (const baseline of baselines) {
    if (comparisonKey(baseline) !== targetKey) continue;
    const previous = new Map(baseline.build.map(slot => [slot.char, slot]));
    const matches = team.build.every(slot => {
      const before = previous.get(slot.char);
      if (!before) return false;
      const cons = consChanges.get(slot.char);
      if (cons ? before.cons !== cons.from : !options.otherConstellations && before.cons !== slot.cons) return false;
      const weapon = weaponChanges.get(slot.char);
      if (weapon) return !weapon.from || (before.weapon === slot.weapon && before.refine === weapon.from);
      return options.otherWeapons || (before.weapon === slot.weapon && before.refine === slot.refine);
    });
    if (matches && (!best || baseline.dps > best.dps)) best = baseline;
  }
  return best;
}

export function buildDifferences(baseline, team) {
  const previous = new Map((baseline.build || []).map(slot => [slot.char, slot]));
  return (team.build || []).flatMap(slot => {
    const before = previous.get(slot.char);
    if (!before) return [];
    const cons = before.cons !== slot.cons ? { from: before.cons, to: slot.cons } : null;
    const differentRefine = before.refine != null && slot.refine != null && before.refine !== slot.refine;
    const weapon = before.weapon !== slot.weapon || differentRefine ? {
      from: { key: before.weapon, refine: before.refine },
      to: { key: slot.weapon, refine: slot.refine },
    } : null;
    return cons || weapon ? [{ char: slot.char, cons, weapon }] : [];
  });
}

export function affordableTeams(teams, inventory, names, options, budget) {
  const planned = [];
  const baselines = new Map();
  for (const team of teams) {
    const acquisition = acquisitionPlan(team, inventory, names, options);
    if (!acquisition || acquisition.cost > budget) continue;
    const candidate = { ...team, acquisition };
    planned.push(candidate);
    if (!acquisition.constellations.length && !acquisition.weapons.length) {
      const baseKey = comparisonKey(team);
      if (baseKey) {
        if (!baselines.has(baseKey)) baselines.set(baseKey, []);
        baselines.get(baseKey).push(candidate);
      }
    }
  }
  const unique = new Map();
  for (const team of planned) {
    let candidate = team;
    const { acquisition } = team;
    if (acquisition.constellations.length || acquisition.weapons.length) {
      const available = baselines.get(comparisonKey(team)) || [];
      const baseline = comparisonBaseline(team, available);
      if (!baseline || team.dps <= baseline.dps) continue;
      candidate = { ...team, comparison: { baseline, baselines: available, changes: buildDifferences(baseline, team) } };
    }
    const composition = team.chars || team.members || [];
    const key = composition.slice().sort().join(",") + acquisition.signature;
    const previous = unique.get(key);
    if (!previous || team.dps > previous.dps) unique.set(key, candidate);
  }
  return [...unique.values()].sort((a, b) => b.dps - a.dps);
}

export function teamPools(teams, inventory, names, options) {
  const planned = affordableTeams(teams, inventory, names, { ...options, characters: true }, MAX_ACQUISITIONS);
  const standard = [];
  const recommendations = [];
  for (const team of planned) {
    const { acquisition, ...build } = team;
    if (!acquisition.constellations.length && !acquisition.weapons.length) standard.push(build);
    if (options.characters || !acquisition.characters.length) recommendations.push(team);
  }
  return { standard, recommendations };
}
