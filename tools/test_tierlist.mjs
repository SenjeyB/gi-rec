import assert from "node:assert/strict";
import test from "node:test";
import { MIN_FLEX_TEAMS, flexibleTeams, indexTierTeams } from "../js/tierlist.js";
import { teamPools } from "../js/acquisitions.js";

const team = (dps, ...mates) => ({ members: ["focal", ...mates], dps });
const owned = new Set(["carry", "support", "healer", "flex"]);

function pools(options) {
  const names = { carry: { stars: 4 }, support: { stars: 4 } };
  const inventory = { characters: Object.fromEntries([...owned].map(key => [key, { cons: 0 }])) };
  const build = (dps, last, cons = 0, weapon = null) => ({
    members: ["carry", "support", "healer", last], dps,
    build: [{ char: "carry", cons }, { char: "support", cons: 0, weapon, fiveStar: !!weapon, refine: 1 },
            { char: "healer", cons: 0 }, { char: last, cons: 0 }],
  });
  return teamPools([
    build(100, "flex"), build(120, "flex", 1), build(125, "flex", 0, "bow"),
    build(105, "new"), build(145, "new", 1, "bow"),
  ], inventory, names, options);
}

test("regular tiers ignore the pull budget and all suggestion switches", () => {
  const normal = pools({ characters: true });
  for (const display of ["all", "owned"]) {
    const expected = indexTierTeams(normal, display, 4, owned);
    assert.deepEqual(expected.get("carry").map(t => t.dps), display === "owned" ? [100] : [105, 100]);
    assert.ok(expected.get("carry").every(t => !t.acquisition && !t.comparison));
    for (const characters of [true, false]) {
      const changed = pools({ characters, constellations: true, weapons: true });
      assert.deepEqual(indexTierTeams(changed, display, 0, owned), expected);
    }
  }
});

test("owned tiers exclude unavailable teammates before scoring DPS and flexibility", () => {
  const standard = [team(120, "a", "b", "missing"), team(110, "a", "d", "e"), team(90, "b", "d", "f")];
  const roster = new Set(["focal", "a", "b", "d", "e", "f"]);
  const ranked = () => indexTierTeams({ standard }, "owned", 4, roster);
  const without = ranked();
  assert.equal(without.has("missing"), false);
  assert.equal(without.get("focal")[0].dps, 110);
  assert.equal(flexibleTeams(without.get("focal"), "focal").length, 2);
  roster.add("missing");
  assert.equal(ranked().get("focal")[0].dps, 120);
  assert.equal(flexibleTeams(ranked().get("focal"), "focal").length, 3);
  roster.delete("focal");
  assert.equal(ranked().size, 0);
});

test("recommendation tiers rank only acquisition targets within the shared budget", () => {
  const all = pools({ characters: true, constellations: true, weapons: true });
  const ranked = budget => indexTierTeams(all, "not-owned", budget);
  assert.equal(ranked(0).size, 0);
  assert.deepEqual([...ranked(1).keys()].sort(), ["carry", "new", "support"]);
  assert.deepEqual(ranked(2).get("new").map(t => t.dps), [105]);
  assert.deepEqual(ranked(3).get("new").map(t => t.dps), [145, 105]);
  assert.deepEqual(ranked(3).get("carry").map(t => t.dps), [145, 120]);
  assert.deepEqual(ranked(3).get("support").map(t => t.dps), [145, 125]);
  for (const [option, key] of [["characters", "new"], ["constellations", "carry"], ["weapons", "support"]]) {
    const only = pools({ characters: false, [option]: true });
    assert.deepEqual([...indexTierTeams(only, "not-owned", 4).keys()], [key]);
  }
});

test("flexibility counts pairwise replacements, even with previously seen teammates", () => {
  const teams = [
    team(100, "a", "b", "c"),
    team(90, "a", "d", "e"),
    team(80, "b", "d", "f"),
  ];
  assert.deepEqual(flexibleTeams(teams, "focal"), teams);
});

test("flexibility finds an eligible trio when the strongest team conflicts with all three", () => {
  const teams = [
    team(100, "a", "b", "c"),
    team(90, "a", "b", "d"),
    team(80, "a", "c", "e"),
    team(70, "b", "c", "f"),
  ];
  assert.equal(MIN_FLEX_TEAMS, 3);
  assert.deepEqual(flexibleTeams(teams, "focal"), teams.slice(1));
});

test("loadout copies, reordering and a one-character substitution cannot pad the count", () => {
  const teams = [
    team(100, "a", "b", "c"),
    team(90, "b", "c", "a"),
    team(80, "a", "b", "d"),
    team(70, "a", "e", "f"),
    team(60, "j", "k"),
    { members: ["g", "h", "i"], dps: 50 },
  ];
  assert.deepEqual(flexibleTeams(teams, "focal"), [teams[0], teams[3]]);
});
