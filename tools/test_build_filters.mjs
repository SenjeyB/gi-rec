import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { init, matchesBuildFilters, query, teamBuilds } from "../js/db.js";

test("the free C1 mode allows event characters up to C1 without changing standard or inventory limits", async t => {
  const chars = ["yaemiko", "odette", "bennett", "luminecryo"];
  const names = JSON.parse(readFileSync(new URL("../names.json", import.meta.url), "utf8"));
  const build = (dps, yae, odette, weapon = null) => ({
    dps, kqmArt: true, kqmCons: !yae && !odette && weapon == null,
    members: [yae, odette, 6, 6].map((cons, i) => ({ cons, weapon: i === 0 ? weapon : null, refine: 1, sets: [] })),
  });
  const db = {
    dict: { chars, weapons: ["paid"], sets: [] }, weaponMeta: [{ rarity: 5 }], stats: { builds: 5 },
    teams: [{ chars: [0, 1, 2, 3], builds: [
      build(500, 2, 0), build(400, 0, 1), build(300, 1, 0, 0), build(200, 1, 0), build(100, 0, 0),
    ] }],
  };
  t.mock.method(globalThis, "fetch", async url => ({ ok: true, json: async () => url.endsWith("db.json") ? db : {} }));
  await init(names);
  const free = { consMode: "free-c1" };
  assert.equal(query({ consMode: "standard" })[0].dps, 100);
  assert.equal(query(free)[0].dps, 200);
  assert.equal(query({ ...free, fiveStar: "any" })[0].dps, 300);
  assert.equal(query({ ...free, kqmFull: true })[0].dps, 100);
  assert.equal(query({ ...free, cons: { yaemiko: 6, odette: 1 } })[0].dps, 200);
  assert.equal(query({ consMode: "mine", cons: { yaemiko: 0 } })[0].dps, 100);
  assert.equal(query({ consMode: "any" })[0].dps, 500);
  assert.deepEqual(teamBuilds(0, { ...free, fiveStar: "any" }).map(b => [b.dps, b.buildIndex]),
    [[300, 2], [200, 3], [100, 4]]);
  assert.deepEqual(teamBuilds(0, { ...free, fiveStar: "none" }).map(b => b.dps), [200, 100]);
});

test("equipment and artifact stats filter individual variants before DPS selection", async (t) => {
  const members = Array.from({ length: 4 }, () => ({ cons: 0, weapon: 0, refine: 1, sets: [[0, 4]] }));
  const partial = [{ ...members[0], sets: [] }, ...members.slice(1)];
  const data = {
    dict: { chars: ["a", "b", "c", "d"], weapons: ["sword"], sets: ["test"] },
    weaponMeta: [{ rarity: 4 }],
    stats: { builds: 3 },
    teams: [{ chars: [0, 1, 2, 3], builds: [
      { dps: 300, members: partial, incomplete: true, hasArtifactStats: true },
      { dps: 200, members, reconstructed: true, kqmArt: true },
      { dps: 100, members, hasArtifactStats: true },
    ] }],
  };
  t.mock.method(globalThis, "fetch", async (url) => {
    assert.match(url, /data\/(db|refs)\.json$/);
    return { ok: true, json: async () => url.endsWith("db.json") ? data : {} };
  });
  await init({});
  for (const [filters, expected] of [
    [{}, [300, 200, 100]],
    [{ completeBuilds: true }, [200, 100]],
    [{ completeStats: true }, [300, 100]],
    [{ completeBuilds: true, completeStats: true }, [100]],
  ]) {
    assert.equal(query(filters)[0].dps, expected[0]);
    assert.deepEqual(query({ ...filters, allBuilds: true }).map(b => b.dps), expected);
    assert.deepEqual(teamBuilds(0).filter(b => matchesBuildFilters(b, filters)).map(b => b.dps), expected);
  }
  assert.deepEqual(query({ kqmArt: true, completeStats: true }), []);
});

test("Zibai warnings follow the selected build in search and details", async (t) => {
  const members = Array.from({ length: 4 }, () => ({ cons: 0, weapon: null, sets: [] }));
  const db = {
    dict: { chars: ["zibai", "linnea", "illuga", "columbina"], weapons: [], sets: [] },
    weaponMeta: [], stats: { builds: 2 },
    teams: [{ chars: [0, 1, 2, 3], builds: [
      { dps: 200414, members, dpsWarning: true }, { dps: 189080, members, kqmArt: true },
    ] }],
  };
  t.mock.method(globalThis, "fetch", async url => ({ ok: true, json: async () => url.endsWith("db.json") ? db : {} }));
  await init({});
  assert.equal(query()[0].dpsWarning, true);
  assert.equal(query({ kqmArt: true })[0].dpsWarning, false);
  assert.deepEqual(teamBuilds(0).map(b => b.dpsWarning), [true, false]);
});
