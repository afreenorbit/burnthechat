/* OpenUI's own component library (@openuidev/react-ui) and live data tools for Query(). */
import React from 'react';
import { openuiLibrary } from '@openuidev/react-ui/genui-lib';
import { ThemeProvider } from '@openuidev/react-ui';
import type { ToolSpec } from '@openuidev/react-lang';
import '@openuidev/react-ui/components.css';
import { api, post } from './api';

/* Components from react-ui the model may compose next to Dugout's own blocks. */
const KIT_NAMES = [
  'Card', 'CardHeader', 'InlineHeader', 'TextContent', 'Callout', 'Separator',
  'Tabs', 'TabItem', 'Stack',
  'Table', 'Col', 'Tag', 'TagBlock',
  'BarChart', 'HorizontalBarChart', 'RadarChart', 'LineChart', 'Series', 'PieChart', 'RadialChart', 'ScatterChart', 'ScatterSeries', 'Point',
  'OverviewCardBlock', 'OverviewCardItem', 'IconText', 'Icon', 'MetricIndicatorInline',
  'FormControl', 'Select', 'SelectItem', 'Slider',
  'Button', 'Buttons',
];
const all = openuiLibrary.components as Record<string, typeof openuiLibrary.components[string]>;
export const KIT = KIT_NAMES.map(name => all[name]).filter(Boolean);
export const KIT_REFS = ['Card', 'Tabs', 'Table', 'BarChart', 'HorizontalBarChart', 'RadarChart', 'PieChart', 'RadialChart', 'ScatterChart', 'OverviewCardBlock', 'Callout', 'Stack']
  .map(name => (all[name] as unknown as { ref: unknown }).ref);
/* Everything react-ui knows, so older or unexpected programs still render. */
export const KIT_ALL = Object.values(all);

/* ---------- live data tools: Query("tool", {...}) resolves against Dugout's API ---------- */

const one = (value: unknown) => Array.isArray(value) ? value[0] : value;
const num = (value: unknown, fallback = 0) => { const n = Number(one(value)); return Number.isFinite(n) ? n : fallback; };
const str = (value: unknown, fallback = '') => { const v = one(value); return v === null || v === undefined || v === '' ? fallback : String(v); };
const METRIC_KEYS: Record<string, string> = { goals: 'Goals', assists: 'Assists', carries: 'Progressive Carries', 'progressive carries': 'Progressive Carries', passes: 'Successful Passes', 'completed passes': 'Successful Passes', tackles: 'Tackles', interceptions: 'Interceptions', clearances: 'Clearances', saves: 'Saves' };
const LABEL: Record<string, string> = { 'Progressive Carries': 'Carries', 'Successful Passes': 'Passes' };

type Percentiles = Record<string, { percentile: number; per90: number }>;
type PlayerDetail = { name: string; club: string; position: string; age?: number; stats: Record<string, number>; percentiles: Percentiles };
const player = (name: string) => api<PlayerDetail>('/players/' + encodeURIComponent(name));
const metricsOf = (detail: PlayerDetail) => Object.entries(detail.percentiles).filter(([key]) => key !== 'Saves' || detail.position === 'GKP');

export const toolProvider: Record<string, (args: Record<string, unknown>) => Promise<unknown>> = {
  async rank_players(args) {
    const position = str(args.position, 'MID').toUpperCase();
    const metric = METRIC_KEYS[str(args.metric).toLowerCase()];
    const body = { position, max_age: num(args.maxAge), limit: Math.min(num(args.limit, 8) || 8, 15), ...(metric ? { weights: { [metric]: 1 } } : {}) };
    const data = await post<{ results: Array<{ name: string; club: string; age?: number; minutes: number; score: number; evidence: Array<{ metric: string; per90: number }> }> }>('/rankings', body);
    return { rows: data.results.map(r => ({ name: r.name, club: r.club, age: r.age ?? null, minutes: r.minutes, score: r.score, strength: r.evidence[0]?.metric || '', per90: r.evidence[0]?.per90 ?? 0 })) };
  },
  async player_profile(args) {
    const detail = await player(str(args.player));
    const metrics = metricsOf(detail);
    return { name: detail.name, club: detail.club, position: detail.position, age: detail.age ?? null, minutes: detail.stats.Minutes || 0, goals: detail.stats.Goals || 0, assists: detail.stats.Assists || 0,
      labels: metrics.map(([key]) => LABEL[key] || key), percentiles: metrics.map(([, v]) => v.percentile), per90: metrics.map(([, v]) => v.per90) };
  },
  async compare_players(args) {
    const [a, b] = await Promise.all([player(str(args.first)), player(str(args.second))]);
    const keys = metricsOf(a).map(([key]) => key).filter(key => key in b.percentiles && (key !== 'Saves' || b.position === 'GKP'));
    const side = (d: PlayerDetail) => ({ name: d.name, club: d.club, percentiles: keys.map(k => d.percentiles[k].percentile), per90: keys.map(k => d.percentiles[k].per90) });
    return { labels: keys.map(key => LABEL[key] || key), first: side(a), second: side(b) };
  },
  async similar_players(args) {
    const query = new URLSearchParams({ limit: String(Math.min(num(args.limit, 6) || 6, 12)), max_age: String(num(args.maxAge)) });
    const data = await api<{ results: Array<{ name: string; club: string; age?: number; minutes: number; model_agreement: number; model_scores: Record<string, number> }> }>(`/players/${encodeURIComponent(str(args.player))}/similar?${query}`);
    return { rows: data.results.map(r => { const scores = Object.values(r.model_scores); return { name: r.name, club: r.club, age: r.age ?? null, minutes: r.minutes, agreement: r.model_agreement, similarity: Math.round(scores.reduce((s, x) => s + x, 0) / scores.length * 100) }; }) };
  },
  async club_squad(args) {
    const rows = await api<Array<{ name: string; position: string; age?: number; minutes: number; goals: number; assists: number }>>(`/players?club=${encodeURIComponent(str(args.club))}&min_minutes=${num(args.minMinutes, 450)}`);
    rows.sort((a, b) => b.minutes - a.minutes);
    const positions = ['GKP', 'DEF', 'MID', 'FWD'];
    return { rows: rows.map(r => ({ ...r, age: r.age ?? null })), positions, minutesByPosition: positions.map(p => rows.filter(r => r.position === p).reduce((s, r) => s + r.minutes, 0)) };
  },
};

const object = (properties: Record<string, unknown>, required: string[] = []) => ({ type: 'object', properties, required });
export const TOOLS: ToolSpec[] = [
  { name: 'rank_players', description: 'Rank Premier League 2024/25 players at one position by per-90 percentiles. Optional metric ranks by a single stat (goals, assists, carries, passes, tackles, interceptions, clearances, saves). Bind maxAge/position/metric to $variables for live filters.',
    inputSchema: object({ position: { type: 'string', enum: ['GKP', 'DEF', 'MID', 'FWD'] }, maxAge: { type: 'number', description: '0 = any age' }, metric: { type: 'string' }, limit: { type: 'number' } }, ['position']),
    outputSchema: object({ rows: { type: 'array', items: object({ name: { type: 'string' }, club: { type: 'string' }, age: { type: 'number' }, minutes: { type: 'number' }, score: { type: 'number', description: '0-100' }, strength: { type: 'string' }, per90: { type: 'number' } }) } }) },
  { name: 'player_profile', description: 'One player: info plus per-90 percentiles vs same-position players, as parallel arrays ready for charts.',
    inputSchema: object({ player: { type: 'string' } }, ['player']),
    outputSchema: object({ name: { type: 'string' }, club: { type: 'string' }, position: { type: 'string' }, age: { type: 'number' }, minutes: { type: 'number' }, goals: { type: 'number' }, assists: { type: 'number' }, labels: { type: 'array' }, percentiles: { type: 'array' }, per90: { type: 'array' } }) },
  { name: 'compare_players', description: 'Two players on the same metrics, as parallel arrays for RadarChart/BarChart.',
    inputSchema: object({ first: { type: 'string' }, second: { type: 'string' } }, ['first', 'second']),
    outputSchema: object({ labels: { type: 'array' }, first: object({ name: { type: 'string' }, club: { type: 'string' }, percentiles: { type: 'array' }, per90: { type: 'array' } }), second: object({ name: { type: 'string' }, club: { type: 'string' }, percentiles: { type: 'array' }, per90: { type: 'array' } }) }) },
  { name: 'similar_players', description: 'Statistically similar players from three similarity models. agreement = models (0-3) placing them in the top 20; similarity = 0-100.',
    inputSchema: object({ player: { type: 'string' }, maxAge: { type: 'number' }, limit: { type: 'number' } }, ['player']),
    outputSchema: object({ rows: { type: 'array', items: object({ name: { type: 'string' }, club: { type: 'string' }, age: { type: 'number' }, minutes: { type: 'number' }, agreement: { type: 'number' }, similarity: { type: 'number' } }) } }) },
  { name: 'club_squad', description: 'A club\'s players with 450+ minutes, most-used first, plus minutes by position.',
    inputSchema: object({ club: { type: 'string', description: 'Club name as in DATA, e.g. "Manchester United"' } }, ['club']),
    outputSchema: object({ rows: { type: 'array', items: object({ name: { type: 'string' }, position: { type: 'string' }, age: { type: 'number' }, minutes: { type: 'number' }, goals: { type: 'number' }, assists: { type: 'number' } }) }, positions: { type: 'array' }, minutesByPosition: { type: 'array' } }) },
];

/* ---------- matchnight theme for react-ui ---------- */

const lime = '#c6ff4a';
/* react-ui picks series colours middle-out: one series gets the middle entry, two get its neighbours. */
const palette = ['#5ec8ff', lime, lime, '#ff7a59', '#ffc94a'];
const slices = [lime, '#ff7a59', '#5ec8ff', '#ffc94a', '#b98cff', '#3ee0a8'];
const darkTheme = {
  background: '#070d0c', foreground: '#0f1a17', popoverBackground: '#13201c',
  sunkLight: '#ffffff05', sunk: '#ffffff08', sunkDeep: '#00000040',
  elevatedLight: '#ffffff08', elevated: '#ffffff10', elevatedStrong: '#ffffff1c', elevatedIntense: '#ffffff30',
  highlightSubtle: '#c6ff4a08', highlight: '#c6ff4a12', highlightStrong: '#c6ff4a22', highlightIntense: '#c6ff4a38',
  textNeutralPrimary: '#eef5ef', textNeutralSecondary: '#a9b8ae', textNeutralTertiary: '#6f8178', textNeutralLink: lime, textBrand: lime,
  textAccentPrimary: '#071009', interactiveAccentDefault: lime, interactiveAccentHover: '#d6ff7a', interactiveAccentPressed: '#a9e02e', interactiveAccentDisabled: '#c6ff4a55',
  borderDefault: '#ffffff14', borderInteractive: '#ffffff22', borderInteractiveEmphasis: '#ffffff40', borderInteractiveSelected: lime, borderAccent: lime, borderAccentEmphasis: lime, borderAccentSelected: lime,
  defaultChartPalette: palette, barChartPalette: palette, lineChartPalette: palette, areaChartPalette: palette, pieChartPalette: slices, radarChartPalette: palette, radialChartPalette: slices, horizontalBarChartPalette: palette,
  fontBody: 'Inter, system-ui, sans-serif', fontHeading: '"Barlow Condensed", Inter, sans-serif', fontLabel: 'Inter, system-ui, sans-serif', fontCode: '"JetBrains Mono", monospace',
};

export function OpenUITheme({ children }: { children: React.ReactNode }) {
  return <ThemeProvider mode="dark" darkTheme={darkTheme as never}>{children}</ThemeProvider>;
}
