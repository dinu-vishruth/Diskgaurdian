import {useEffect,useState} from 'react'
import {Archive, ShieldCheck, Timer, TriangleAlert} from 'lucide-react'
import {api, bytes, label, name, when, type Disk, type Overview, type Run} from './shared'

type Wheel={identity:string;package:string;version:string;path:string;modified:string;size:number}
type Preview={
  id:string;drive:string;volume:string;expires_at:number;entries:number
  wheels:Wheel[];excluded:Record<string,number>;limited:boolean
}
type Rule={id:string;drive:string;path:string;size:number;at:number;minimum_hours:number;active:boolean}
export type Receipt={
  id:string;drive:string;at:number;path:string;mode:'automatic'|'once'
  status:'verified'|'failed'|'uncertain'|'interrupted'|'executing'|'cancelled'
  before:number;after:number|null;target:number;shortfall:number|null
  size:number;verified_logical:number;observed_delta:number|null;issue:string|null
}
type State={rules:Rule[];receipts:Receipt[]}
type Mode='remove_once'|'authorize_identical'
type Decision={preview:string;identity:string;action:Mode;minimum_hours?:number;confirmed:true}

export function Outcome({r}:{r:Receipt}) {
  const verified=r.status==='verified'
  return <div className="cache-result">
    <div className="row between wrap">
      <b>{r.mode==='once'?'One-time review':'Automatic rule'} · {r.drive}:</b>
      <span className={'pill '+(verified?'HEALTHY':'ERROR')}>{label(r.status)}</span>
    </div>
    <p className="break">{r.path}</p>
    {verified?<div className="cache-metrics">
      <div><small>Verified logical removal</small><b>{bytes(r.verified_logical)}</b></div>
      <div><small>Observed free-space change</small><b>{r.observed_delta===null?'Unknown':(r.observed_delta>0?'+':'')+bytes(r.observed_delta)}</b></div>
      <div><small>Remaining to target</small><b>{r.shortfall===null?'Unknown':r.shortfall===0?'Target reached':bytes(r.shortfall)}</b></div>
    </div>:<p className="warn">{r.issue||(
      r.status==='executing'?'Verification in progress.':'Removal could not be confirmed. Inspect this path before retrying.'
    )}</p>}
    <small>{when(r.at)} · Free before {bytes(r.before)}{r.after!==null?' · Free after '+bytes(r.after):''} · Target {bytes(r.target)}</small>
    {verified&&<p>Other writes, compression and disk allocation can affect the observed change.</p>}
  </div>
}

export function CacheLog({receipts}:{receipts:Receipt[]}) {
  if(!receipts.length)return null
  return <section className="card">
    <h3>pip cache maintenance</h3>
    <p>Showing {receipts.length} recent attempts across all drives. Only verified removals count toward the logical total.</p>
    <b>{bytes(receipts.reduce((n,x)=>n+(x.status==='verified'?x.verified_logical:0),0))} logical removed</b>
    {receipts.map(r=><details key={r.id} className="entry">
      <summary>{when(r.at)} · {label(r.status)} · {name(r.path)}</summary>
      <Outcome r={r}/>
    </details>)}
  </section>
}

export function eligible(mode:Mode|undefined,confirmed:boolean,hours:string,expired:boolean){
  if(expired||!confirmed||!mode)return false
  return mode==='remove_once'||(/^[1-9]\d{0,4}$/.test(hours)&&Number(hours)<=87600)
}

export function CacheReview({wheel,preview,expired,blocked,decide,dismiss,cooldown}:{
  wheel:Wheel;preview:string;expired:boolean;blocked:boolean
  decide:(body:Decision)=>void;dismiss:()=>void;cooldown:number
}) {
  const [mode,choose]=useState<Mode>()
  const [hours,age]=useState('')
  const [confirmed,check]=useState(false)
  function select(m:Mode){choose(m);check(false)}
  const recurring=mode==='authorize_identical'
  return <div className="cache-review findings">
    <div className="row between wrap">
      <h3>Review one cached wheel</h3><span className="pill">B · Approval required</span>
    </div>
    <p className="break"><b>{wheel.path}</b></p>
    <small>Modified {when(Number(wheel.modified)/1e9)} · {bytes(wheel.size)} logical · File ID {wheel.identity}</small>
    <p>DiskGuardian found a wheel directory and a matching PyPI source record. The cache copy may be rebuilt on a future installation. Installed packages and the source record stay in place.</p>
    <p className="warn">Permanent removal bypasses the Recycle Bin. There is no undo. A rebuild may require internet access or build tools and can fail if the source disappears. Keep this file if you need it offline.</p>
    <fieldset disabled={blocked||expired}>
      <legend>Choose one permission</legend>
      <label className="toggle"><input type="radio" name="permission" checked={mode==='remove_once'} onChange={()=>select('remove_once')}/>Remove this file once now</label>
      <label className="toggle"><input type="radio" name="permission" checked={recurring} onChange={()=>select('authorize_identical')}/>Allow automatic removal under low storage</label>
      {recurring&&<>
        <p>Includes this wheel and identical rebuilds at this exact path on this volume. Each check must match both saved fingerprints. Only scheduled investigations at or below your trigger may run it. At most one wheel per {cooldown} minutes on this drive.</p>
        <label>Minimum age from creation and last change (hours)
          <input type="number" min="1" max="87600" step="1" value={hours} onChange={e=>{age(e.target.value);check(false)}}/>
        </label>
        <small>Choose 1–87,600 hours. The rule remains until revoked or suspended. Saving it makes no immediate removal.</small>
      </>}
      {mode&&<label className="toggle">
        <input type="checkbox" checked={confirmed} onChange={e=>check(e.target.checked)}/>
        {recurring?'I authorize local reads and permanent removal of this exact cache artifact and identical rebuilds under these conditions.':'I authorize permanent removal of the file shown above after revalidation.'}
      </label>}
    </fieldset>
    <div className="row wrap">
      <button className="destructive" disabled={blocked||!eligible(mode,confirmed,hours,expired)}
        onClick={()=>mode&&decide({preview,identity:wheel.identity,action:mode,confirmed:true,...(recurring?{minimum_hours:Number(hours)}:{})})}>
        {recurring?'Enable this rule':mode?'Remove once':'Choose a permission'}
      </button>
      <button onClick={dismiss} disabled={blocked}>Skip for now</button>
    </div>
  </div>
}

export function Rules({rules,revoke,busy}:{rules:Rule[];revoke:(id:string)=>void;busy:boolean}){
  return <section className="card">
    <div className="row between"><h3>Automatic pip rules</h3><span className="pill">{rules.filter(x=>x.active).length} active</span></div>
    {!rules.length?<p>No pip cleanup permissions saved. You can grant one after reviewing a wheel.</p>:
      <p>Rules across all drives. A failed attempt, interruption or change to protection or the watched drive can suspend a rule. Revoke it and review the file again to resume.</p>}
    {rules.map(x=><div className="row wrap entry" key={x.id}>
      <div className="grow break"><b>{x.active?'Active':'Suspended'} · {name(x.path)}</b>
        <small>{x.path}</small>
        <small>{bytes(x.size)} · Minimum age {x.minimum_hours} h · Saved {when(x.at)}</small>
      </div>
      <button disabled={busy} onClick={()=>revoke(x.id)}>Revoke</button>
    </div>)}
  </section>
}

export function Cleanup({d,data,run}:{d?:Disk;data:Overview;run:Run}) {
  const [state,set]=useState<State>()
  const [preview,show]=useState<Preview>()
  const [selected,pick]=useState<Wheel>()
  const [consent,allow]=useState(false)
  const [busy,lock]=useState(false)
  const [message,notice]=useState('')
  const [issue,warn]=useState('')
  const [receipt,result]=useState<Receipt>()
  const [expired,expire]=useState(false)
  const enabled=!!d?.limits&&d.fs==='NTFS'
  const blocked=busy||!!data.job||!!data.transfer
  useEffect(()=>{
    let live=true
    api<State>('maintenance').then(v=>{if(live){set(v);warn('')}}).catch(e=>{if(live)warn(e.message)})
    return ()=>{live=false}
  },[data.job?.id,d?.volume,data.settings?.monitoring])
  useEffect(()=>{
    expire(false)
    if(!preview)return
    const timer=setTimeout(()=>expire(true),Math.max(0,preview.expires_at*1000-Date.now()))
    return ()=>clearTimeout(timer)
  },[preview?.id])
  function action(task:()=>Promise<void>){
    if(blocked)return
    lock(true);notice('');warn('');result(undefined);allow(false)
    run(async()=>{
      try{await task()}finally{
        try{set(await api<State>('maintenance'))}finally{lock(false)}
      }
    })
  }
  function inspect(){
    if(!d||!enabled||!consent)return
    action(async()=>{
      show(undefined);pick(undefined)
      show(await api<Preview>('maintenance/preview',{drive:d.drive,volume:d.volume,allow_local_read:true}))
    })
  }
  function decide(body:Decision){
    action(async()=>{
      show(undefined);pick(undefined)
      const value=await api<Rule|Receipt>('maintenance/decide',body)
      if('status' in value)result(value)
      else notice('Rule enabled. No file was removed by this review.')
    })
  }
  function revoke(id:string){
    action(async()=>{
      show(undefined);pick(undefined)
      await api('maintenance/revoke',{id})
      notice('Rule revoked.')
    })
  }
  return <>
    <section className="card maintenance">
      <div className="row">
        <span className="tile"><Archive/></span>
        <div className="grow"><h3>pip wheel cache</h3>
          <small>Python packages · Default Windows cache · Local NTFS only</small>
        </div><span className="pill">Opt-in</span>
      </div>
      {enabled&&d?.limits?<div className="cache-metrics">
        <div><small>Free now</small><b>{bytes(d.free)}</b></div>
        <div><small>Automatic trigger</small><b>{bytes(d.limits[0])}</b></div>
        <div><small>Gap to recovery target</small><b>{bytes(Math.max(0,d.limits[1]-d.free))}</b></div>
      </div>:<p>Choose a monitored NTFS drive that contains the current user’s default pip cache.</p>}
      <p>Inspect up to 24 locally built wheels with matching public source records. This reads wheel bytes and origin metadata locally. Other caches, downloaded installers and personal folders are outside this permission.</p>
      <label className="toggle"><input type="checkbox" disabled={!enabled||blocked} checked={consent} onChange={e=>allow(e.target.checked)}/>
        Allow a one-time local inspection of the pip wheel cache on this drive.
      </label>
      <button className="primary" onClick={inspect} disabled={!enabled||blocked||!consent}><ShieldCheck/> Inspect cache</button>
      {!data.settings?.monitoring&&<small>Monitoring is off. Automatic rules are paused.</small>}
    </section>
    {issue&&<p role="alert">{issue}</p>}
    {message&&<div role="status" className="notice">{message}</div>}
    {receipt&&<section role="status" className="card"><Outcome r={receipt}/></section>}
    {preview&&<section className="card">
      <div className="row between wrap"><h3>{preview.wheels.length} reviewable wheels</h3>
        <small><Timer/> {expired?'Expired · Inspect again':'Single use · Expires '+when(preview.expires_at)}</small>
      </div>
      <p>{preview.entries} entries examined. {preview.limited?'Partial inspection due to resource or result limits.':''}</p>
      {Object.entries(preview.excluded).map(([key,n])=><span key={key} className="pill">{key} × {n} </span>)}
      {!preview.wheels.length&&<p>Nothing met the evidence and safety checks. No files were changed.</p>}
      {preview.wheels.map(x=><button key={x.identity} className={'file row '+(selected===x?'active':'')}
        disabled={blocked||expired} aria-pressed={selected===x} onClick={()=>pick(x)}>
        <span className="grow break"><b>{x.package} · {x.version}</b><small>{x.path}</small></span>
        <b>{bytes(x.size)}</b>
      </button>)}
      {selected&&<CacheReview key={selected.identity} wheel={selected} preview={preview.id} expired={expired} blocked={blocked}
        decide={decide} dismiss={()=>{pick(undefined);show(undefined)}} cooldown={data.settings?.cooldown}/>}
    </section>}
    {state&&<Rules rules={state.rules} revoke={revoke} busy={blocked}/>}
    <div className="notice"><TriangleAlert/><div><b>Separate index permission</b>
      <p>DiskGuardian’s own rebuildable index cleanup is {data.settings?.auto_index_cleanup?'enabled':'off'}. Change it under Settings → Protection. It never grants pip cleanup.</p>
    </div></div>
  </>
}
