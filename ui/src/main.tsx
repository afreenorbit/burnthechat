import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { createLibrary, defineComponent, mergeStatements, Renderer, useTriggerAction, useIsStreaming, type OpenUIError } from '@openuidev/react-lang';
import { z } from 'zod/v4';
import { Comparison, Discovery, Explainer, Radar, Ranking, Tactics, Workspace, type Detail, type Draft } from './legacy';
import { api, post } from './api';
import { KIT, KIT_ALL, KIT_REFS, OpenUITheme, TOOLS, toolProvider } from './openuiKit';

/* ---------- shared state: shortlist + toasts ---------- */

const shortlist = { names: new Set<string>(), loaded: false, listeners: new Set<() => void>() };
const notifyShortlist = () => shortlist.listeners.forEach(listener => listener());
async function loadShortlist() {
  try { const rows = await api<Array<{ name: string }>>('/watchlist'); shortlist.names = new Set(rows.map(row => row.name)); shortlist.loaded = true; notifyShortlist(); } catch { /* offline: leave empty */ }
}
window.addEventListener('halfspace-watchlist-changed', () => { loadShortlist(); });

export function toast(message: string) { window.dispatchEvent(new CustomEvent('halfspace-toast', { detail: message })); }

function useShortlist() {
  const [, force] = useState(0);
  useEffect(() => { const listener = () => force(x => x + 1); shortlist.listeners.add(listener); if (!shortlist.loaded) loadShortlist(); return () => { shortlist.listeners.delete(listener); }; }, []);
  async function toggle(name: string) {
    const had = shortlist.names.has(name);
    try {
      if (had) { await fetch('/api/watchlist/' + encodeURIComponent(name), { method: 'DELETE' }); shortlist.names.delete(name); }
      else { await post('/watchlist', { player: name }); shortlist.names.add(name); }
      notifyShortlist();
      window.dispatchEvent(new CustomEvent('halfspace-shortlist-local'));
      toast(had ? `${name} removed from shortlist` : `★ ${name} added to your shortlist`);
    } catch { toast('Could not update the shortlist'); }
  }
  return { has: (name: string) => shortlist.names.has(name), toggle, count: shortlist.names.size, names: [...shortlist.names] };
}

/* ---------- small building blocks ---------- */

const LABELS: Record<string, string> = { 'Successful Passes': 'Completed passes', 'Progressive Carries': 'Progressive carries' };
const label = (metric: string) => LABELS[metric] || metric;
const tier = (p: number) => p >= 80 ? 'elite' : p >= 60 ? 'good' : p >= 40 ? 'mid' : 'low';
const ordinal = (n: number) => { const s = ['th', 'st', 'nd', 'rd'], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
const POSITION: Record<string, string> = { GKP: 'Goalkeeper', DEF: 'Defender', MID: 'Midfielder', FWD: 'Forward' };
const metricsFor = (detail: Detail) => Object.keys(detail.percentiles).filter(metric => metric !== 'Saves' || detail.position === 'GKP');

function Bar({ metric, per90, percentile, compact }: { metric: string; per90?: number; percentile: number; compact?: boolean }) {
  return <div className={`hs-bar ${compact ? 'compact' : ''}`}>
    <span className="hs-bar-label">{label(metric)}</span>
    <span className="hs-bar-track"><i className={tier(percentile)} style={{ width: `${Math.max(3, percentile)}%` }} /></span>
    <span className="hs-bar-value">{per90 !== undefined && <b>{per90}</b>}<small>{ordinal(percentile)}</small></span>
  </div>;
}

const CLUB_COLORS: Record<string, [string, string]> = {
  'Arsenal': ['#ef0107', '#fff'], 'Aston Villa': ['#670e36', '#95bfe5'], 'Bournemouth': ['#da291c', '#000'], 'Brentford': ['#e30613', '#fff'],
  'Brighton & Hove Albion': ['#0057b8', '#fff'], 'Chelsea': ['#034694', '#fff'], 'Crystal Palace': ['#1b458f', '#c4122e'], 'Everton': ['#003399', '#fff'],
  'Fulham': ['#f5f5f5', '#000'], 'Ipswich Town': ['#3a64a3', '#fff'], 'Leicester City': ['#003090', '#fdbe11'], 'Liverpool': ['#c8102e', '#f6eb61'],
  'Manchester City': ['#6cabdd', '#1c2c5b'], 'Manchester United': ['#da291c', '#fbe122'], 'Newcastle United': ['#241f20', '#fff'],
  'Nottingham Forest': ['#dd0000', '#fff'], 'Southampton': ['#d71920', '#fff'], 'Tottenham Hotspur': ['#132257', '#fff'],
  'West Ham United': ['#7a263a', '#1bb1e7'], 'Wolverhampton Wanderers': ['#fdb913', '#231f20'],
};
const initials = (name: string) => name.split(/\s+/).filter(Boolean).map(part => part[0]).slice(0, 2).join('').toUpperCase();
function Crest({ name, club, size = 40 }: { name: string; club?: string; size?: number }) {
  const [bg, fg] = CLUB_COLORS[club || ''] || ['#2a3d36', '#c6ff4a'];
  return <span className="dg-crest" style={{ width: size, height: size, background: bg, color: fg, fontSize: size * 0.36 }} title={club}>{initials(name)}</span>;
}

function Skeleton({ rows = 3 }: { rows?: number }) {
  return <div className="hs-skeleton">{Array.from({ length: rows }, (_, i) => <span key={i} />)}</div>;
}

function StarButton({ name, short }: { name: string; short?: boolean }) {
  const list = useShortlist();
  const on = list.has(name);
  return <button className={`hs-star ${on ? 'on' : ''}`} aria-pressed={on} onClick={() => list.toggle(name)} title={on ? 'Remove from shortlist' : 'Add to shortlist'}>{short ? `${on ? '★' : '☆'} ${name.split(' ').slice(-1)[0]}` : on ? '★ Shortlisted' : '☆ Shortlist'}</button>;
}

function useAsk() {
  const trigger = useTriggerAction();
  const streaming = useIsStreaming();
  return (question: string) => { if (!streaming) trigger(question, undefined, { type: 'ask', params: { question } }); };
}

function usePlayer(name?: string | null) {
  const streaming = useIsStreaming();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    setDetail(null); setMissing(false);
    if (!name) return;
    let live = true;
    const timer = setTimeout(() => api<Detail>('/players/' + encodeURIComponent(name)).then(d => live && setDetail(d)).catch(() => live && setMissing(true)), streaming ? 350 : 0);
    return () => { live = false; clearTimeout(timer); };
  }, [name]);
  return { detail, missing: missing && !streaming };
}

/* ---------- answer components (what the model composes) ---------- */

const Insight = defineComponent({
  name: 'Insight',
  description: 'A short evidence card: 2-4 one-line points that justify the answer. Every number must come from DATA. tone: positive (a recommendation), caution (risks or trade-offs), neutral (context).',
  props: z.object({ title: z.string(), points: z.array(z.string()), tone: z.enum(['positive', 'caution', 'neutral']).optional() }),
  component: ({ props }) => <section className={`hs-insight ${props.tone || 'neutral'}`}>
    <h3><span>{props.tone === 'caution' ? '!' : props.tone === 'positive' ? '✓' : 'i'}</span>{props.title}</h3>
    <ul>{(props.points || []).map((point, i) => <li key={i}>{point}</li>)}</ul>
  </section>,
});

type Candidate = { name: string; club: string; position: string; age?: number | null; minutes: number; score?: number; model_agreement?: number; evidence?: Array<{ metric: string; per90: number; percentile: number }> };

const Candidates = defineComponent({
  name: 'Candidates',
  description: 'Ranked candidate cards the user can shortlist, compare or open. source "similar" needs player (finds statistical lookalikes across all positions; never pass position for similar). source "ranked" needs position (best performers in that role) and optional maxAge. Pass null for args you skip.',
  props: z.object({ title: z.string(), source: z.enum(['similar', 'ranked']), player: z.string().nullable().optional(), position: z.enum(['GKP', 'DEF', 'MID', 'FWD']).nullable().optional(), maxAge: z.number().nullable().optional() }),
  component: ({ props }) => {
    const ask = useAsk();
    const [rows, setRows] = useState<Candidate[] | null>(null);
    const [details, setDetails] = useState<Record<string, Detail>>({});
    const [error, setError] = useState('');
    const { detail: anchor } = usePlayer(props.source === 'similar' ? props.player : null);
    const streaming = useIsStreaming();
    useEffect(() => {
      setRows(null); setError('');
      let live = true;
      const age = props.maxAge ? String(props.maxAge) : '0';
      const timer = setTimeout(() => {
      if (props.source === 'similar' && props.player) {
        api<{ results: Candidate[] }>(`/players/${encodeURIComponent(props.player)}/similar?` + new URLSearchParams({ min_minutes: '600', max_age: age, limit: '4' }))
          .then(data => live && setRows(data.results)).catch(() => live && setError(`${props.player} is not in the 2024/25 dataset.`));
      } else {
        post<{ results: Candidate[] }>('/rankings', { position: props.position || 'MID', min_minutes: 900, limit: 4, max_age: Number(age) })
          .then(data => live && setRows(data.results)).catch(() => live && setError('Could not rank this position.'));
      }
      }, streaming ? 350 : 0);
      return () => { live = false; clearTimeout(timer); };
    }, [props.source, props.player, props.position, props.maxAge]);
    useEffect(() => {
      if (props.source !== 'similar' || !rows) return;
      rows.forEach(row => api<Detail>('/players/' + encodeURIComponent(row.name)).then(d => setDetails(prev => ({ ...prev, [row.name]: d }))).catch(() => { }));
    }, [rows]);
    const keyMetrics = anchor ? metricsFor(anchor).sort((a, b) => anchor.percentiles[b].percentile - anchor.percentiles[a].percentile).slice(0, 3) : [];
    const subtitle = props.source === 'similar'
      ? `Closest statistical profiles to ${props.player}, agreed by three similarity models.${keyMetrics.length ? ` Bars show ${props.player}'s strongest metrics: ${keyMetrics.map(label).join(', ').toLowerCase()}.` : ''}`
      : `Top ${POSITION[props.position || 'MID']?.toLowerCase() || 'player'}s by weighted per-90 percentile${props.maxAge ? `, aged ${props.maxAge} or under` : ''}. Bars show each player's best metrics.`;
    return <section className="hs-block hs-candidates">
      <div className="hs-block-head"><div><h2>{props.title}</h2><p>{subtitle}</p></div></div>
      {error && !streaming && <div className="hs-empty">{error}</div>}
      {!rows && !error && <Skeleton rows={4} />}
      {rows && !rows.length && <div className="hs-empty">No players match these filters. Try a wider age range.</div>}
      <div className="hs-cards">{rows?.map((row, i) => {
        const other = props.source === 'similar' ? props.player : i === 0 ? rows[1]?.name : rows[0].name;
        const evidence = props.source === 'similar'
          ? keyMetrics.map(metric => ({ metric, per90: details[row.name]?.percentiles[metric]?.per90, percentile: details[row.name]?.percentiles[metric]?.percentile ?? 0 }))
          : (row.evidence || []).slice(0, 3);
        return <article key={row.name} className={`hs-card ${i === 0 ? 'top' : ''}`}>
          <div className="hs-card-head">
            <span className="hs-rank">{i === 0 ? 'Top pick' : `#${i + 1}`}</span>
            <span className="hs-badge">{props.source === 'similar' ? `${row.model_agreement}/3 models agree` : `Score ${row.score}`}</span>
          </div>
          <div className="dg-card-id"><Crest name={row.name} club={row.club} /><div><h3>{row.name}</h3>
          <p className="hs-meta">{row.club} · {POSITION[row.position] || row.position}{row.age ? ` · ${row.age} yrs` : ''} · {row.minutes.toLocaleString()} min</p></div></div>
          <div className="hs-evidence">
            {props.source === 'similar' && !details[row.name] ? <Skeleton rows={3} /> : evidence.map(item => <Bar key={item.metric} compact metric={item.metric} per90={item.per90} percentile={item.percentile} />)}
          </div>
          <div className="hs-actions">
            <StarButton name={row.name} />
            {other && <button onClick={() => ask(`Compare ${row.name} and ${other}`)}>Compare</button>}
            <button onClick={() => ask(`Is ${row.name} a good signing?`)}>Profile</button>
          </div>
        </article>;
      })}</div>
    </section>;
  },
});

const HeadToHead = defineComponent({
  name: 'HeadToHead',
  description: 'Side-by-side comparison of two named players with a per-metric winner, tally and radar. verdict is an optional one-line conclusion grounded in DATA.',
  props: z.object({ first: z.string(), second: z.string(), verdict: z.string().optional() }),
  component: ({ props }) => {
    const ask = useAsk();
    const a = usePlayer(props.first), b = usePlayer(props.second);
    const ready = a.detail && b.detail;
    const metrics = ready ? metricsFor(a.detail!).filter(metric => b.detail!.percentiles[metric] && (metric !== 'Saves' || b.detail!.position === 'GKP')) : [];
    const wins = metrics.reduce((tally, metric) => { const pa = a.detail!.percentiles[metric].percentile, pb = b.detail!.percentiles[metric].percentile; if (pa > pb) tally[0]++; else if (pb > pa) tally[1]++; return tally; }, [0, 0]);
    const leader = wins[0] === wins[1] ? null : wins[0] > wins[1] ? 0 : 1;
    if (a.missing || b.missing) return <section className="hs-block"><div className="hs-empty">{a.missing ? props.first : props.second} is not in the 2024/25 dataset.</div></section>;
    return <section className="hs-block hs-h2h">
      <div className="hs-h2h-top">
        {[a.detail, b.detail].map((detail, i) => <div key={i} className={`hs-h2h-player p${i} ${leader === i ? 'lead' : ''}`}>
          <small>{detail ? `${detail.club} · ${POSITION[detail.position]}${detail.age ? ` · ${detail.age}` : ''}` : '…'}</small>
          <div className="dg-h2h-name">{detail && <Crest name={detail.name} club={detail.club} size={46} />}<h2>{i === 0 ? props.first : props.second}</h2></div>
          <strong>{ready ? wins[i] : '–'}<span> of {metrics.length || '–'} metrics</span></strong>
        </div>)}
      </div>
      {props.verdict && <p className="hs-verdict">{props.verdict}</p>}
      {!ready ? <Skeleton rows={5} /> : <div className="hs-h2h-body">
        <div className="hs-duel">{metrics.map(metric => {
          const pa = a.detail!.percentiles[metric], pb = b.detail!.percentiles[metric];
          return <div key={metric} className="hs-duel-row">
            <span className={`v ${pa.percentile > pb.percentile ? 'win' : ''}`}>{pa.per90}</span>
            <span className="t left"><i style={{ width: `${pa.percentile}%` }} className={pa.percentile >= pb.percentile ? 'win' : ''} /></span>
            <span className="m">{label(metric)}<small>per 90</small></span>
            <span className="t right"><i style={{ width: `${pb.percentile}%` }} className={pb.percentile >= pa.percentile ? 'win' : ''} /></span>
            <span className={`v ${pb.percentile > pa.percentile ? 'win' : ''}`}>{pb.per90}</span>
          </div>;
        })}
          {a.detail!.position !== b.detail!.position && <p className="hs-note">Different positions: each bar is a percentile within that player's own position.</p>}
        </div>
        <Radar details={[a.detail, b.detail]} />
      </div>}
      <div className="hs-actions spread">
        <StarButton short name={props.first} /><StarButton short name={props.second} />
        <button onClick={() => ask(`Find players similar to ${props.first}`)}>Players like {props.first.split(' ').slice(-1)}</button>
        <button onClick={() => ask(`Find players similar to ${props.second}`)}>Players like {props.second.split(' ').slice(-1)}</button>
      </div>
    </section>;
  },
});

const Profile = defineComponent({
  name: 'Profile',
  description: 'Scouting profile of one named player: strengths, watch-outs, every per-90 percentile, lookalikes and a printable report.',
  props: z.object({ player: z.string(), note: z.string().optional() }),
  component: ({ props }) => {
    const ask = useAsk();
    const { detail, missing } = usePlayer(props.player);
    const [alike, setAlike] = useState<Candidate[]>([]);
    useEffect(() => { setAlike([]); api<{ results: Candidate[] }>(`/players/${encodeURIComponent(props.player)}/similar?min_minutes=600&limit=3`).then(d => setAlike(d.results)).catch(() => { }); }, [props.player]);
    if (missing) return <section className="hs-block"><div className="hs-empty">{props.player} is not in the 2024/25 dataset.</div></section>;
    if (!detail) return <section className="hs-block"><Skeleton rows={6} /></section>;
    const metrics = metricsFor(detail).sort((x, y) => detail.percentiles[y].percentile - detail.percentiles[x].percentile);
    const strengths = metrics.filter(m => detail.percentiles[m].percentile >= 75);
    const concerns = metrics.filter(m => detail.percentiles[m].percentile <= 35);
    const s = detail.stats;
    return <section className="hs-block hs-profile">
      <div className="hs-profile-head">
        <div className="dg-profile-id"><Crest name={detail.name} club={detail.club} size={64} /><div><small>{detail.club} · {POSITION[detail.position]}{detail.age ? ` · age ${detail.age}` : ''}</small><h2>{detail.name}</h2>{props.note && <p>{props.note}</p>}</div></div>
        <div className="hs-kpis">{[['Minutes', s.Minutes], ['Goals', s.Goals], ['Assists', s.Assists]].map(([k, v]) => <div key={k as string}><b>{Number(v || 0).toLocaleString()}</b><small>{k}</small></div>)}</div>
      </div>
      <div className="hs-tags">
        {strengths.map(m => <span key={m} className="tag good">▲ {label(m)}</span>)}
        {concerns.map(m => <span key={m} className="tag low">▼ {label(m)}</span>)}
      </div>
      <div className="hs-profile-body">
        <div className="hs-bars">{metrics.map(m => <Bar key={m} metric={m} per90={detail.percentiles[m].per90} percentile={detail.percentiles[m].percentile} />)}
          <p className="hs-note">Percentile among {detail.percentiles[metrics[0]]?.population} {POSITION[detail.position]?.toLowerCase()}s with 450+ minutes.</p></div>
        <div className="hs-alike"><h3>Plays like</h3>{alike.length ? alike.map(row => <button key={row.name} onClick={() => ask(`Compare ${detail.name} and ${row.name}`)}><b>{row.name}</b><small>{row.club} · {row.model_agreement}/3 models</small><span>Compare →</span></button>) : <Skeleton rows={3} />}</div>
      </div>
      <div className="hs-actions spread">
        <StarButton name={detail.name} />
        <button onClick={() => ask(`Find players similar to ${detail.name}`)}>Find similar players</button>
        <a className="hs-link" href={`/reports/${encodeURIComponent(detail.name)}`} target="_blank" rel="noreferrer">Printable report ↗</a>
      </div>
    </section>;
  },
});

const BLOCKS = [Insight, Candidates, HeadToHead, Profile, Ranking, Tactics, Explainer];

/* Hover a generated block to highlight the OpenUI Lang statement that produced it. */
const hover = (id: string | null) => window.dispatchEvent(new CustomEvent('dugout-hover', { detail: id }));
type Node = { typeName?: string; statementId?: string; partial?: boolean };

const Answer = defineComponent({
  name: 'Answer',
  description: 'Root of every answer. headline: the direct answer in one sentence (max 14 words), naming players from DATA. summary: one supporting sentence. blocks: the screens that let the user act. followups: 3 short next questions the user might click.',
  props: z.object({ headline: z.string(), summary: z.string(), blocks: z.array(z.union([Insight.ref, Candidates.ref, HeadToHead.ref, Profile.ref, Ranking.ref, Tactics.ref, Explainer.ref, ...(KIT_REFS as [typeof Insight.ref])])), followups: z.array(z.string()).optional() }),
  component: ({ props, renderNode }) => {
    const ask = useAsk();
    const streaming = useIsStreaming();
    const blocks = props.blocks || [];
    return <div className="hs-answer">
      <div className="hs-headline" onMouseEnter={() => hover('root')} onMouseLeave={() => hover(null)}>
        <span className="dg-tag">&lt;Answer&gt;</span>
        <h1>{props.headline}</h1>{props.summary && <p>{props.summary}</p>}
      </div>
      <div className="hs-blocks">{blocks.map((block, i) => {
        const node = block as Node;
        return <div key={i} className="dg-gen" onMouseEnter={() => hover(node.statementId || null)} onMouseLeave={() => hover(null)}>
          <span className={`dg-tag ${KIT_NAMES.has(node.typeName || '') ? 'kit' : ''}`}>&lt;{node.typeName || 'Component'}&gt;{node.statementId ? <em> {node.statementId}</em> : null}{KIT_NAMES.has(node.typeName || '') && <i>@openuidev/react-ui</i>}</span>
          {renderNode(block)}
        </div>;
      })}</div>
      {streaming && <div className="hs-building"><span className="hs-pulse" /> OpenUI is assembling the screen…</div>}
      {!!props.followups?.length && <div className="hs-followups"><span>Tap to ask next</span>{props.followups.map(question => <button key={question} disabled={streaming} onClick={() => ask(question)}>{question} <b>→</b></button>)}</div>}
    </div>;
  },
});

/* Prompt library advertises only answer components. Render library also knows legacy workspaces saved earlier. */
const answerLibrary = createLibrary({ root: 'Answer', components: [Answer, ...BLOCKS, ...KIT] });
const library = createLibrary({ root: 'Answer', components: [Answer, ...BLOCKS, Workspace, Discovery, Comparison, ...KIT_ALL] });
const KIT_NAMES = new Set(KIT_ALL.map(component => component.name));

const PROMPT_OPTIONS = {
  preamble: 'You are Dugout, a recruitment analyst for a football club. Answer with a decision screen the user can act on, never with prose. The headline must answer the question directly. Use only facts in DATA. You mix two kinds of components: Dugout blocks (Insight, Candidates, HeadToHead, Profile, Ranking, Tactics, Explainer) that fetch their own data, and OpenUI kit components (Card, Tabs, charts, Table, Select) fed by live Query() calls to the tools below.',
  tools: TOOLS,
  toolCalls: true,
  bindings: true,
  additionalRules: [
    'You cannot call tools while writing. DATA below is your sample of the real data; write Query() statements and the app runs them live. Query defaults can be empty, e.g. {rows: []} or {labels: [], first: {percentiles: []}, second: {percentiles: []}}.',
    'root must be Answer(headline, summary, blocks, followups) and must be the FIRST line, then $variables, then Query statements, then blocks. Use 3 or 4 blocks: 1 Insight first (2-3 points citing DATA numbers), the main Dugout block, then ONE live "board": a Card with CardHeader, an optional filter Stack, and a chart or Tabs of charts/Table, all fed by Query().',
    'Filters: declare $variables with string defaults and bind them with Select(name, [SelectItem(value, label), ...], null, null, $var) wrapped in FormControl inside Stack([...], "row"). Every visible filter must appear in its Query args. SelectItem values must be non-empty strings.',
    'Replacement, cover, "players like X": Candidates(title, "similar", "<player>") plus a board from Query("similar_players", {player, maxAge: $age}) with a BarChart of similarity and a Table (name, club, age, agreement). Never pass a position with "similar".',
    'Best players for a role, young talent: Candidates(title, "ranked", null, "<GKP|DEF|MID|FWD>", <maxAge or null>) plus a board from Query("rank_players", {position, maxAge: $age, metric: $metric}) with HorizontalBarChart(q.rows.name, [Series("Score", q.rows.score)]) and a Table. Wingers and attacking midfielders are MID.',
    'Two named players, "X or Y", "compare": HeadToHead("<X>", "<Y>", "<verdict>") plus a board with Tabs: a RadarChart of percentiles and a BarChart of per-90 values from Query("compare_players", {first, second}).',
    'One named player, "is X good", "should we sign X": Profile("<player>") plus a board from Query("similar_players") or Query("player_profile") with a RadarChart of percentiles.',
    'Formation, squad, XI, weak spots: Tactics(title, "<4-3-3|4-2-3-1|3-5-2|4-4-2>", note, "<club from DATA or null>") plus a board from Query("club_squad", {club}) with a PieChart(c.positions, c.minutesByPosition, "donut") and a Table of the squad. Custom priorities: Ranking(title, "<position>").',
    'Every candidate Table gets a shortlist column so the user can act: declare $pick = "" and addPick = Mutation("shortlist_add", {player: $pick}), then Col("Shortlist", @Each(q.rows, "r", Button("★ Add", Action([@Set($pick, r.name), @Run(addPick), @Run(saved)]), "secondary", "normal", "small")), "action") where saved = Query("shortlist", {}, {rows: [], count: 0, positions: [], countByPosition: []}). Optionally show saved.count in a CardHeader or TextContent.',
    'Transfer window, summer/January plan, budget, "what should we sign": Insight with the club\'s priorities from DATA (say fees and budgets are outside the data if money is mentioned), Tactics for the club, then ONE plan Card: Select $need (GKP/DEF/MID/FWD, default the weakest position) and $age filters; Tabs with "Weakest slots" (Table from Query("club_needs", {club})), "My plan" (Table + PieChart(saved.positions, saved.countByPosition, "donut") from Query("shortlist")) and LAST "Scout the pool" (Table from Query("rank_players", {position: $need, maxAge: $age}) with the shortlist column). Use Steps(StepsItem(...)) for a 3-step plan only if it fits.',
    'Tabs follow the stream and stay on the LAST tab written, so put the Table tab first and the main chart tab last.',
    'Tactical concepts: Explainer(title, concept, summary, ["Step|detail", ...]) and optionally Tactics.',
    'Player and club names must be spelled exactly as in DATA. followups: 3 short, specific questions using player names from DATA.',
  ],
  toolExamples: [
    'root = Answer("Destiny Udogie leads the under-21 defenders.", "Ranked by tackles, interceptions, clearances and carries per 90.", [why, list, board], ["Is Destiny Udogie a good signing?", "Compare Destiny Udogie and Dean Huijsen", "Where is Man United\'s 4-3-3 weakest?"])\n$age = "21"\n$metric = "overall"\n$pick = ""\nranked = Query("rank_players", {position: "DEF", maxAge: $age, metric: $metric, limit: 8}, {rows: []})\nsaved = Query("shortlist", {}, {rows: [], count: 0, positions: [], countByPosition: []})\naddPick = Mutation("shortlist_add", {player: $pick})\nwhy = Insight("What stands out", ["Udogie: 3.5 tackles per 90, score 76.7", "Dean Huijsen is 19 and tops the pool for clearances"], "positive")\nlist = Candidates("Defenders aged 21 or under", "ranked", null, "DEF", 21)\nboard = Card([CardHeader("Explore the defender pool", "Change a filter: the chart re-queries live"), filters, chart, tbl])\nfilters = Stack([ageField, metricField], "row", "m")\nageField = FormControl("Max age", Select("age", [SelectItem("19", "Under 19"), SelectItem("21", "Under 21"), SelectItem("23", "Under 23"), SelectItem("0", "Any age")], null, null, $age))\nmetricField = FormControl("Rank by", Select("metric", [SelectItem("overall", "Overall score"), SelectItem("tackles", "Tackles"), SelectItem("interceptions", "Interceptions"), SelectItem("carries", "Progressive carries")], null, null, $metric))\nchart = HorizontalBarChart(ranked.rows.name, [Series("Score", ranked.rows.score)])\ntbl = Table([Col("Player", ranked.rows.name), Col("Club", ranked.rows.club), Col("Age", ranked.rows.age, "number"), Col("Score", ranked.rows.score, "number"), Col("Shortlist", @Each(ranked.rows, "r", Button("★ Add", Action([@Set($pick, r.name), @Run(addPick), @Run(saved)]), "secondary", "normal", "small")), "action")])',
    'root = Answer("Cole Palmer is the long-term build; Salah wins right now.", "Salah leads output per 90, Palmer is ten years younger.", [why, duel, board], ["Players like Cole Palmer", "Is Cole Palmer a good signing?", "Best midfielders aged 23 or under"])\ncmp = Query("compare_players", {first: "Mohamed Salah", second: "Cole Palmer"}, {labels: [], first: {percentiles: [], per90: []}, second: {percentiles: [], per90: []}})\nwhy = Insight("The trade-off", ["Salah: 0.77 goals per 90 (100th percentile)", "Palmer: 22 and already 96th percentile for goals"], "neutral")\nduel = HeadToHead("Mohamed Salah", "Cole Palmer", "Salah for now, Palmer for the next five years")\nboard = Card([CardHeader("Every metric, side by side", "Live from compare_players"), views])\nviews = Tabs([TabItem("bars", "Per 90", [bars]), TabItem("radar", "Percentiles", [radar])])\nradar = RadarChart(cmp.labels, [Series("Mohamed Salah", cmp.first.percentiles), Series("Cole Palmer", cmp.second.percentiles)])\nbars = BarChart(cmp.labels, [Series("Mohamed Salah", cmp.first.per90), Series("Cole Palmer", cmp.second.per90)], "grouped")',
    'root = Answer("Manchester United should spend this window on a goalkeeper and a right-back.", "André Onana (37.8) and Diogo Dalot (41.0) are the weakest starters; fees are outside the data, so targets are ranked on per-90 performance.", [why, pitch, plan], ["Compare André Onana and Mark Flekken", "Is Joël Veltman a good signing?", "Best defenders aged 23 or under"])\n$need = "GKP"\n$age = "0"\n$pick = ""\ngaps = Query("club_needs", {club: "Manchester United", formation: "4-3-3"}, {rows: [], needs: []})\npool = Query("rank_players", {position: $need, maxAge: $age, limit: 8}, {rows: []})\nsaved = Query("shortlist", {}, {rows: [], count: 0, positions: [], countByPosition: []})\naddPick = Mutation("shortlist_add", {player: $pick})\nwhy = Insight("Window priorities", ["GKP: André Onana scores 37.8, the lowest in the XI", "DEF: Diogo Dalot 41.0 and Harry Maguire 44.2", "Fees and wages are not in the data: targets are ranked on performance"], "caution")\npitch = Tactics("Where the XI is weakest", "4-3-3", "Red slots are this window\'s priorities.", "Manchester United")\nplan = Card([CardHeader("Build the window plan", "Pick a need, scout the pool and add targets: the plan updates live"), filters, views])\nfilters = Stack([needField, ageField], "row", "m")\nneedField = FormControl("Need", Select("need", [SelectItem("GKP", "Goalkeeper"), SelectItem("DEF", "Defender"), SelectItem("MID", "Midfielder"), SelectItem("FWD", "Forward")], null, null, $need))\nageField = FormControl("Max age", Select("age", [SelectItem("0", "Any age"), SelectItem("23", "Under 23"), SelectItem("27", "Under 27")], null, null, $age))\nviews = Tabs([TabItem("gaps", "Weakest slots", [gapTable]), TabItem("plan", "My plan", [planChart, planTable]), TabItem("pool", "Scout the pool", [poolTable])])\ngapTable = Table([Col("Slot", gaps.rows.position), Col("Starter", gaps.rows.player), Col("Score", gaps.rows.score, "number"), Col("Alternatives", gaps.rows.alternatives)])\nplanChart = PieChart(saved.positions, saved.countByPosition, "donut")\nplanTable = Table([Col("Target", saved.rows.name), Col("Club", saved.rows.club), Col("Position", saved.rows.position), Col("Age", saved.rows.age, "number")])\npoolTable = Table([Col("Player", pool.rows.name), Col("Club", pool.rows.club), Col("Age", pool.rows.age, "number"), Col("Score", pool.rows.score, "number"), Col("Shortlist", @Each(pool.rows, "r", Button("★ Add", Action([@Set($pick, r.name), @Run(addPick), @Run(saved)]), "secondary", "normal", "small")), "action")])',
  ],
};
const PROMPT = answerLibrary.prompt(PROMPT_OPTIONS);
/* Edit mode: the model returns only changed statements, merged into the current screen with mergeStatements. */
const EDIT_PROMPT = answerLibrary.prompt({ ...PROMPT_OPTIONS, editMode: true });

/* ---------- OpenUI source panel ---------- */

const COMPONENT_NAMES = ['Answer', ...BLOCKS.map(block => block.name)];
const KIT_COMPONENTS = new Set(KIT_ALL.map(component => component.name));
function highlight(line: string) {
  const parts: React.ReactNode[] = [];
  const pattern = /("(?:[^"\\]|\\.)*"?)|\b([A-Z][A-Za-z]+)(?=\()|^(\s*[a-z_][\w]*)(?=\s*=)|\b(null|true|false|\d+(?:\.\d+)?)\b/g;
  let last = 0; let match: RegExpExecArray | null; let key = 0;
  while ((match = pattern.exec(line))) {
    if (match.index > last) parts.push(line.slice(last, match.index));
    const [text, str, comp, id, lit] = match;
    parts.push(<span key={key++} className={str ? 'tk-str' : comp ? (COMPONENT_NAMES.includes(comp) ? 'tk-comp' : KIT_COMPONENTS.has(comp) ? 'tk-kit' : 'tk-fn') : id ? 'tk-id' : lit ? 'tk-lit' : ''}>{text}</span>);
    last = match.index + text.length;
  }
  if (last < line.length) parts.push(line.slice(last));
  return parts;
}

function SourcePanel({ program, streaming, timing, open, onToggle, patched = [], kind = 'new' }: { program: string; streaming: boolean; timing: { start: number; first?: number; end?: number }; open: boolean; onToggle: () => void; patched?: string[]; kind?: Kind }) {
  const [hovered, setHovered] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => { const listener = (e: Event) => setHovered((e as CustomEvent<string | null>).detail); window.addEventListener('dugout-hover', listener); return () => window.removeEventListener('dugout-hover', listener); }, []);
  useEffect(() => { if (!streaming) return; const t = setInterval(() => setNow(Date.now()), 100); return () => clearInterval(t); }, [streaming]);
  useEffect(() => { if (streaming && body.current) body.current.scrollTop = body.current.scrollHeight; }, [program, streaming]);
  useEffect(() => { if (!hovered || !body.current) return; body.current.querySelector('.hot')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }, [hovered]);
  const lines = program.split('\n').filter((line, i, all) => line.trim() || i < all.length - 1);
  const called = [...new Set(program.match(/\b[A-Z][A-Za-z]+(?=\()/g) || [])];
  const used = called.filter(name => COMPONENT_NAMES.includes(name));
  const kit = called.filter(name => KIT_COMPONENTS.has(name));
  const queries = (program.match(/Query\(\s*"([a-z_]+)"/g) || []).length;
  const bindings = new Set(program.match(/\$[a-zA-Z]\w*/g) || []).size;
  const elapsed = (((timing.end || now) - timing.start) / 1000).toFixed(1);
  let owner = '';
  return <aside className={`dg-source ${open ? 'open' : ''}`} aria-label="Generated OpenUI Lang">
    <button className="dg-source-head" onClick={onToggle}>
      <span className={`dg-live ${streaming ? 'on' : ''}`} />
      <span><b>OpenUI Lang</b><small>{streaming ? (kind === 'new' ? `Model is writing the interface… ${elapsed}s` : kind === 'edit' ? `Model is writing a patch… ${elapsed}s` : `Model is repairing the screen… ${elapsed}s`) : patched.length ? `✎ Patched ${patched.length} of ${statementNames(program).length} statements, the rest kept · ${elapsed}s` : `${lines.length} lines → ${used.length + kit.length} components · ${queries} live ${queries === 1 ? 'query' : 'queries'} · ${elapsed}s`}</small></span>
      <i>{open ? '–' : '</>'}</i>
    </button>
    {open && <>
      <div className="dg-source-body" ref={body}>
        {lines.map((line, i) => {
          const declared = line.match(/^\s*(\$?[A-Za-z_]\w*)\s*=(?!=)/); if (declared) owner = declared[1];
          return <div key={i} className={`dg-line ${hovered && owner === hovered ? 'hot' : ''} ${patched.includes(owner) ? 'patched' : ''}`}><span className="dg-ln">{i + 1}</span><code>{highlight(line)}</code></div>;
        })}
        {streaming && <span className="dg-caret" />}
      </div>
      <div className="dg-source-foot">
        <div className="dg-src-group"><b>Dugout blocks</b>{used.map(name => <span key={name}>&lt;{name}&gt;</span>)}</div>
        {!!kit.length && <div className="dg-src-group kit"><b>@openuidev/react-ui</b>{kit.map(name => <span key={name}>&lt;{name}&gt;</span>)}</div>}
        {(queries > 0 || bindings > 0) && <div className="dg-src-group live"><b>Reactive</b>{queries > 0 && <span>Query() × {queries}</span>}{bindings > 0 && <span>$bindings × {bindings}</span>}</div>}
        <p>The model answers in OpenUI Lang. Each line becomes a component; Query() lines fetch live data from Dugout and re-run when a $binding filter changes. Hover a block to see its line.</p></div>
    </>}
  </aside>;
}

/* ---------- the app shell ---------- */

type Kind = 'new' | 'edit' | 'repair';
type Entry = { id: number; question: string; program: string; mode: string; edits: string[]; patched?: string[]; repaired?: number; fixed?: number };
let nextEntry = 1;
const EDIT_CHIPS = ['Only players aged 23 or under', 'Add a radar chart of the top two', 'Add a table with ★ shortlist buttons', 'Remove the insight box'];
const PLAN_QUESTION = "Plan Man United's summer window: we need a keeper and a right-back";
const SUGGESTIONS = [
  { q: 'Saka is out for six weeks. Who could cover?', get: 'Shortlist of lookalikes', comp: 'Candidates> + <BarChart', art: 'cards' },
  { q: 'Best defenders aged 21 or under', get: 'Ranked young talent', comp: 'Candidates> + <Select', art: 'bars' },
  { q: 'Salah or Palmer: who should we build around?', get: 'Head-to-head verdict', comp: 'HeadToHead> + <RadarChart', art: 'versus' },
  { q: "Where is Man United's 4-3-3 weakest?", get: 'Scored squad board', comp: 'Tactics> + <PieChart', art: 'pitch' },
];
const clean = (text: string) => text.replace(/^```[a-z-]*\s*/i, '').replace(/```\s*$/, '');

function MiniArt({ kind }: { kind: string }) {
  if (kind === 'pitch') return <div className="dg-art pitch">{[[3], [3], [4], [1]].map((row, r) => <div key={r}>{Array.from({ length: row[0] }, (_, i) => <i key={i} className={(r === 2 && i === 1) || r === 3 ? 'weak' : ''} />)}</div>)}</div>;
  if (kind === 'versus') return <div className="dg-art versus">{[80, 55, 70, 35].map((v, i) => <div key={i}><i style={{ width: `${v}%` }} /><b /><i style={{ width: `${100 - v}%` }} /></div>)}</div>;
  if (kind === 'bars') return <div className="dg-art bars">{[92, 78, 64, 51].map((v, i) => <div key={i}><span>{i + 1}</span><i style={{ width: `${v}%` }} /></div>)}</div>;
  return <div className="dg-art cards">{[0, 1, 2].map(i => <div key={i} className={i === 0 ? 'top' : ''}><b /><i /><i /></div>)}</div>;
}

function Toasts() {
  const [items, setItems] = useState<Array<{ id: number; text: string }>>([]);
  useEffect(() => {
    const listener = (event: Event) => { const id = Date.now() + Math.random(); setItems(list => [...list.slice(-2), { id, text: (event as CustomEvent<string>).detail }]); setTimeout(() => setItems(list => list.filter(item => item.id !== id)), 2600); };
    window.addEventListener('halfspace-toast', listener); return () => window.removeEventListener('halfspace-toast', listener);
  }, []);
  return <div className="hs-toasts" aria-live="polite">{items.map(item => <div key={item.id} className="hs-toast">{item.text}</div>)}</div>;
}

function ShortlistStrip({ onAsk }: { onAsk: (q: string) => void }) {
  const list = useShortlist();
  if (!list.count) return <div className="hs-strip muted"><b>☆ Your shortlist is empty.</b> Star players in any answer and they will wait here.</div>;
  return <div className="hs-strip"><b>★ Your shortlist · {list.count}</b>{list.names.slice(0, 6).map(name => <button key={name} onClick={() => onAsk(`Is ${name} a good signing?`)}>{name}</button>)}
    <button className="hs-strip-open" onClick={() => window.dispatchEvent(new CustomEvent('halfspace-nav', { detail: 'watchlist' }))}>Open shortlist →</button></div>;
}

const memory: { current: Entry | null; trail: Entry[] } = { current: null, trail: [] };

const statementNames = (text: string) => [...new Set([...text.matchAll(/^\s*(\$?[A-Za-z_]\w*)\s*=/gm)].map(match => match[1]))];
/* Only problems in the generated program are worth a repair; failed data fetches are retried by the runtime. */
const blockingErrors = (errors: OpenUIError[]) => errors.filter(error => error.severity !== 'warning' && (error.source === 'parser' || error.source === 'runtime'));
const describeErrors = (errors: OpenUIError[], hasRoot: boolean) => [
  ...(hasRoot ? [] : ['- root: the program has no valid root = Answer(...) statement.']),
  ...errors.map(error => `- ${error.statementId || '?'}${error.component ? ` (${error.component})` : ''}: ${error.message}${error.hint ? ` Hint: ${error.hint}` : ''}`),
].join('\n');

function App() {
  const [input, setInput] = useState('');
  const [current, setCurrent] = useState<Entry | null>(memory.current);
  const [trail, setTrail] = useState<Entry[]>(memory.trail);
  const [streaming, setStreaming] = useState(false);
  const [kind, setKind] = useState<Kind>('new');
  const [composeKind, setComposeKind] = useState<'edit' | 'new'>('edit');
  const [error, setError] = useState<{ message: string; question: string } | null>(null);
  const [hasRoot, setHasRoot] = useState(true);
  const [issues, setIssues] = useState<OpenUIError[]>([]);
  const [repairList, setRepairList] = useState<OpenUIError[]>([]);
  const [timing, setTiming] = useState<{ start: number; first?: number; end?: number }>({ start: Date.now(), end: Date.now() });
  const [sourceOpen, setSourceOpen] = useState(() => window.innerWidth >= 1100);
  const abort = useRef<AbortController | null>(null);
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => { if (!streaming) { memory.current = current; memory.trail = trail; } });

  useEffect(() => {
    const listener = (event: Event) => {
      const saved = (event as CustomEvent).detail;
      (window as Window & { halfspaceDraft?: Draft }).halfspaceDraft = saved.interactive || {};
      setTrail([]); setError(null); setIssues([]);
      setCurrent({ id: nextEntry++, question: saved.objective || 'Saved screen', program: saved.program || '', mode: saved.mode || 'saved', edits: [] });
    };
    window.addEventListener('halfspace-open-generated', listener);
    const host = window as Window & { halfspacePendingGenerated?: { objective?: string; program?: string; mode?: string; interactive?: Draft } };
    if (host.halfspacePendingGenerated) { listener(new CustomEvent('halfspace-open-generated', { detail: host.halfspacePendingGenerated })); delete host.halfspacePendingGenerated; }
    return () => window.removeEventListener('halfspace-open-generated', listener);
  }, []);

  useEffect(() => {
    const host = window as Window & { dugoutPendingAsk?: string };
    if (host.dugoutPendingAsk) { const question = host.dugoutPendingAsk; delete host.dugoutPendingAsk; setTimeout(() => run(question, 'new'), 0); }
  });

  /* One streaming call for all three kinds: new screens replace, edits and repairs arrive as patches merged into the current program. */
  async function run(raw: string, mode: Kind, problems = '', problemCount = 0) {
    const question = raw.trim();
    if (!question || streaming) return;
    const base = current;
    if (mode !== 'new' && !base?.program) mode = 'new';
    abort.current?.abort();
    const controller = new AbortController(); abort.current = controller;
    const start = Date.now();
    setError(null); setInput(''); setStreaming(true); setKind(mode); setTiming({ start }); setIssues([]);
    let entry: Entry;
    if (mode === 'new') {
      if (base?.program) setTrail(list => [...list, base].slice(-6));
      (window as Window & { halfspaceDraft?: Draft }).halfspaceDraft = {};
      entry = { id: nextEntry++, question, program: '', mode: 'gateway', edits: [] };
      setHasRoot(false); setComposeKind('edit');
      top.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else if (mode === 'edit') {
      setTrail(list => [...list, base!].slice(-6));
      entry = { ...base!, edits: [...base!.edits, question], patched: [] };
    } else {
      entry = { ...base!, patched: [], repaired: (base!.repaired || 0) + 1, fixed: (base!.fixed || 0) + problemCount };
    }
    setCurrent(entry);
    const objective = mode === 'new' ? question : `${base!.question}${base!.edits.length ? ' (' + base!.edits.join('; ') + ')' : ''} → ${mode === 'edit' ? question : 'repair'}`.slice(-500);
    try {
      const response = await fetch('/api/generate/stream', { method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify({ objective, prompt: mode === 'new' ? PROMPT : EDIT_PROMPT, mode, current: mode === 'new' ? '' : base!.program, errors: problems }) });
      if (!response.ok || !response.body) { const data = await response.json().catch(() => ({})); throw new Error(data.detail || 'The model could not build this screen.'); }
      const served = response.headers.get('X-Dugout-Mode') || 'gateway';
      const patching = mode !== 'new' && served !== 'local';
      const reader = response.body.getReader(); const decoder = new TextDecoder(); let text = '';
      const show = () => {
        const patch = clean(text);
        const program = patching ? mergeStatements(base!.program, patch) : patch;
        entry = { ...entry, program, mode: served, patched: patching ? statementNames(patch) : [] };
        setCurrent(entry);
      };
      for (; ;) {
        const { done, value } = await reader.read(); if (done) break;
        if (!text) setTiming(t => ({ ...t, first: Date.now() }));
        text += decoder.decode(value, { stream: true }); show();
      }
      (window as Window & { halfspaceLastProgram?: string }).halfspaceLastProgram = entry.program;
      setTiming(t => ({ ...t, end: Date.now() }));
      if (!text.trim()) throw new Error('The model returned an empty answer.');
      if (mode === 'edit') toast(`✎ Screen updated: ${entry.patched?.length || 0} statement${entry.patched?.length === 1 ? '' : 's'} patched`);
    } catch (e) {
      if ((e as Error).name === 'AbortError') return;
      if (mode === 'new') setCurrent(null); else setCurrent(base);
      setError({ message: e instanceof Error ? e.message : 'Something went wrong', question });
    } finally { if (abort.current === controller) setStreaming(false); }
  }
  const ask = (question: string) => run(question, 'new');

  /* Self-repair: when OpenUI reports problems in the finished program, send them back to the model as a patch request (twice at most). */
  const blocking = blockingErrors(issues);
  const broken = !!current?.program && !streaming && (blocking.length > 0 || !hasRoot);
  const canRepair = broken && (current?.repaired || 0) < 2;
  useEffect(() => {
    if (!canRepair || !current) return;
    const problems = describeErrors(blocking, hasRoot);
    const count = blocking.length + (hasRoot ? 0 : 1);
    const timer = setTimeout(() => { setRepairList(blocking); run(current.question, 'repair', problems, count); }, 1200);
    return () => clearTimeout(timer);
  }, [canRepair, current?.program, blocking.length, hasRoot]);
  const repairedOk = !!current?.fixed && !streaming && !broken;
  const announced = useRef(0);
  useEffect(() => { if (repairedOk && current && announced.current !== current.id + (current.repaired || 0)) { announced.current = current.id + (current.repaired || 0); toast(`🛠 Dugout repaired ${current.fixed} issue${current.fixed === 1 ? '' : 's'} in the generated screen`); } }, [repairedOk]);

  function back(index: number) {
    if (streaming) return;
    const entry = trail[index];
    setTrail(trail.slice(0, index)); setCurrent(entry); setError(null); setIssues([]);
    (window as Window & { halfspaceDraft?: Draft }).halfspaceDraft = {};
  }

  function reset() { abort.current?.abort(); setStreaming(false); setCurrent(null); setTrail([]); setError(null); setIssues([]); }

  async function save() {
    if (!current?.program) return;
    try {
      await post('/workspaces', { title: current.question.slice(0, 100), kind: 'generated', state: { objective: current.question, program: current.program, mode: current.mode, interactive: (window as Window & { halfspaceDraft?: Draft }).halfspaceDraft || {} } });
      window.dispatchEvent(new Event('halfspace-workspaces-changed'));
      toast('✓ Screen saved. Find it under Saved screens');
    } catch { toast('Could not save this screen'); }
  }

  const onAction = (event: { type?: string; params?: Record<string, unknown>; humanFriendlyMessage?: string }) => {
    const question = String(event.params?.question || event.humanFriendlyMessage || '');
    if (question) ask(question);
  };

  const answering = !!current;
  const editing = answering && composeKind === 'edit' && !!current?.program;
  const composer = (big: boolean) => <div className={`dg-composer-wrap ${editing ? 'editing' : ''}`}>
    <form className={`hs-composer ${big ? 'big' : ''}`} onSubmit={e => { e.preventDefault(); run(input, editing ? 'edit' : 'new'); }}>
      {answering && current?.program ? <div className="dg-mode" role="tablist" aria-label="What should your message do?">
        <button type="button" role="tab" aria-selected={editing} className={editing ? 'on' : ''} onClick={() => setComposeKind('edit')}>✎ Edit this screen</button>
        <button type="button" role="tab" aria-selected={!editing} className={!editing ? 'on' : ''} onClick={() => setComposeKind('new')}>＋ New question</button>
      </div> : <span className="hs-composer-icon">✦</span>}
      <input aria-label={editing ? 'Describe a change to this screen' : 'Ask a scouting question'} value={input} onChange={e => setInput(e.target.value)}
        placeholder={big ? 'e.g. Who could replace Bruno Fernandes?' : editing ? 'Change this screen: "only under 23s", "add Martin Ødegaard", "show a table instead"…' : 'Ask a new question…'} />
      <button className="hs-send" disabled={streaming || !input.trim()}>{streaming ? (kind === 'edit' ? 'Patching…' : kind === 'repair' ? 'Repairing…' : 'Building…') : big ? 'Build my screen →' : editing ? 'Update screen ✎' : 'Ask →'}</button>
    </form>
    {editing && !streaming && <div className="dg-edit-chips"><span>Edit in place</span>{EDIT_CHIPS.map(chip => <button key={chip} onClick={() => run(chip, 'edit')}>{chip}</button>)}</div>}
  </div>;

  if (!current && !error) return <div className="hs-app" ref={top}>
    <Toasts />
    <div className="hs-home">
      <div className="dg-hero">
        <div className="hs-eyebrow"><span className="dg-live on" /> AI recruitment analyst</div>
        <h1>Ask a football question.<br /><em>Get a screen you can use.</em></h1>
        <p className="hs-lede">Dugout doesn't reply with paragraphs. It builds the interface for your question (a shortlist, a head-to-head, a squad board) from real 2024/25 Premier League data. Then you edit the screen by talking to it.</p>
        {composer(true)}
      </div>
      <ol className="dg-steps">
        <li><span>1</span><b>Ask</b><small>Type a question or tap an example below</small></li>
        <li><span>2</span><b>OpenUI builds the screen</b><small>The model writes OpenUI Lang; live components render it</small></li>
        <li><span>3</span><b>Act and edit</b><small>Shortlist, filter, compare, or say what to change and only that part is rewritten</small></li>
      </ol>
      <button className="dg-feature" onClick={() => ask(PLAN_QUESTION)}>
        <span className="dg-feature-tag">Window planner</span>
        <b>{PLAN_QUESTION}</b>
        <small>Finds the weakest slots in the XI, scouts each need live and builds your target list with one-tap <em>Mutation()</em> buttons →</small>
      </button>
      <div className="dg-section-label">Try one: each builds a different screen</div>
      <div className="hs-suggestions">{SUGGESTIONS.map(item => <button key={item.q} onClick={() => ask(item.q)}>
        <MiniArt kind={item.art} />
        <span className="dg-sugg-text"><b>{item.q}</b><small><em>&lt;{item.comp}&gt;</em> {item.get} →</small></span>
      </button>)}</div>
      <ShortlistStrip onAsk={ask} />
    </div>
  </div>;

  const repairing = streaming && kind === 'repair';
  return <div className="hs-app wide" ref={top}>
    <Toasts />
    <div className="hs-topbar">
      <button className="hs-ghost" onClick={reset}>← New question</button>
      <nav className="hs-trail" aria-label="Previous answers">{trail.map((entry, i) => <button key={i} onClick={() => back(i)} title={entry.question}>{entry.edits.length ? `✎ ${entry.edits[entry.edits.length - 1]}` : entry.question}</button>)}
        {current && <span aria-current="page">{current.question}{current.edits.map((edit, i) => <em key={i}> ✎ {edit}</em>)}</span>}</nav>
      {repairedOk && <span className="dg-repaired" title="OpenUI reported problems in the generated program; Dugout sent them back to the model and merged the fix.">🛠 Self-repaired {current!.fixed}</span>}
      {current?.program && !streaming && <button className="hs-ghost" onClick={save}>☆ Save screen</button>}
      {current?.program && !sourceOpen && <button className="hs-ghost dg-code-btn" onClick={() => setSourceOpen(true)}>&lt;/&gt; OpenUI source</button>}
    </div>
    {composer(false)}
    <div className={`dg-stage ${sourceOpen && current?.program ? 'with-source' : ''}`}>
      <div className="dg-main">
        {error && <div className="hs-error"><b>{current ? 'That change did not go through.' : 'No screen this time.'}</b><p>{error.message}</p><button className="hs-send" onClick={() => run(error.question, current ? 'edit' : 'new')}>Try again</button></div>}
        {(repairing || (canRepair && !streaming)) && (() => { const shown = repairing ? repairList : blocking; const count = repairing ? Math.max(shown.length, 1) : shown.length + (hasRoot ? 0 : 1); return <div className="dg-repair"><span className="hs-pulse" /><div><b>OpenUI flagged {count} problem{count === 1 ? '' : 's'} in the generated screen.</b><p>{repairing ? 'The model is writing a patch for just those statements…' : 'Sending the structured errors back to the model to fix…'}</p>
          <ul>{shown.slice(0, 3).map((item, i) => <li key={i}><code>{item.statementId || 'root'}</code> {item.message.split(/ — | Available components/)[0]}</li>)}</ul></div></div>; })()}
        {current && (!current.program || (streaming && kind === 'new' && !hasRoot)) && <div className="hs-answer"><div className="hs-headline"><span className="dg-tag">&lt;Answer&gt; waiting for the model…</span><h1 className="hs-ghost-text">{current.question}</h1></div><Skeleton rows={4} /></div>}
        {current?.program && <OpenUITheme><div className={`dg-openui ${streaming && kind !== 'new' ? 'patching' : ''}`}><Renderer key={current.id} response={current.program} library={library} isStreaming={streaming} onAction={onAction as never} toolProvider={toolProvider}
          onParseResult={result => setHasRoot(Boolean(result?.root))} onError={errors => setIssues(errors)} /></div></OpenUITheme>}
        {current?.program && broken && !canRepair && <div className="hs-error"><b>The model's screen could not be drawn, even after two automatic repairs.</b><button className="hs-send" onClick={() => run(current.question, 'new')}>Build it again</button></div>}
        {current?.mode === 'local' && !streaming && <p className="hs-mode">Offline mode: no model key configured, showing a rule-based screen.</p>}
      </div>
      {current?.program && sourceOpen && <SourcePanel program={current.program} streaming={streaming} timing={timing} open={sourceOpen} onToggle={() => setSourceOpen(false)} patched={current.patched} kind={kind} />}
    </div>
  </div>;
}

let mounted: Element | null = null;
function mount() { const element = document.getElementById('generated-root'); if (element && element !== mounted) { mounted = element; createRoot(element).render(<App />); } }
window.addEventListener('halfspace-build', mount);
mount();
