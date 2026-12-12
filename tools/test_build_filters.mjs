import assert from "node:assert/strict";
import test from "node:test";
import { init, matchesBuildFilters, query, teamBuilds } from "../js/db.js";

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
