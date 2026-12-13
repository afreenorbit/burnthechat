import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { createLibrary, defineComponent, Renderer } from '@openuidev/react-lang';
import { z } from 'zod/v4';

type Player = { name:string; club:string; position:string; minutes:number; goals:number; assists:number };
type Detail = { name:string; club:string; position:string; stats:Record<string,number>; percentiles:Record<string,{percentile:number;per90:number;population:number}> };
type Match = Player & { model_agreement:number; mean_rank:number; model_scores:Record<string,number> };
const api = async <T,>(path:string):Promise<T> => { const response=await fetch('/api'+path); if(!response.ok) throw new Error('Could not load this view'); return response.json(); };
type Draft = { discovery?:{query:string;position:string;selected:string}; comparison?:string[]; tactics?:{formation:string;squad:Record<number,string>}; ranking?:{position:string;minutes:number;weights:Record<string,number>}; explainer?:number };
const draft=():Draft=>(window as Window & {halfspaceDraft?:Draft}).halfspaceDraft||{};
const saveDraft=(part:Partial<Draft>)=>{(window as Window & {halfspaceDraft?:Draft}).halfspaceDraft={...draft(),...part}};
const radarMetrics=['Goals','Assists','Progressive Carries','Successful Passes','Tackles','Interceptions'];
const radarPoint=(index:number,value:number)=>{const angle=-Math.PI/2+index*2*Math.PI/radarMetrics.length;return `${150+Math.cos(angle)*value},${150+Math.sin(angle)*value}`};
function Radar({details}:{details:(Detail|null)[]}){return <div className="radar-wrap"><svg viewBox="0 0 300 300" role="img" aria-label="Within-position percentile comparison">{[25,50,75,100].map(level=><polygon key={level} points={radarMetrics.map((_,i)=>radarPoint(i,level)).join(' ')} fill="none" stroke="#d3ded1" strokeWidth="1"/>)}{radarMetrics.map((metric,i)=><React.Fragment key={metric}><line x1="150" y1="150" x2={radarPoint(i,100).split(',')[0]} y2={radarPoint(i,100).split(',')[1]} stroke="#d3ded1"/><text x={radarPoint(i,125).split(',')[0]} y={radarPoint(i,125).split(',')[1]} textAnchor="middle" fontSize="9" fill="#263528">{metric.replace('Progressive ','Prog. ').replace('Successful ','Completed ')}</text></React.Fragment>)}{details.map((player,i)=>player&&<polygon key={i} points={radarMetrics.map((metric,index)=>radarPoint(index,player.percentiles[metric]?.percentile||0)).join(' ')} fill={i===0?'#a8ee5690':'#ffae8c90'} stroke={i===0?'#397f38':'#bc5b3b'} strokeWidth="2"/>)}</svg><div className="radar-legend"><span><i/> {details[0]?.name||'Player one'}</span><span><i/> {details[1]?.name||'Player two'}</span></div><p>Each spoke shows a per-90 percentile among players in the same position with 450+ minutes.</p></div>}

const Discovery = defineComponent({
  name:'Discovery',
  description:'Interactive player discovery and similarity screen. Use for scouting, replacements, and finding hidden gems.',
  props:z.object({ title:z.string(), position:z.enum(['ALL','GKP','DEF','MID','FWD']), focus:z.string().optional() }),
  component:({props})=>{
    const [query,setQuery]=useState(draft().discovery?.query||props.focus||''); const [position,setPosition]=useState(draft().discovery?.position||props.position);
    const [players,setPlayers]=useState<Player[]>([]); const [selected,setSelected]=useState(draft().discovery?.selected||''); const [matches,setMatches]=useState<Match[]>([]);
    useEffect(()=>saveDraft({discovery:{query,position,selected}}),[query,position,selected]);
    useEffect(()=>{const params=new URLSearchParams({q:query,position:position==='ALL'?'':position,min_minutes:'450'});api<Player[]>('/players?'+params).then(setPlayers).catch(()=>setPlayers([]));},[query,position]);
    useEffect(()=>{if(!selected)return;api<{results:Match[]}>('/players/'+encodeURIComponent(selected)+'/similar?'+new URLSearchParams({position:position==='ALL'?'':position,min_minutes:'450'})).then(data=>setMatches(data.results)).catch(()=>setMatches([]));},[selected,position]);
    return <div className="generated-panel"><div className="generated-heading"><h2>{props.title}</h2><span>{players.length} players</span></div><div className="generated-controls"><input aria-label="Search players" placeholder="Search players" value={query} onChange={e=>setQuery(e.target.value)}/><select aria-label="Position" value={position} onChange={e=>setPosition(e.target.value as typeof position)}>{['ALL','GKP','DEF','MID','FWD'].map(p=><option key={p} value={p}>{p==='ALL'?'All positions':p}</option>)}</select></div><div className="generated-columns"><div className="generated-list">{players.slice(0,18).map(p=><button key={p.name} className={selected===p.name?'selected':''} onClick={()=>setSelected(p.name)}><b>{p.name}</b><small>{p.club} · {p.position} · {p.minutes.toLocaleString()} min</small></button>)}</div><div className="generated-matches"><h3>{selected?`Profiles like ${selected}`:'Select a player'}</h3>{selected?matches.slice(0,6).map(m=><div key={m.name} className="generated-match"><b>{m.name}</b><small>{m.club} · {m.model_agreement}/3 model agreement</small></div>):<p>Choose a player to see model consensus and discover alternatives.</p>}</div></div></div>;
  }
});

const Ranking = defineComponent({
  name:'Ranking', description:'Interactive recruitment ranking with adjustable statistical priorities and evidence. Use in squad rebuilds, player recruitment, and talent searches.',
  props:z.object({title:z.string(),position:z.enum(['GKP','DEF','MID','FWD'])}),
  component:({props})=>{
    const [position,setPosition]=useState(draft().ranking?.position||props.position);const [minutes,setMinutes]=useState(draft().ranking?.minutes||900);const [weights,setWeights]=useState<Record<string,number>>(draft().ranking?.weights||{});const [options,setOptions]=useState<{metrics:Record<string,string>;presets:Record<string,Record<string,number>>}|null>(null);const [results,setResults]=useState<Array<{name:string;club:string;score:number;evidence:Array<{metric:string;per90:number;percentile:number}>}>>([]);
    useEffect(()=>{api<{metrics:Record<string,string>;presets:Record<string,Record<string,number>>}>('/ranking/options').then(data=>{setOptions(data);if(!Object.keys(weights).length)setWeights(data.presets[position])}).catch(()=>{})},[]);
    useEffect(()=>{if(!Object.keys(weights).length)return;saveDraft({ranking:{position,minutes,weights}});fetch('/api/rankings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({position,min_minutes:minutes,weights,limit:8})}).then(r=>r.json()).then(data=>setResults(data.results||[])).catch(()=>setResults([]))},[position,minutes,weights]);
    return <div className="generated-panel"><div className="generated-heading"><div><h2>{props.title}</h2><p>Adjust priorities. Click a candidate to compare.</p></div><select aria-label="Recruitment position" value={position} onChange={e=>{const role=e.target.value;setPosition(role);if(options)setWeights(options.presets[role])}}>{['GKP','DEF','MID','FWD'].map(role=><option key={role}>{role}</option>)}</select></div><div className="generated-controls"><select aria-label="Minimum minutes" value={minutes} onChange={e=>setMinutes(Number(e.target.value))}>{[450,900,1800].map(value=><option key={value} value={value}>{value}+ minutes</option>)}</select></div><div className="recruit-weights">{options&&Object.entries(options.metrics).map(([metric,label])=><label key={metric}><span>{label}<b>{weights[metric]||0}</b></span><input type="range" min="0" max="5" value={weights[metric]||0} onChange={e=>setWeights({...weights,[metric]:Number(e.target.value)})}/></label>)}</div><div className="recruit-list">{results.map((row,i)=><button key={row.name} onClick={()=>window.dispatchEvent(new CustomEvent('halfspace-candidate',{detail:row.name}))}><span className="recruit-rank">{String(i+1).padStart(2,'0')}</span><span><b>{row.name}</b><small>{row.club} · {row.evidence[0]?.metric} {row.evidence[0]?.per90}/90</small></span><strong>{row.score}</strong></button>)}</div><p className="recruit-foot">Scores are weighted percentiles within this position and season. They do not estimate transfer fees.</p></div>;
  }
});

const Comparison = defineComponent({
  name:'Comparison', description:'Two-player interactive statistical comparison. Use for compare requests.',
  props:z.object({ title:z.string(), first:z.string().optional(), second:z.string().optional() }),
  component:({props})=>{
    const [all,setAll]=useState<Player[]>([]); const [names,setNames]=useState(draft().comparison||[props.first||'',props.second||'']); const [details,setDetails]=useState<(Detail|null)[]>([null,null]);
    useEffect(()=>saveDraft({comparison:names}),[names]);
    useEffect(()=>{api<Player[]>('/players?limit=500').then(setAll).catch(()=>{});},[]);
    useEffect(()=>{const listener=(event:Event)=>{const candidate=(event as CustomEvent<string>).detail;setNames(current=>current[0]===candidate||current[1]===candidate?current:current[0]?[current[0],candidate]:[candidate,''])};window.addEventListener('halfspace-candidate',listener);return()=>window.removeEventListener('halfspace-candidate',listener)},[]);
    useEffect(()=>{names.forEach((name,i)=>{if(!name){setDetails(prev=>{const next=[...prev];next[i]=null;return next});return;}api<Detail>('/players/'+encodeURIComponent(name)).then(d=>setDetails(prev=>{const next=[...prev];next[i]=d;return next})).catch(()=>{});});},[names[0],names[1]]);
    const metrics=['Minutes','Goals','Assists','Shots','Shots On Target','Progressive Carries','Successful Passes','Tackles','Interceptions'];
    return <div className="generated-panel"><h2>{props.title}</h2><div className="generated-controls">{[0,1].map(i=><select key={i} aria-label={`Player ${i+1}`} value={names[i]} onChange={e=>setNames(current=>current.map((n,index)=>index===i?e.target.value:n))}><option value="">Choose player {i+1}</option>{all.map(p=><option key={p.name} value={p.name}>{p.name}</option>)}</select>)}</div><Radar details={details}/><div className="generated-compare"><b>{details[0]?.name||'Player one'}</b><b>Metric</b><b>{details[1]?.name||'Player two'}</b>{metrics.map(m=><React.Fragment key={m}><span>{details[0]?.stats[m]??'—'}</span><span>{m}</span><span>{details[1]?.stats[m]??'—'}</span></React.Fragment>)}</div></div>;
  }
});

const Tactics = defineComponent({
  name:'Tactics', description:'Interactive tactical pitch. Use for formations, roles and squad-building requests.',
  props:z.object({ title:z.string(), formation:z.enum(['4-3-3','4-2-3-1','3-5-2','4-4-2']), note:z.string().optional() }),
  component:({props})=>{
    const [formation,setFormation]=useState(draft().tactics?.formation||props.formation);const [selected,setSelected]=useState<number|null>(null);const [squad,setSquad]=useState<Record<number,string>>(draft().tactics?.squad||{});const [players,setPlayers]=useState<Player[]>([]);const [suggested,setSuggested]=useState<Array<{name:string;club:string;score:number;evidence:Array<{metric:string;per90:number}>}>>([]);
    useEffect(()=>saveDraft({tactics:{formation,squad}}),[formation,squad]);
    useEffect(()=>{api<Player[]>('/players?limit=500').then(setPlayers).catch(()=>{});},[]);
    const lines=formation.split('-').map(Number);const rows=[...lines.slice().reverse(),1];let slot=0;const roles=rows.flatMap((count,row)=>Array.from({length:count},()=>row===rows.length-1?'GKP':row===rows.length-2?'DEF':row===0?'FWD':'MID'));const role=selected===null?'':roles[selected];
    useEffect(()=>{if(!role)return;fetch('/api/rankings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({position:role,min_minutes:900,limit:5})}).then(r=>r.json()).then(data=>setSuggested(data.results||[])).catch(()=>setSuggested([]))},[role]);
    return <div className="generated-panel"><div className="generated-heading"><div><h2>{props.title}</h2><p>{props.note||'Select a position, then assign a player.'}</p></div><select value={formation} onChange={e=>{setFormation(e.target.value as typeof formation);setSquad({});setSelected(null)}}>{['4-3-3','4-2-3-1','3-5-2','4-4-2'].map(f=><option key={f}>{f}</option>)}</select></div><div className="pitch">{rows.map((count,row)=><div className="pitch-row" key={row}>{Array.from({length:count},()=>{const i=slot++;return <button key={i} title={squad[i]||roles[i]} className={selected===i?'chosen':''} onClick={()=>setSelected(i)}>{squad[i]||roles[i]}</button>})}</div>)}</div><div className="squad-progress">{Object.values(squad).filter(Boolean).length}/11 positions filled</div>{selected!==null&&<div className="position-picker"><div className="generated-heading"><h3>{role} · Position {selected+1}</h3><span>Position-specific ranking</span></div><div className="generated-controls"><select aria-label="Assign player" value={squad[selected]||''} onChange={e=>setSquad({...squad,[selected]:e.target.value})}><option value="">Choose a player</option>{players.filter(p=>p.position===role).map(p=><option key={p.name}>{p.name}</option>)}</select></div><div className="fit-list">{suggested.map(candidate=><button key={candidate.name} onClick={()=>setSquad({...squad,[selected]:candidate.name})}><span><b>{candidate.name}</b><small>{candidate.club} · {candidate.evidence[0]?.metric} {candidate.evidence[0]?.per90}/90</small></span><strong>{candidate.score}</strong></button>)}</div></div>}</div>;
  }
});

const Explainer = defineComponent({
  name:'Explainer', description:'A structured, interactive learning board for football concepts and metrics.',
  props:z.object({ title:z.string(), concept:z.string(), summary:z.string(), steps:z.array(z.string()) }),
  component:({props})=>{const [open,setOpen]=useState(draft().explainer||0);useEffect(()=>saveDraft({explainer:open}),[open]);const current=props.steps[open]||'';return <div className="generated-panel"><div className="eyebrow">TACTICAL LEARNING</div><h2>{props.title}</h2><p>{props.summary}</p><div className="explain-steps">{props.steps.map((step,i)=><button key={i} className={open===i?'active':''} onClick={()=>setOpen(i)}><span>0{i+1}</span>{step.split('|')[0]}</button>)}</div><div className="lesson-detail"><b>0{open+1} / {props.steps.length}</b><p>{current.split('|').slice(1).join('|')||current}</p></div><div className="tip">Try the tactical board to test {props.concept} with player combinations.</div></div>}
});

const Workspace = defineComponent({
  name:'Workspace',description:'A task-specific football workspace. Always use this as root; fill panels with the tools best suited to the objective.',
  props:z.object({ title:z.string(), subtitle:z.string(), panels:z.array(z.union([Discovery.ref,Ranking.ref,Comparison.ref,Tactics.ref,Explainer.ref])) }),
  component:({props,renderNode})=><div className="generated-workspace"><div className="generated-banner"><div className="eyebrow">BUILT FOR YOUR OBJECTIVE</div><h1>{props.title}</h1><p>{props.subtitle}</p></div><div className="generated-grid">{props.panels.map((panel,i)=><React.Fragment key={i}>{renderNode(panel)}</React.Fragment>)}</div></div>
});

const library=createLibrary({root:'Workspace',components:[Workspace,Discovery,Ranking,Comparison,Tactics,Explainer]});
const examples=['Rebuild my club midfield','Find a replacement for Bukayo Saka','Compare Mohamed Salah and Cole Palmer','Explain the false nine role'];

function App(){const [objective,setObjective]=useState('');const [program,setProgram]=useState('');const [loading,setLoading]=useState(false);const [error,setError]=useState('');const [mode,setMode]=useState('');
  useEffect(()=>{const listener=(event:Event)=>{const saved=(event as CustomEvent).detail;(window as Window & {halfspaceDraft?:Draft}).halfspaceDraft=saved.interactive||{};setObjective(saved.objective||'');setProgram(saved.program||'');setMode(saved.mode||'saved')};window.addEventListener('halfspace-open-generated',listener);return()=>window.removeEventListener('halfspace-open-generated',listener)},[]);
  async function generate(text=objective){if(!text.trim())return;setLoading(true);setError('');try{const response=await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({objective:text,prompt:library.prompt({preamble:'Create a focused, practical football analysis screen. Use only supplied data tools. Keep labels short and relevant.'})})});const data=await response.json();if(!response.ok)throw new Error(data.detail||'Could not build workspace');(window as Window & {halfspaceDraft?:Draft}).halfspaceDraft={};setProgram('');setTimeout(()=>setProgram(data.program),0);setMode(data.mode);setObjective(text)}catch(e){setError(e instanceof Error?e.message:'Could not build workspace')}finally{setLoading(false)}}
  async function save(){if(!program)return;try{const response=await fetch('/api/workspaces',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:objective.slice(0,100),kind:'generated',state:{objective,program,mode,interactive:draft()}})});if(!response.ok)throw new Error('Could not save workspace');window.dispatchEvent(new Event('halfspace-workspaces-changed'));alert('Workspace saved to your library')}catch(e){setError(e instanceof Error?e.message:'Could not save workspace')}}
  return <div className="builder"><div className="eyebrow">CREATE WORKSPACE</div><h1>What are you working on?</h1><p>Describe the football question. Halfspace turns it into a screen you can use.</p><form onSubmit={e=>{e.preventDefault();generate()}}><input aria-label="Football objective" value={objective} onChange={e=>setObjective(e.target.value)} placeholder="e.g. Find a replacement for my right winger"/><button className="primary" disabled={loading}>{loading?'Building…':'Build workspace →'}</button></form><div className="example-chips">{examples.map(x=><button key={x} onClick={()=>generate(x)}>{x}</button>)}</div>{error&&<div className="tip">{error}</div>}{program&&<><div className="generated-toolbar"><div className="generated-meta">{mode==='gateway'?'Generated with OpenUI':'Composed with OpenUI'} · Interactive workspace</div><button className="secondary" onClick={save}>Save to library</button></div><Renderer response={program} library={library} isStreaming={false} onError={errors=>console.warn('OpenUI render',errors)}/></>}</div>;
}

let mounted:Element|null=null;
function mount(){const element=document.getElementById('generated-root');if(element&&element!==mounted){mounted=element;createRoot(element).render(<App/>);}}
window.addEventListener('halfspace-build',mount);
mount();
