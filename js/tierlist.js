import { acquisitionTargets } from "./acquisitions.js";

export const MIN_FLEX_TEAMS = 3;

export function indexTierTeams(pools, displayMode, budget, owned) {
  const recommend = displayMode === "not-owned";
  const byMember = new Map();
  for (const team of recommend ? pools.recommendations : pools.standard) {
    if (displayMode === "owned" && !team.members.every(key => owned.has(key))) continue;
    if (recommend && (!team.acquisition.cost || team.acquisition.cost > budget)) continue;
    const keys = recommend ? acquisitionTargets(team.acquisition) : team.members;
    for (const key of keys) {
      if (!byMember.has(key)) byMember.set(key, []);
      byMember.get(key).push(team);
    }
  }
  return byMember;
}

function compatible(left, right) {
  return left.pairs.every(pair => !right.pairs.includes(pair));
}

function extendSelection(entries, seed = []) {
  const selected = [...seed];
  const usedPairs = new Set(seed.flatMap(entry => entry.pairs));
  for (const entry of entries) {
    if (entry.pairs.some(pair => usedPairs.has(pair))) continue;
    selected.push(entry);
    for (const pair of entry.pairs) usedPairs.add(pair);
  }
  return selected;
}

export function flexibleTeams(teams, char) {
  const entries = [];
  const compositions = new Set();
  for (const team of teams) {
    if (team.members.length !== 4) continue;
    const mates = team.members.filter(member => member !== char).sort();
    if (mates.length !== 3 || new Set(mates).size !== 3) continue;
    const [a, b, c] = mates;
    const composition = mates.join("/");
    if (compositions.has(composition)) continue;
    compositions.add(composition);
    entries.push({ team, pairs: [a + "/" + b, a + "/" + c, b + "/" + c] });
  }

  const selected = extendSelection(entries);
  if (selected.length >= MIN_FLEX_TEAMS) return selected.map(entry => entry.team);

  // A strong build can block several compatible teams. Check whether three can
  // qualify together before leaving the character unranked.
  for (let i = 0; i < entries.length - 2; i++) {
    const first = entries[i];
    const partners = entries.slice(i + 1).filter(entry => compatible(first, entry));
    for (let j = 0; j < partners.length - 1; j++) {
      const second = partners[j];
      const third = partners.slice(j + 1).find(entry => compatible(second, entry));
      if (third) {
        return extendSelection(entries, [first, second, third])
          .map(entry => entry.team).sort((a, b) => b.dps - a.dps);
      }
    }
  }
  return selected.map(entry => entry.team);
}
