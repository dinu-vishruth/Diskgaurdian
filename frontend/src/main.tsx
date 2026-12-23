import { useState, useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { Activity, Archive, Target, Bell, ClipboardCheck, FolderOpen, History, LayoutDashboard, Moon, PanelLeft, Power, ScanSearch, Settings as Cog, ShieldCheck, Sparkles, Sun, X } from 'lucide-react';
import { api, bytes, Emblem, Overview, Page } from './shared';
import type { Focus } from './Folders';
import { BackgroundPanel, statusLabel } from './Background';
import { Cleanup } from './Cleanup';
import { Setup } from './Setup';
import { Dashboard, Assistant, Chat, Records, Explorer } from './views';
import { Planner, TransferProgress } from './Recovery';
import './app.css';
const pages: [Page, typeof Activity][] = [['Overview', LayoutDashboard], ['Storage explorer', FolderOpen], ['Recovery planner', Target], ['AI assistant', Sparkles], ['Approvals', ClipboardCheck], ['Cleanup', Archive], ['History', History], ['Settings', Cog]];
if (location.hash) {
  sessionStorage.setItem('guardian', location.hash.slice(1));
  history.replaceState(null, '', location.pathname);
}
function App() {
  const [data, set] = useState<Overview>(),
    [err, error] = useState(''),
    [saved, success] = useState('');
  const [page, to] = useState<Page>('Overview'),
    [selected, change] = useState(''),
    [preview, skip] = useState(false);
  const [chat, setChat] = useState<Chat[]>([]),
    [work, busy] = useState(0),
    [quit, stop] = useState(false);
  const [dark, theme] = useState(localStorage.getItem('theme') === 'dark');
  const [compact, rail] = useState(false);
  const [focus,setFocus]=useState<Focus>();
  const [category,setCategory]=useState('');
  const [active, track]=useState<string>();
  async function load() {
    set(await api<Overview>('overview'));
  }
  useEffect(() => {
    if (quit) return;
    const poll = () => load().catch(e => error(e.message));
    poll();
    const id = setInterval(poll, data?.job || data?.transfer || work ? 1200 : 12000);
    return () => clearInterval(id);
  }, [data?.job?.drive, data?.transfer?.id, work, quit]);
  const [controls,showControls]=useState(false);
  const [showLimits,openLimits]=useState(false);
  function nav(p: Page, section?: 'limits') {
    setCategory('');
    showControls(false);
    openLimits(section==='limits');
    error('');
    success('');
    to(p);
    if (p === 'Settings') skip(false);
    if (p === 'Overview' && !data?.settings) skip(true);
    window.scrollTo(0, 0);
  }
  async function run(fn: () => Promise<unknown>) {
    error('');
    busy(x => x + 1);
    try {
      await fn();
      await load();
    } catch (e: any) {
      error(e.message);
    } finally {
      busy(x => x - 1);
    }
  }
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    localStorage.setItem('theme', dark ? 'dark' : 'light');
  }, [dark]);
  if (quit) return <div className="empty">DiskGuardian stopped. You can close this tab.</div>;
  if (!data) return <div role="status" className="empty">
  <Emblem />
  {err || 'Opening DiskGuardian AI…'}
</div>;
  const s = data.settings;
  const unread = data.background.alerts.filter(a=>a.unread).length;
  function toggleControls(){
    showControls(x=>!x);
    window.scrollTo(0,0);
  }
  const transferID = active || data.transfer?.id;
  const setup = !s && !preview;
  const d = data.disks.find(x => x.drive === selected) ?? data.disks.find(x => x.limits) ?? data.disks[0];
  const props = {
    data,
    d,
    nav,
    run,
    change,
    focus: focus?.volume===d?.volume ? focus : undefined,
    setFocus,
    initialCategory:category,
    openCategory:(value:string)=>{nav('Storage explorer');setFocus(undefined);setCategory(value)}
  };
  const view = setup || page === 'Settings';
  const caption = setup ? 'Getting started' : page;
  return <div className={'shell ' + (compact ? 'compact' : '')}>
  <aside>
    <div className="brand">
      <Emblem />
      <span>DiskGuardian <em>AI</em></span>
    </div>
    <div className="group">WORKSPACE</div>
    <nav>
      {pages.map(([p, Icon]) => <button key={p} title={p} disabled={!s && p !== 'Settings' && p !== 'Overview'} onClick={() => nav(p)} className={(setup ? p === 'Settings' : page === p) ? 'current' : ''}>
        <Icon />
        <span>
          {p}
        </span>
        {p === 'Approvals' && data.pending > 0 && <em>
          {data.pending}
        </em>}
      </button>)}
    </nav>
    <div className="grow" />
    <div className="local">
      <ShieldCheck />
      <div>
        <b>
          {s?.provider === 'groq' ? 'Cloud opt-in' : 'Local privacy'}
        </b>
        <small>
          {s?.provider === 'groq' ? 'Aggregates only' : 'On-device storage'}
        </small>
      </div>
    </div>
    <button className="exit" title="Quit application" onClick={() => {
        if (confirm('Quit DiskGuardian and stop background monitoring?')) api('quit', {}).then(() => stop(true)).catch(e => error(e.message));
      }}>
      <Power />
      <span>Quit application</span>
    </button>
  </aside>
  <main>
    <header>
      <button aria-label="Toggle navigation" className="plain" onClick={() => rail(!compact)}>
        <PanelLeft />
      </button>
      <b>
        {caption}
      </b>
      <div className="grow" />
      <button className="status" disabled={!s} aria-expanded={controls} onClick={toggleControls} title="Monitoring controls">
        <i />{statusLabel(data.background)}
      </button>
      <button aria-label="Switch theme" className="plain" onClick={() => theme(!dark)}>
        {dark ? <Sun /> : <Moon />}
      </button>
      <button aria-label={'Notification history · '+unread+' unread'} aria-expanded={controls} className="plain bell" disabled={!s} onClick={toggleControls}>
        <Bell />{unread>0&&<span>{unread}</span>}
      </button>
    </header>
    <article>
      {(err || saved) && <div className={'notice sticky ' + (err ? 'error' : '')} role="status">
        <span className="grow">
          {err || saved}
        </span>
        <button className="plain" onClick={() => {
            error('');
            success('');
          }}>
          <X />
        </button>
      </div>}
      {controls&&s&&<BackgroundPanel status={data.background} settings={s} run={run} busy={!!(work||transferID||data.job)} close={()=>showControls(false)}/>}
      {transferID && <TransferProgress key={transferID} id={transferID}/>}
      {!active && work > 0 && <div role="status" className="loading">Working…</div>}
      {!setup && <div className="title row wrap">
        <h1 className="grow">
          {page === 'Overview' ? 'Storage overview' : page}
        </h1>
        {!view && s && page !== 'History' && page !== 'Approvals' && <>
          <select aria-label="Current drive" value={d?.drive || ''} onChange={e => {setFocus(undefined);change(e.target.value)}}>
            {data.disks.map(x => <option key={x.volume} value={x.drive}>{x.drive}: {x.limits ? '' : '· Preview'}</option>)}
          </select>
          <button className="primary" disabled={!d?.limits || !!data.job || work > 0} onClick={() => run(() => api('investigate', {
              drive: d!.drive
            }))}><ScanSearch /> Run investigation</button>
        </>}
      </div>}
      {s?.drives.filter(w => !data.disks.some(x => x.volume === w.volume && x.drive === w.drive)).map(w => <div key={w.drive} className="notice">{w.drive}: disconnected or replaced. Monitoring paused for this volume.</div>)}
      {data.job && <div className="notice" role="status">
        <Activity />
        <div className="grow">{data.job.reason==='compare' ?
          <>Comparing locally on {data.job.drive}: · {bytes(data.job.completed||0)} of {bytes(data.job.total||0)} per file</> :
          data.job.reason.startsWith('cache_')?<>Checking the pip cache on {data.job.drive}: · Local verification</> :
          <>Investigating {data.job.drive}: · Reading {data.job.reason==='folder'?'folder ':''}metadata</>}</div>
        <button onClick={() => run(() => api('cancel', {}))}>Cancel</button>
      </div>}
      {data.error && <div className="notice error">Investigation issue · {data.error}. Review History for details.</div>}
      {view ? <Setup limits={showLimits} key={String(!!s)} data={data} run={run} preview={() => {
          skip(true);
          nav('Overview');
        }} finish={() => {
          setFocus(undefined);setChat([]);
          change('');
          skip(true);
          nav('Overview');
          success('Preferences saved.');
        }} /> : page === 'Overview' ? <Dashboard {...props} /> : page === 'Storage explorer' ? <Explorer key={d?.volume + String(d?.reports[0]?.id)} {...props} /> : page === 'Recovery planner' ? <Planner key={d?.volume} {...props}/> : page === 'Cleanup' ? <Cleanup key={d?.volume} {...props}/> : page === 'AI assistant' ? d?.limits ? <Assistant key={d.volume+JSON.stringify(props.focus?.folder)} {...props} chat={chat} setChat={setChat} /> : <p>Select a monitored drive.</p> : <Records {...props} clearChat={()=>{setChat([]);setFocus(undefined)}} track={track} history={page === 'History'} />}
    </article>
  </main>
</div>;
}
createRoot(document.getElementById('root')!).render(<App />);
