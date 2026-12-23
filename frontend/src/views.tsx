import { useEffect, useState } from 'react';
import { Folders, Pager, type Focus, type FolderRef } from './Folders';
import { Outlook, timing } from './Forecast';
import { CacheLog, type Receipt } from './Cleanup';
import { Applications, Duplicates, type Insights } from './Insights';
import { FinalReview, TransferReview } from './Recovery';
import { ArrowUpRight, ChevronRight, Database, File, FolderOpen, LockKeyhole, ShieldCheck, TriangleAlert, X } from 'lucide-react';
import { api, bytes, when, label, name, Disk, Item, DriveCard, Nav, Overview, Proposal, Report, Run, Totals } from './shared';
export type Props = {
  data: Overview;
  focus?: Focus;
  setFocus?: (focus?: Focus) => void;
  openCategory?: (category: string) => void;
  initialCategory?: string;
  d?: Disk;
  nav: Nav;
  run: Run;
  change: (drive: string) => void;
};
function Empty({
  title,
  detail
}: {
  title: string;
  detail: string;
}) {
  return <div className="empty">
  <Database />
  <b>
    {title}
  </b>
  <p>
    {detail}
  </p>
</div>;
}
function Chart({
  d
}: {
  d: Disk;
}) {
  const [range, set] = useState(7);
  const points = (d.history?.points || []).filter(p => Date.now() / 1000 - p.at <= range * 86400);
  const lo = Math.min(...points.map(p => p.free)),
    hi = Math.max(...points.map(p => p.free));
  const x = (at: number) => 6 + 588 * (at - points[0].at) / Math.max(.01, points.at(-1)!.at - points[0].at);
  const y = (v: number) => hi === lo ? 70 : 135 - 120 * (v - lo) / (hi - lo);
  const line = points.map(p => x(p.at) + ',' + y(p.free)).join(' ');
  return <section className="card chart">
  <div className="row between">
    <h3>Free space over time</h3>
    <select aria-label="Chart range" value={range} onChange={e => set(Number(e.target.value))}>
      {[1, 7, 30, 90].map(n => <option value={n} key={n}>
        {n === 1 ? '24 hours' : n + ' days'}
      </option>)}
    </select>
  </div>
  {points.length > 1 ? <>
    <div className="graph">
      <div>
        <small>
          {bytes(hi)}
        </small>
        <small>
          {bytes(lo)}
        </small>
      </div>
      <svg viewBox="0 0 600 150" preserveAspectRatio="none" role="img" aria-label="Free storage in bytes">
        <defs>
          <linearGradient x1="0" x2="0" y1="0" y2="1" id="area">
            <stop stopColor="#14b8a6" stopOpacity=".28" />
            <stop offset="1" stopColor="#14b8a6" stopOpacity=".01" />
          </linearGradient>
        </defs>
        {[15, 55, 95, 135].map(n => <path key={n} d={'M0 ' + n + 'h600'} stroke="currentColor" opacity=".12" strokeDasharray="5 5" />)}
        <polygon points={'6,150 ' + line + ' 594,150'} fill="url(#area)" />
        <polyline fill="none" points={line} stroke="#0ab19c" strokeWidth="3" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        {points.map(p => <circle key={p.at} cx={x(p.at)} cy={y(p.free)} r={points.length > 20 ? 2 : 4} fill="#0ba793">
          <title>
            {when(p.at) + " · " + bytes(p.free)}
          </title>
        </circle>)}
      </svg>
    </div>
    <div className="row between">
      <small>
        {when(points[0].at)}
      </small>
      <small>
        {when(points.at(-1)!.at)}
      </small>
    </div>
  </> : <Empty title="Collecting storage history" detail="The chart needs at least two checks in this period." />}
</section>;
}
function coverage(r: Report) {
  return <details className="coverage">
  <summary>{r.complete ? 'Completed' : 'Partial scan'} · {r.files.toLocaleString()} files · {bytes(r.logical)} logical · {when(r.at)}</summary>
  <p>{r.entries} entries examined. {r.remaining} folders in the continuation queue. Hard links are counted once per pass. Logical sizes can differ from allocated space.</p>
  {r.folder && <p className="break">Direct folder refresh · {r.folder}</p>}
  {r.index && <p>Index changes · {r.index.new} new · {r.index.changed} changed · {r.index.unchanged} unchanged · {r.index.retired} retired · {r.index.trimmed} trimmed by size limit. These counts refer to metadata only.</p>}
  {!!r.restarted && <p>{r.restarted} changed directories restarted.</p>}
  {Object.entries(r.skipped).map(([k, v]) => <span key={k}>{label(k)} × {v}　</span>)}
  {r.errors.map(x => <small key={x}>
    {x}
  </small>)}
</details>;
}
export function Dashboard({
  data,
  d,
  change,
  openCategory,
  nav
}: Props) {
  const h = d?.history,
    f = h?.forecast,
    r = d?.reports[0];
  return <>
  {!data.settings && <div className="notice">
    <LockKeyhole />
    <div className="grow">
      <b>Read-only preview</b>
      <p>Configure your free-space limits to start monitoring.</p>
    </div>
    <button onClick={() => nav('Settings')}>Set up drives</button>
  </div>}
  <div className="grid drives">
    {data.disks.map(x => <DriveCard key={x.drive} disk={x} selected={x.volume === d?.volume} choose={() => change(x.drive)} />)}
  </div>
  {d?.limits && <>
    {d.free < d.limits[1] && <div className="notice">
      <ArrowUpRight/>
      <div className="grow">
        <b>{bytes(d.limits[1]-d.free)} below your recovery target</b>
        <p>Compare file moves against the free space on another drive.</p>
      </div>
      <button onClick={()=>nav('Recovery planner')}>Plan recovery <ChevronRight/></button>
    </div>}
    {h?.sudden && <div className="notice"><TriangleAlert /> Free space fell unusually quickly compared with recent samples.</div>}
    <div className="grid overview">
      <Chart d={d} />
      <section className="card insights">
        <h3>Storage outlook</h3>
        <small>Net consumption per day · retained history</small>
        <strong>
          {h?.daily != null ? bytes(h.daily) : 'Collecting data'}
        </strong>
        <small>Estimated time to trigger</small>
        <strong>
          {d.free <= d.limits[0] ? 'At or below trigger' : f ? timing(f,f.trigger_days) : 'Insufficient history'}
        </strong>
        <small>Estimated time to full</small>
        <strong>
          {d.free===0?'Full':f?timing(f,f.full_days):'Insufficient history'}
        </strong>
        <small>Potentially movable · before review</small>
        <strong>
          {r ? bytes(r.reviewable) : 'Scan needed'}
        </strong>
      </section>
    </div>
    <Outlook key={d.volume} disk={d} nav={nav}
      warning={data.settings?.drives.find(w=>w.volume===d.volume)?.warning_days}
      paused={!data.settings?.monitoring||!data.settings?.notifications||!!data.background?.alerts_until||!!data.background?.quiet}/>
    <div className="grid overview">
      <section className="card">
        <div className="row between">
          <h3>Recent investigations</h3>
          <button className="plain" onClick={() => nav('History')}>History <ChevronRight /></button>
        </div>
        {d.reports.length ? d.reports.slice(0, 3).map(r => <div key={r.id} className="entry">
          <b>{label(r.reason)} investigation</b>
          {coverage(r)}
        </div>) : <Empty title="No investigations yet" detail="Run a bounded scan to see what’s using your disk." />}
      </section>
      <section className="card">
        <h3>Usage by category</h3>
        {r ? <Bars totals={r.categories} choose={openCategory || (() => nav('Storage explorer'))} limit={5} /> : <Empty title="Awaiting metadata" detail="Your first investigation will populate this view." />}
      </section>
    </div>
  </>}
</>;
}
function Bars({
  totals,
  choose,
  limit = 12,
  growth = {}
}: {
  totals: Totals;
  choose?: (k: string) => void;
  limit?: number;
  growth?: Totals;
}) {
  const pairs = Object.entries(totals).sort((a, b) => b[1] - a[1]).slice(0, limit);
  return pairs.length ? <div className="bars">
  {pairs.map(([k, n], i) => <button className="stat" key={k} title={k} disabled={!choose} onClick={() => choose?.(k)}>
    <div className="row">
      <span className="clip">
        {k}
      </span>
      <b>
        {bytes(n)}
      </b>
      {growth[k] > 0 && <small>+{bytes(growth[k])}</small>}
    </div>
    <div className="bar">
      <div style={{
          width: n * 100 / (pairs[0][1] || 1) + '%',
          background: ['#13b59d', '#5189ed', '#9a83ec', '#eab04b', '#58bcd9'][i % 5]
        }} />
    </div>
  </button>)}
</div> : <p>No evidence in this pass.</p>;
}
function Metadata({
  item: x
}: {
  item: Item;
}) {
  return <>
  <b className="break">
    {x.path}
  </b>
  <p>{bytes(x.size)} · {x.category} · Modified {when(Number(x.mtime_ns) / 1e9)}</p>
  <details>
    <summary>More information</summary>
    <p>Created {x.created_ns !== '0' ? when(Number(x.created_ns) / 1e9) : 'unknown'} · {x.links} link(s) · ID {x.identity}</p>
    <p>Inferred profile {x.owner || 'unknown'} · Possible app {x.app || 'unknown'}. Last access is unreliable on Windows.</p>
  </details>
</>;
}
export function Explorer({
  d, focus, setFocus, initialCategory,
  data,
  run,
  nav
}: Props) {
  const [q, search] = useState(''),
    [cat, filter] = useState(initialCategory || ''),
    [app, appFilter] = useState(''),
    [index, saveIndex] = useState<Insights>(),
    [issue, showIssue] = useState(''),
    [items, set] = useState<Item[]>([]),
    [selected, view] = useState<Item>();
  const [target, choose] = useState(data.settings?.drives.find(w => w.drive === d?.drive)?.destination || '');
  const [section, tab] = useState<'folders' | 'apps' | 'categories' | 'duplicates'>(initialCategory ? 'categories' : 'folders');
  const r = d?.reports[0];
  const [folder, open] = useState<FolderRef>(()=>focus?.folder.report===r?.id && focus ? focus.folder : {report:r?.id||'',anchor:null,depth:0});
  const [folderName, setFolderName] = useState('');
  const [direct, onlyHere] = useState(false);
  const [order, sort] = useState('largest');
  const [offset, page] = useState(0);
  const [more, next] = useState(false);
  const [loading, wait] = useState(true);
  const [fileError, fail] = useState('');
  const browsing = section==='folders' && !!r?.index;
  function resetFiles() {
    view(undefined);page(0);set([]);next(false);
  }
  function clearFilters() {
    resetFiles();search('');filter('');appFilter('');onlyHere(false);
  }
  useEffect(()=>{
    if(!d || !r?.index) return;
    let active=true;
    api<Insights>('index?'+new URLSearchParams({drive:d.drive,report:r.id}))
      .then(x=>{if(active){showIssue('');saveIndex(x)}}).catch(e=>{if(active)showIssue(e.message)});
    return ()=>{active=false};
  },[d?.drive,r?.id,data.pending,data.settings?.protected?.join('|')]);
  useEffect(() => {
    if (!d || !r) return;
    let active = true;
    wait(true);fail('');
    const drive=d.drive;
    const id=setTimeout(async()=>{
      try {
        const result=browsing
          ? await api<{files:Item[];more:boolean}>('folders/files',{drive,folder,q,category:cat,direct,order,offset})
          : {files:await api<Item[]>('files?'+new URLSearchParams({drive,q,app,category:cat})),more:false};
        if(active){
          set(result.files);next(result.more);
          view(old=>result.files.find(x=>x.identity===old?.identity));
        }
      } catch(e:any) {
        if(active){fail(e.message);set([]);next(false);view(undefined)}
      } finally {if(active)wait(false)}
    },180);
    return () => {
      active = false;
      clearTimeout(id);
    };
  }, [d?.drive, q, cat, app, r?.id, data.pending, browsing, folder, direct, order, offset, data.settings?.protected?.join('|')]);
  if (!d || !r) return <section className="card">
  <Empty title="No scan results" detail="Select a monitored drive and run an investigation." />
</section>;
  const propose = (remove: boolean) => run(async () => {
    await api('propose', {
      drive: d.drive,
      identity: selected?.identity,
      target,
      remove
    });
    nav('Approvals');
  });
  return <>
  {coverage(r)}
  {index && <p className="index-caption">{index.indexed.toLocaleString()} files indexed · {bytes(index.logical)} logical across this scan cycle · Metadata only</p>}
  <section className="card">
    <div className="row wrap">
      {(['folders', 'categories', 'apps', 'duplicates'] as const).map(k => <button key={k} className={k === section ? 'active' : ''} aria-pressed={k===section} onClick={() => {if(k!==section){clearFilters();tab(k)}}}>
        {label(k)}
      </button>)}
    </div>
    {browsing ? <Folders key={JSON.stringify(folder)} drive={d.drive} folder={folder}
      loaded={setFolderName} open={ref=>{clearFilters();setFolderName('');open(ref);setFocus?.(undefined)}}
      here={()=>{clearFilters();onlyHere(true);document.getElementById('indexed-files')?.scrollIntoView({block:'start'})}}
      ask={path=>{setFocus?.({volume:d.volume,folder,path});nav('AI assistant')}}/> :
    section==='apps' || section==='duplicates' ? issue ? <p role="alert">{issue}</p> :
      !index ? <p>{r.index?'Reading local index…':'Run a fresh investigation to enable this view.'}</p> :
      section==='apps' ? <Applications index={index} choose={app=>{
        appFilter(app); search('');filter('');view(undefined);
        document.getElementById('indexed-files')?.scrollIntoView({block:'start'});
      }}/> : <Duplicates index={index} d={d} run={run} busy={!!data.job}/> :
      <>
        <p>{section==='folders'?'Direct files observed in this pass. Growth compares complete folder samples.':'Logical sizes across the current index. Coverage can be partial.'}</p>
        <Bars totals={section==='folders'?r.folders:index?.categories||r.categories} growth={section==='folders'?r.growth.folders:{}} choose={k => {
          appFilter('');view(undefined);
          search(section === 'folders' ? k : '');
          filter(section === 'categories' ? k : '');
        }} />
      </>}
    {Object.keys(r.growth.folders || {}).length > 0 && <details>
      <summary>Fastest growing folders</summary>
      {Object.entries(r.growth.folders || {}).map(([path, n]) => <div className="entry" key={path}>
        <b className="break">
          {path}
        </b>
        <p>+{bytes(n)} {r.baseline?.[path] ? 'since ' + when(r.baseline[path]) : ''}</p>
      </div>)}
    </details>}
    {r.recurring.length > 0 && <p>Repeated accumulation in {r.recurring.join(', ')}.</p>}
  </section>
  <section className="card">
    <div className="row wrap">
      <h3 id="indexed-files" className="grow">{browsing?'Indexed files':'Largest files'}</h3>
      {browsing&&<>
        <select aria-label="Folder coverage" value={direct?'direct':'all'} onChange={e=>{resetFiles();onlyHere(e.target.value==='direct')}}>
          <option value="all">Include subfolders</option><option value="direct">Files here only</option>
        </select>
        <select aria-label="Sort indexed files" value={order} onChange={e=>{resetFiles();sort(e.target.value)}}>
          <option value="largest">Largest first</option><option value="oldest">Oldest modified</option><option value="newest">Newest modified</option>
        </select>
      </>}
      {app && <button className="active" onClick={()=>{appFilter('');view(undefined)}} aria-label={'Clear application filter '+app}>{app}<X/></button>}
      <input className="search" type="search" aria-label="Search files" placeholder="Search paths…" value={q} maxLength={512} onChange={e => {resetFiles();search(e.target.value)}} />
      <select aria-label="Category" value={cat} onChange={e => {resetFiles();filter(e.target.value)}}>
        <option value="">All categories</option>
        {Object.keys(index?.categories || r.categories).map(x => <option key={x}>
          {x}
        </option>)}
      </select>
    </div>
    {browsing&&folderName&&<p className="break"><bdi>{folderName}</bdi></p>}
    <small>{browsing?'Selected folder · 50 results per page':'Up to 250 indexed results'} · Select a file to review its metadata</small>
    {selected && <div className="notice detail">
      <div className="grow">
        <Metadata item={selected} />
        <p>{selected.policy[0]} · {selected.policy[1]}</p>
        <div className="row wrap">
          <button onClick={() => run(() => api('reveal', {
              drive: d.drive,
              identity: selected.identity
            }))}><FolderOpen /> Open folder</button>
          {r.index && <button disabled={!!data.job} onClick={()=>run(()=>api('refresh',{
            drive:d.drive,report:r.id,identity:selected.identity
          }))}>Refresh this folder</button>}
          {selected.policy[0] === 'B' && <>
            <select aria-label="Destination drive" value={target} onChange={e => choose(e.target.value)}>
              <option value="">Destination…</option>
              {data.disks.filter(x => x.drive !== d.drive && x.fs === 'NTFS').map(x => <option key={x.drive} value={x.drive}>{x.drive}: · {bytes(x.free)} free</option>)}
            </select>
            <button disabled={!target} onClick={() => propose(false)}>Review copy</button>
            <button disabled={!target} onClick={() => propose(true)}>Review move</button>
          </>}
        </div>
      </div>
      <button className="plain" aria-label="Close details" onClick={() => view(undefined)}>
        <X />
      </button>
    </div>}
    {items.map(x => <button key={x.identity} className="file row" onClick={() => view(x)}>
      <File />
      <div className="grow clip">
        <b>
          {name(x.path)}
        </b>
        <small className="clip">
          {x.path}
        </small>
      </div>
      <span className="pill">{x.policy[0]} · {x.category}</span>
      <b>
        {bytes(x.size)}
      </b>
      <ChevronRight />
    </button>)}
    {loading?<p role="status">Reading metadata…</p>:fileError?<p role="alert">{fileError}</p>:!items.length && <p>No matching indexed files. Refine the filters or investigate again.</p>}
    {browsing&&!loading&&<Pager offset={offset} more={more} noun="files" go={n=>{resetFiles();page(n);document.getElementById('indexed-files')?.scrollIntoView({block:'start'})}}/>}
  </section>
</>;
}
export {Assistant,type Chat} from './Assistant';
export function Records({
  data,
  nav,
  run,
  history,
  clearChat,
  track
}: Props & {
  history: boolean;
  track:(id?:string)=>void;
  clearChat?:()=>void;
}) {
  const [proposals, set] = useState<Proposal[]>([]),
    [selected, pick] = useState<string[]>([]),
    [events, audit] = useState<any[]>([]);
  const [receipts, logCleanup] = useState<Receipt[]>([]);
  const [notes, memory] = useState<any[]>([]),
    [note, edit] = useState({
      id: null as string | null,
      body: ''
    });
  const [revision, refresh] = useState(0);
  const [review,confirmList] = useState<Proposal[]>([]);
  const [outcome,report]=useState('');
  const [deciding,lock]=useState(false);
  useEffect(() => {
    run(async () => {
      set(await api('proposals'));
      if (history) {
        audit(await api('history'));
        memory(await api('notes'));
        logCleanup((await api('maintenance')).receipts);
      }
    });
  }, [revision, history, data.job?.drive, data.pending, data.transfer?.id]);
  const shown = proposals.filter(p => history ? p.status !== 'pending' : p.status === 'pending');
  const marked = shown.filter(p=>selected.includes(p.id));
  const decide = (list: Proposal[], action: string, confirmed = false) => {
    if (deciding || !list.length) return;
    if(action==='approved'&&!confirmed){confirmList(list);return}
    confirmList([]);
    report('');
    lock(true);
    run(async () => {
      try {
        for (const p of list) {
          if(action==='approved')track(p.id);
          const res = await api('decide', {
            id: p.id,
            action
          });
          if (action==='approved' && res.status!=='verified') throw Error('Operation ' + res.status + '. Review History before retrying.');
        }
        if (action === 'restore') nav('Approvals');else if (action === 'approved') nav('History');
      } catch(err){
        report((err as Error).message);
      } finally {
        track(undefined);
        lock(false);
        pick([]);
        refresh(x => x + 1);
      }
    });
  };
  const saveNote = (n: typeof note) => run(async () => {
    await api('notes', n);
    edit({
      id: null,
      body: ''
    });
    refresh(x => x + 1);
  });
  return <>
  {review.length>0&&<FinalReview items={review} dismiss={()=>confirmList([])} approve={()=>decide(review,"approved",true)}/>}
  {outcome&&<div role="alert" className="notice error">{outcome}</div>}
  {!history && <div className="notice">
    <ShieldCheck />
    <div className="grow">
      <b>{shown.length} pending · {bytes(shown.reduce((n, p) => n + p.impact, 0))} estimated</b>
      <p>Only the exact operations you approve will run. Reviews expire after 24 hours.</p>
    </div>
    <button disabled={deciding||!marked.length} onClick={() => decide(marked, 'approved')}>Review selected ({marked.length})</button>
  </div>}
  {history && <>
    <CacheLog receipts={receipts}/>
    <h2>Investigation reports</h2>
    {data.disks.filter(d => d.limits).map(d => <div className="card entry" key={d.volume}>
      <h3>Local Disk ({d.drive}:)</h3>
      {d.reports.map(r => <div key={r.id} className="entry">
        <b>{label(r.reason)} · {bytes(r.reviewable)} potentially movable</b>
        {coverage(r)}
        <details>
          <summary>Storage contributors</summary>
          <Bars totals={r.categories} growth={r.growth.categories} />
        </details>
      </div>)}
      {!d.reports.length && <p>No reports retained.</p>}
    </div>)}
    {shown.some(p=>p.status==='interrupted'&&p.partial_recovery?.status!=='verified')&&<div className="notice">
      <TriangleAlert/><div><b>Interrupted transfer detected</b><p>Use Inspect transfer to check both locations. A matching temporary file can be reviewed separately. A move never restarts automatically.</p></div>
    </div>}
    <div className="title row wrap">
      <h2 className="grow">Operations</h2>
      <span>Verified source removals · {bytes(shown.reduce((n, p) => n + (p.verified_logical || 0), 0))} logical</span>
    </div>
  </>}
  {shown.length === 0 && <div className="card">
    <Empty title={history ? 'No past operations' : 'Nothing waiting for approval'} detail="Select a reviewable file in Storage explorer to propose a transfer." />
  </div>}
  {shown.map(p => <section key={p.id} className="card form">
    <div className="row">
      <h3 className="grow">{!history && <input disabled={deciding} type="checkbox" aria-label={'Select ' + p.item.path} checked={selected.includes(p.id)} onChange={e => pick(e.target.checked ? [...selected, p.id] : selected.filter(k => k !== p.id))} />}{label(p.action)} · {name(p.item.path)}</h3>
      <span className="pill">
        {history ? label(p.status) : 'B · Review required'}
      </span>
    </div>
    <Metadata item={p.item} />
    <p className="break">Destination　{p.destination}</p>
    <p>{p.reason} · {when(p.at)} · Estimated source recovery {bytes(p.impact)}</p>
    {p.status === 'verified' && <p>Verified logical bytes removed {bytes(p.verified_logical || 0)} · Observed free-space change {bytes(p.free_delta || 0)}</p>}
    {p.error && p.partial_recovery?.status!=='verified' && <p className="warn">
      {p.error}
    </p>}
    {!history && <>
      <p>
        {p.action === 'move' ? 'Removes the source after SHA-256 verification. Existing links may break. Return transfers require a new approval.' : 'Keeps the original and uses additional destination space.'}
      </p>
      <div className="row wrap">
        {['approved', 'rejected', 'skipped', 'protect_file', 'protect_folder'].map((a, i) => <button disabled={deciding} className={!i ? 'primary' : ''} key={a} onClick={() => decide([p], a)}>
          {['Approve', 'Reject', 'Skip for now', 'Protect file', 'Protect folder'][i]}
        </button>)}
        {!p.restore && <button onClick={() => run(() => api('reveal', {
            drive: p.drive,
            identity: p.item.identity
          }))}>Open folder</button>}
      </div>
    </>}
    {history && ['verified','interrupted','cancelled','failed'].includes(p.status) && <TransferReview operation={p} run={run} track={track} refresh={()=>refresh(x=>x+1)}/>}
    {history && p.status === 'verified' && p.action === 'move' && !p.restore && <button disabled={deciding} onClick={() => decide([p], 'restore')}>Review return transfer</button>}
  </section>)}
  {history && <>
    <section className="card form">
      <h3>Personal notes</h3>
      <p>Local reminders only. Notes never grant permission.</p>
      {notes.map(n => <div className="row" key={n.id}>
        <span className="grow break">
          {n.body}
        </span>
        <button onClick={() => edit({
            id: n.id,
            body: n.body
          })}>Edit</button>
        <button onClick={() => saveNote({
            id: n.id,
            body: ''
          })}>Delete</button>
      </div>)}
      <div className="row">
        <input className="grow" aria-label="Personal note" maxLength={500} value={note.body} onChange={e => edit({
            ...note,
            body: e.target.value
          })} />
        <button disabled={!note.body} onClick={() => saveNote(note)}>Save note</button>
      </div>
    </section>
    <section className="card">
      <div className="row between">
        <h3>Audit trail</h3>
        <button onClick={() => {
            if (confirm('Erase all investigations, pip cleanup rules and receipts, saved searches, chat context, samples, notes, index entries, decisions and audit history? Your settings, credentials and usage counters will remain.')) run(async () => {
              await api('forget', {});
              clearChat?.();
              refresh(x => x + 1);
            });
          }}>Clear local history</button>
      </div>
      {data.usage.map(u => <p key={u.month}>{u.month} · {u.tokens} cloud tokens · USD {u.reserved.toFixed(4)} reserved</p>)}
      {events.map((e, i) => <details className="entry" key={i}>
        <summary>{label(e.kind)}　<small>
            {when(e.at)}
          </small></summary>
        <pre>
          {JSON.stringify({
              id: e.trace,
              ...e.data
            }, null, 2)}
        </pre>
      </details>)}
    </section>
  </>}
</>;
}
