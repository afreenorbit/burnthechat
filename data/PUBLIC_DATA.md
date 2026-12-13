# Public data additions

`player_ages.csv` contains 2024/25 Premier League ages matched by player name.
`nwsl_players.csv` contains 2024 NWSL player summaries. Both are derived from
the [ISAR data package](https://github.com/rtelmore/ISAR), distributed under
the MIT license. The original package credits Ryan Elmore (2020).

The app keeps leagues and seasons separate. Some Premier League names could
not be matched confidently and have no age filter value. The NWSL dataset has
different available metrics and has no trained similarity embeddings here.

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
