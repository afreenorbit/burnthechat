# Public data additions

`player_ages.csv` contains 2024/25 Premier League ages matched by player name.
`nwsl_players.csv` contains 2024 NWSL player summaries. Both are derived from
the [ISAR data package](https://github.com/rtelmore/ISAR), distributed under
the MIT license. The original package credits Ryan Elmore (2020).

The app keeps leagues and seasons separate. Some Premier League names could
not be matched confidently and have no age filter value. The NWSL dataset has
different available metrics and has no trained similarity embeddings here.

`women_english_matches.csv` is a compact extract of the latest recorded
Women's Super League and Women's Championship seasons in the
[English Women's Football Database](https://github.com/probjects/ewf-database).
It is derived from `ewf_matches.csv` and is licensed **CC BY-SA 4.0** under
the same terms as the source. Credit: The English Women's Football Database.
`women_english_release.json` records the season, latest match date, and date
the extract was checked. The app derives a results table using three points
for a win and one for a draw; official point deductions are not represented.
This is team-level historical coverage, separate from NWSL player summaries.
Run `python scripts/refresh_women_data.py` to review a newer source extract.

`championship_current.csv`, `championship_matches.csv`, and
`championship_release.json` are compact extracts from
[11footy](https://github.com/fm-devlab/11footy-dataset), licensed
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Credit:
**11footy**. This dataset is for non-commercial use. The refresh script
downloads the latest release and rewrites these extracts. Its release timestamp
is shown in the app. The **Check latest public release** button reads newer
source data in memory for the active session, with a one-hour cache; it does
not automatically commit or deploy new data. The data is not a real-time feed. Championship scouting
rates use this dataset's season totals and are kept separate from the Premier
League similarity models. Match rows are included only to show recent results.

MIT license notice for ISAR data: Copyright (c) 2020 Ryan Elmore. Permission
is hereby granted, free of charge, to any person obtaining a copy of this
software and associated documentation files (the "Software"), to deal in the
Software without restriction, including without limitation the rights to use,
copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions: The above copyright notice and this
permission notice shall be included in all copies or substantial portions of
the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO
EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES
OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE,
ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
