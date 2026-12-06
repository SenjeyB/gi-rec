# GI-Rec

Genshin Impact Recommendations service.

- Teams come from the KQM sim database: https://db.kqm.gg/database
- Additional simulation builds are archived in `tools/community_sims.json`. They retain equipment, constellations, artifact stats and separate simulation bonuses, without temporary share links. Daily database rebuilds retain this snapshot.
- To import workbooks: `python tools/import_community_sims.py teams.xlsx more-teams.xlsx`. Unique simulation links are read from all worksheets; `--sheet NAME` selects specific worksheets. Imports merge into the existing snapshot and ignore teams with fewer than four characters. Source workbooks and raw downloads stay outside the repository.
- Notes such as `Валерий C2 190.1к` create constellation variants with the stated DPS and the base simulation's equipment and artifact stats. `--reviewed` imports reviewed equipment without an assumed flag; artifact compliance is still checked separately.
- `--skip-unavailable` skips expired or broken share URLs. `--supplement FILE` accepts explicitly marked reconstructed builds; their equipment assumptions remain visible in team details.
- Imported weapon stand-ins are audited against the original config, simulator revision and weapon effects. Displayed equipment uses the intended weapon and refinement; the original proxy and numerical adjustments remain archived. Unexplained extra stats exclude a build from KQMS artifacts, including during daily rebuilds.
- Reconstructed equipment and inferred weapon replacements carry an `assumed` flag. Advanced filters can hide these builds and Boss Runs independently. Character pages and their expanded variants exclude both assumed builds and Boss Runs. Equipment assumptions do not override the constellation requirements for full KQMS compliance.
- Real Stygian Onslaught clears and training dummy runs come from https://www.stygian.moe (a one-time export, used with the authors' permission; `tools/stygian_snapshot.json`). A clear's DPS is an estimate: boss HP / clear time, shown as ~DPS. Clears made with third-party tools, cheese strategies and teams of fewer than 4 characters are skipped; 4★ characters count as C6
- Selected confirmed green runs from https://www.mhydps.cn/ are recorded in `tools/mhydps_snapshot.json`. This includes the equipment identified in the author's video description or linked public showcase. Runs flagged as assumed have incomplete or undated equipment evidence.
- Constellations are filters: by default 5★ at C0, 4★ at C6; your inventory or the "Any" setting can raise them
- Builds are checked against KQM Standards (constellations and artifacts)
- Free Exaiphanes Blade keeps its 5★ rarity, but is allowed in the default weapon filter and the KQMS equipment check. "Only mine" still checks its copies and refinement.
- Current Spiral Abyss and Stygian Onslaught enemies come from the Genshin Impact wiki: https://genshin-impact.fandom.com
- Stygian Onslaught difficulty details (boss forms, mechanics, rules) come from the game data mirror: https://github.com/DimbreathBot/AnimeGameData

Current link: https://senjeyb.github.io/gi-rec/

Hosted by Github Pages

## Data updates

Data is refreshed by GitHub Actions (`.github/workflows/update-data.yml`):

- on the 1st and 16th of each month at 09:00 UTC — Spiral Abyss (`tools/build_content.py --only abyss`)
- every Wednesday at 12:00 UTC — Stygian Onslaught (`tools/build_content.py --only onslaught`)
- daily at 04:40 UTC — the KQM team database (`tools/build_db.py --icons`)

After that, `tools/build_pages.py` rebuilds static pages for search engines (`en/`, `ru/`: a catalog, a page per character, best teams, the current Abyss and Onslaught) and `sitemap.xml`.

A commit is made only when the data actually changes, followed by an explicit GitHub Pages rebuild.
To run it by hand: Actions → Update data → Run workflow. Select `abyss`, `onslaught`, `teams`, `content` (both game modes), or `all`.
Locally: `python tools/build_content.py`, `python tools/build_db.py --icons` (needs Pillow for icons).

Game catalogs combine EN/RU records by game ID, so a missing English translation does not drop a weapon or character. Imported calculations use the same simulation presentation as database sims.

New characters still need a manual entry in `names.json` and a portrait in `characters/`; the workflow
prints a warning when the sims contain characters it doesn't know.
