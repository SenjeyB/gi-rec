import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import * as db from "../js/db.js";

const root = new URL("../", import.meta.url);
const read = async path => JSON.parse(await readFile(new URL(path, root), "utf8"));

test("YSHelper merges into ordinary results with unique compositions and aligned stats", async t => {
  const requests = [];
  t.mock.method(globalThis, "fetch", async url => {
    requests.push(url);
    return {ok:true, json: () => read(url)};
  });
  const names = await read("names.json");
  const main = await db.init(names);
  const any = {fiveStar:"any", consMode:"any"};
  const teams = db.query(any);
  const all = db.query({...any, allBuilds:true});
  const imported = all.filter(t => t.origin === "yshelper");
  const index = await read("tools/yshelper_snapshot.json");
  assert.equal(teams.length, main.teams);
  assert.equal(all.length, main.builds);
  const expected = index.teams.flatMap(t => t.builds).filter(b =>
    [b.targets, b.target_count, b.target_details?.length,
      b.statistics?.target_dps && Object.keys(b.statistics.target_dps).length]
      .every(n => n == null || Number(Array.isArray(n) ? n.length : n) === 1));
  assert.deepEqual(new Set(imported.map(t => t.src)), new Set(expected.map(b => b.src)));
  assert.equal(new Set(teams.map(t => [...t.chars].sort().join())).size, teams.length);
  assert.equal(new Set(imported.map(t => t.src)).size, imported.length);
  assert.ok(teams.some(t => t.origin === "yshelper"));
  assert.ok(db.query({...any, kqmArt:true}).every(t => t.kqmArt));
  assert.ok(db.query({...any, source:"real"}).every(t => t.origin !== "yshelper"));
  assert.ok(db.query({...any, completeStats:true, completeBuilds:true}).every(t => !t.incomplete && t.hasArtifactStats));
  assert.ok(db.query({}).every(t => t.build.every(m => !m.fiveStar || m.freeWeapon)));
  const originals = new Map(index.teams.flatMap(t => t.builds.map((b,i) => [b.src, {
    chars: t.chars.map(id => index.dict.chars[id]), members: b.members, offset:t.offset+i,
  }])));
  for (const kind of ["weapons","sets"]) {
    for (const lang of ["en","ru"]) {
      const dict = (await read("data/names."+lang+".json"))[kind];
      for (const key of index.dict[kind]) {
        assert.ok(dict[key], key);
        assert.ok(existsSync(new URL(kind+"/"+key+".png", root)), key);
      }
    }
  }
  assert.ok(requests.every(path => !path.includes("details/")));
  const shards = new Map();
  for (const t of teams) {
    const variants = db.teamBuilds(t.teamIndex);
    assert.equal(variants[0].src, t.src);
    assert.equal(variants.length, t.buildCount);
    assert.equal(new Set(t.chars).size, 4);
    assert.ok(t.chars.every(key => names[key]));
    for (const v of variants) {
      if (v.origin !== "yshelper") continue;
      const src = originals.get(v.src);
      for (const m of v.build) {
        const original = src.members[src.chars.indexOf(m.char)];
        assert.equal(m.weapon, index.dict.weapons[original.weapon]);
        assert.equal(m.cons, original.cons);
        assert.equal(m.refine, original.refine);
      }
      assert.match(v.src,/^\d+$/);
      assert.equal(v.incomplete, !db.hasCompleteEquipment(v.build));
      assert.ok(v.build.every(m => m.refine>=1 && m.refine<=5 && m.cons>=0 && m.cons<=6));
      const stats = await db.loadDetails(v.teamIndex, v.buildIndex);
      assert.equal(stats.length,4);
      const n = Math.floor(src.offset/index.shardSize);
      if (!shards.has(n)) shards.set(n, await read("data/yshelper/details/"+n+".json"));
      const raw = shards.get(n)[src.offset % index.shardSize].members;
      stats.forEach((m, i) => assert.deepEqual(m.panel, raw[src.chars.indexOf(v.chars[i])].panel));
      assert.equal(v.hasArtifactStats, stats.every(m => m.main.length===3 && m.subs.some(s => s.value>0)));
      for (const m of stats) {
        assert.equal(m.panel.length,7);
        assert.equal(m.profile.length,5);
        assert.equal(m.mainValues.length,m.main.length);
        for (const s of m.subs) {
          const value = m.pieces.flatMap(p => p.subs).filter(([stat]) => stat === s.stat).reduce((sum, [,v]) => sum+v,0);
          assert.ok(Math.abs(value-(s.value || 0)) < 0.0001);
        }
      }
    }
  }
  const examples = await read("data/yshelper/examples.json");
  for (const [mode,season] of Object.entries(examples.start)) {
    const ranked = await db.builderExamples(mode,0,season);
    assert.ok(ranked[0].uses > 0);
    assert.equal(new Set(ranked.map(t => [...t.members].sort().join())).size,ranked.length);
    assert.ok(ranked.every(t => t.example && !t.build && !t.dps && new Set(t.members).size === 4 && t.members.every(k=>names[k])));
    assert.ok((await db.builderExamples(mode,0,"later")).every(t => !t.uses));
  }
});
