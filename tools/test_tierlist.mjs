import assert from "node:assert/strict";
import test from "node:test";
import { MIN_FLEX_TEAMS, flexibleTeams } from "../js/tierlist.js";

const team = (dps, ...mates) => ({ members: ["focal", ...mates], dps });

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
