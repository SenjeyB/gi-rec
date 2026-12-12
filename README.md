# GI-Rec

Genshin Impact Recommendations service.

- Teams come from the KQM sim database: https://db.kqm.gg/database
- The database builder drops known multi-target results before averaging DPS or choosing a variant. KQM requests specify one target. Workbook imports skip multi-target calculations and their constellation variants. Some sources, including the YSHelper rankings, omit the number of targets. DPS alone cannot establish that count.
- Additional simulation builds are archived in `tools/community_sims.json`. They retain equipment, constellations, artifact stats and separate simulation bonuses, without temporary share links. Daily database rebuilds retain this snapshot.
- To import workbooks: `python tools/import_community_sims.py teams.xlsx more-teams.xlsx`. Unique simulation links are read from all worksheets; `--sheet NAME` selects specific worksheets. Imports merge into the existing snapshot and ignore teams with fewer than four characters. Source workbooks and raw downloads stay outside the repository.
- Notes such as `Валерий C2 190.1к` create constellation variants with the stated DPS and the base simulation's equipment and artifact stats. `--reviewed` records an equipment review in the source snapshot. Artifact compliance is checked separately.
- `--skip-unavailable` skips expired or broken share URLs. `--supplement FILE` accepts explicitly marked reconstructed builds.
- Imported weapon stand-ins are audited against the original config, simulator revision and weapon effects. Displayed equipment uses the intended weapon and refinement; the original proxy and numerical adjustments remain archived. Unexplained extra stats exclude a build from KQMS artifacts, including during daily rebuilds.
- A build is marked "Incomplete" if any member lacks a weapon or an artifact set. Character pages and Best Teams pages exclude incomplete builds and Boss Runs, including expanded variants. The separate artifact stats filter requires three main stats and a substat breakdown for all four members. Totals alone do not qualify.
- Real Stygian Onslaught clears and training dummy runs come from https://www.stygian.moe (a one-time export, used with the authors' permission; `tools/stygian_snapshot.json`). A clear's DPS is an estimate: boss HP / clear time, shown as ~DPS. Clears made with third-party tools, cheese strategies and teams of fewer than 4 characters are skipped; 4★ characters count as C6
- Selected confirmed green runs from https://www.mhydps.cn/ are recorded in `tools/mhydps_snapshot.json`. This includes the equipment identified in the author's video description or linked public showcase. The source snapshot retains the original equipment evidence flags.
- Constellations are filters: by default 5★ at C0, 4★ at C6; your inventory or the "Any" setting can raise them
- Builds are checked against KQM Standards (constellations and artifacts)
- Free Exaiphanes Blade keeps its 5★ rarity, but is allowed in the default weapon filter and the KQMS equipment check. "Only mine" still checks its copies and refinement.
- Current Spiral Abyss and Stygian Onslaught enemies come from the Genshin Impact wiki: https://genshin-impact.fandom.com
- Stygian Onslaught difficulty details (boss forms, mechanics, rules) come from the game data mirror: https://github.com/DimbreathBot/AnimeGameData

Current link: https://senjeyb.github.io/gi-rec/

Hosted by Github Pages

## Data updates

The [YSHelper calculator](https://www.yshelper.com/#/pages/team_rank/team_rank) snapshot in `tools/yshelper_snapshot.json` is merged by composition into the main database at each rebuild. Detailed stats load on demand from `data/yshelper/details/`. Builds retain their public calculation IDs, constellations, equipment and refinements. The detail files contain levels, talents, stats and individual artifacts. The snapshot does not contain player identifiers. The import checked equipment, stat ranges and unusually high DPS for the team cost. These checks cannot verify player rotations. The same equipment, inventory and KQMS rules apply to these builds. Upgrade comparisons require a baseline from the same calculator.

The team builder also uses composition examples from the [Spiral Abyss](https://www.yshelper.com/#/pages/rank/rank) and [Stygian Onslaught](https://www.yshelper.com/#/pages/rank2/rank2) rankings. Examples carry no DPS. Ranked uses refer to the current half or battlefield while the season matches the snapshot. Difficulty VI counts are already included in V–VI. The daily KQM update leaves both YSHelper snapshots intact.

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
