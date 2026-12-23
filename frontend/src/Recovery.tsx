import { useEffect, useState, useRef } from 'react'
import { ArrowRight, ArrowRightLeft, CheckCircle2, File, HardDrive, Info, ShieldCheck, Target, TriangleAlert } from 'lucide-react'
import { api, bytes, label, name, when, type Proposal, type Run } from './shared'
import { PartialControls, RecoveryOutcome } from './PartialRecovery'
import type { Props } from './views'

export type Choice = {
  identity: string
  path: string
  destination: string
  size: number
  modified: string
  category: string
  suggested: boolean
  classification: 'B'
}

export type Plan = {
  id: string
  drive: string
  target: string
  source_volume: string
  target_volume: string
  source_free: number
  target_free: number
  goal: number
  gap: number
  trigger: number
  reserved: number
  budget: number
  suggested_bytes: number
  shortfall: number
  choices: Choice[]
  considered: number
  excluded: Record<string,number>
  limited: boolean
  expires_at: number
  investigation: string | null
}

export function impact(plan:Plan, identities:string[]) {
  const items = plan.choices.filter(x => identities.includes(x.identity))
  const amount = items.reduce((sum, x) => sum + x.size, 0)
  const after = plan.source_free + amount
  return {
    amount, after,
    remaining: Math.max(0, plan.goal - after),
    destination: plan.target_free - plan.reserved - amount,
    allowed: amount <= plan.budget && items.length > 0 && items.length === identities.length
  }
}

function Goal({ free, goal, added = 0 }: {free:number,goal:number,added?:number}) {
  const progress = Math.min(100, Math.max(0, free / goal * 100))
  const gain = Math.min(100 - progress, added / goal * 100)
  return <div className="goal">
    <div className="row between">
      <span><Target/> Free-space target</span>
      <b>{bytes(goal)}</b>
    </div>
    <div className="goal-bar" aria-hidden="true">
      <i style={{width: progress + '%'}}/>
      <i style={{width: gain + '%'}}/>
    </div>
    <div className="row between wrap">
      <small><i/>{bytes(free)} free now</small>
      {added > 0 && <small><i className="gain"/>+{bytes(added)} selected</small>}
      <b>{free+added >= goal ? added ? 'Projected to meet target' : 'Target met' : bytes(goal-free-added)+' short'}</b>
    </div>
  </div>
}

export function SelectionView({ plan, selected, select, queue, busy }: {
  plan:Plan, selected:string[], select:(ids:string[])=>void, queue:()=>void, busy:boolean
}) {
  const result = impact(plan,selected)
  const suggestions = plan.choices.filter(c=>c.suggested).map(c=>c.identity)
  const expired = Date.now()/1000 >= plan.expires_at
  return <>
    <section className="card plan-summary">
      <div>
        <h3><HardDrive/> Local Disk ({plan.drive}:)</h3>
        <Goal free={plan.source_free} goal={plan.goal} added={result.amount}/>
      </div>
      <div>
        <h3><ArrowRightLeft/> Destination ({plan.target}:)</h3>
        <dl className="space-breakdown">
          <dt>Currently free</dt><dd>{bytes(plan.target_free)}</dd>
          <dt>Other pending transfers</dt><dd>{bytes(plan.reserved)}</dd>
          <dt>Configured trigger</dt><dd>{plan.trigger ? bytes(plan.trigger) : 'Unmonitored'}</dd>
          <dt>Projected free after moves</dt><dd className={result.amount>plan.budget?'warn':''}>{bytes(result.destination)}</dd>
        </dl>
      </div>
    </section>
    <div className="notice">
      {plan.shortfall>0?<Info/>:<ShieldCheck/>}
      <div className="grow">
        <b>{!plan.gap?'The current target is already met.':!plan.budget?'No destination headroom available.':
          !plan.choices.length?'No eligible files found in this sample.':
          'Suggested set · '+suggestions.length+' file'+(suggestions.length===1?'':'s')+' · '+bytes(plan.suggested_bytes)}</b>
        {plan.gap>0&&<p>{plan.shortfall>0?
          'Even with the suggested set, the estimate falls '+bytes(plan.shortfall)+' short. Try another destination or investigate again.':
          'This set meets the goal with the fewest moves among the options below.'}</p>}
      </div>
      {!!suggestions.length&&<button disabled={busy||expired} onClick={()=>select(suggestions)}>Use suggested set</button>}
    </div>
    <section className="card">
      <div className="row between wrap">
        <h3>Review candidates</h3>
        <small>{plan.considered} indexed files checked · {plan.limited?'Limited preview':'Available sample'}</small>
      </div>
      <p>Logical sizes are estimates. Moving a file removes the original after verification and may break existing links. Destination folder permissions apply.</p>
      {!!Object.keys(plan.excluded).length&&<details className="coverage">
        <summary>Why files were excluded</summary>
        {Object.entries(plan.excluded).map(([k,v])=><div className="row between" key={k}><span>{k}</span><b>{v}</b></div>)}
      </details>}
      <div className="choices">
        {plan.choices.map(x=>{
          const checked=selected.includes(x.identity)
          return <label key={x.identity} className={'candidate '+(checked?'marked':'')}>
            <input type="checkbox" disabled={expired||busy} checked={checked} onChange={()=>select(checked?
              selected.filter(id=>id!==x.identity):[...selected,x.identity])}/>
            <File/>
            <span className="grow break">
              <b>{name(x.path)}</b>
              <small>{x.path}</small>
              <small>→ {x.destination}</small>
              <small>{x.category} · Modified {when(Number(x.modified)/1e9)} · B · Individual review</small>
            </span>
            <span className="file-cost">
              <b>{bytes(x.size)}</b>
              {x.suggested&&<small>Suggested</small>}
            </span>
          </label>
        })}
      </div>
      {!!plan.choices.length&&<div className="row wrap plan-actions">
        <div className="grow">
          <b>{selected.length} selected · {bytes(result.amount)} estimated recovery</b>
          {expired?<small className="warn">Preview expired. Build a fresh plan.</small>:result.amount>plan.budget?
            <small className="warn">Selection exceeds available headroom by {bytes(result.amount-plan.budget)}.</small>:
            <small>Preview expires {when(plan.expires_at)}. You’ll approve each exact move separately.</small>}
        </div>
        <button disabled={!selected.length||busy} className="plain" onClick={()=>select([])}>Clear</button>
        <button disabled={busy||expired||!result.allowed} className="primary" onClick={queue}>Send to Approvals <ArrowRight/></button>
      </div>}
    </section>
  </>
}

export function Planner({data,d,run,nav}:Props) {
  const destinations=data.disks.filter(x=>x.volume!==d?.volume&&x.fs.toUpperCase()==='NTFS')
  const pref=data.settings?.drives.find(w=>w.volume===d?.volume)
  const [target,choose]=useState(destinations.find(x=>x.volume===pref?.destination_volume&&x.drive===pref?.destination)?.drive||'')
  const [plan,show]=useState<Plan>()
  const [selected,select]=useState<string[]>([])
  const [busy,setBusy]=useState(false)
  const dest=destinations.find(x=>x.drive===target)
  const latest=d?.reports[0]
  if(!d?.limits)return <p>Select a monitored source drive to plan a recovery.</p>
  const goal=d.limits[1]
  const stale=plan&&(plan.target_volume!==dest?.volume||plan.source_volume!==d.volume||
    plan.investigation!==latest?.id||plan.goal!==goal)
  function preview(){
    if(!d||!dest)return
    setBusy(true)
    show(undefined)
    select([])
    run(async()=>{
      try {show(await api<Plan>('plans',{drive:d.drive,target:dest.drive,target_volume:dest.volume}))}
      finally {setBusy(false)}
    })
  }
  function queue(){
    if(!plan||!impact(plan,selected).allowed||busy)return
    setBusy(true)
    run(async()=>{
      try {
        await api('plans/queue',{id:plan.id,identities:selected})
        nav('Approvals')
      } finally {setBusy(false);show(undefined);select([])}
    })
  }
  return <>
    <section className="card plan-start">
      <div className="eyebrow">MOVE PREVIEW</div>
      <h2>{goal>d.free?'Find '+bytes(goal-d.free)+' for '+d.drive+':':'Free-space target met on '+d.drive+':'}</h2>
      <p>Use your latest local index to choose files for another drive. A preview never moves files.</p>
      {!plan&&<Goal free={d.free} goal={goal}/>}
      {d.fs.toUpperCase()!=='NTFS'?<p className="warn">Transfers require an NTFS source.</p>:
        !latest?<p>Run an investigation to collect file metadata first.</p>:
        !destinations.length?<p>Connect a second local NTFS drive to compare destinations.</p>:
        <div className="row wrap plan-pick">
          <label className="grow">Destination drive
            <select value={dest?.drive||''} disabled={busy} onChange={e=>{choose(e.target.value);show(undefined);select([])}}>
              <option value="">Choose a drive</option>
              {destinations.map(x=><option key={x.volume} value={x.drive}>{x.drive}: · {bytes(x.free)} free{x.volume===pref?.destination_volume?' · Preferred':''}</option>)}
            </select>
          </label>
          <button className="primary" disabled={!dest||busy||!!data.job||goal<=d.free} onClick={preview}>{plan?'Refresh preview':'Build preview'} <ArrowRight/></button>
        </div>}
      {latest&&<small>Latest pass {when(latest.at)} · {latest.complete?'Complete':'Partial coverage'} · Up to 24 choices from 1,000 indexed entries</small>}
    </section>
    {stale?<div className="notice">The scan or drive changed. Build a fresh preview.</div>:
      plan&&<SelectionView plan={plan} selected={selected} select={select} queue={queue} busy={busy}/>}
  </>
}

type Observation={path:string,state:string,size:number|null}
export type Inspection={
  id:string,phase:string,source:Observation,destination:Observation,partial:Observation|null,
  can_review_partial?:boolean
  guidance:string,verification:'unavailable'|'available'|'verified'|'mismatch'|'blocked'
}

export function Findings({result}: {result:Inspection}){
  const verified=result.verification==='verified'
  return <div className="findings" role="status">
    <div className="row"><b>Last checkpoint · {label(result.phase)}</b></div>
    {([['Source',result.source],['Destination',result.destination],['Temporary file',result.partial]] as const).map(([title,part])=>part&&
      <div className="entry" key={title}>
        <div className="row between"><b>{title}</b><span>{part.state==='matched'?(title==='Temporary file'?'File ID matches':'Metadata matches'):label(part.state)}{part.size!==null?' · '+bytes(part.size):''}</span></div>
        <small className="break">{part.path}</small>
      </div>)}
    <div className={'row integrity '+(result.verification==='mismatch'?'warn':'')}>
      {verified?<CheckCircle2/>:result.verification==='mismatch'?<TriangleAlert/>:<Info/>}
      <b>Content verification · {label(result.verification)}</b>
    </div>
    <p>{result.guidance}</p>
  </div>
}

export function TransferReview({operation:p,run,track,refresh}:{
  operation:Proposal, run:Run, track:(id?:string)=>void, refresh:()=>void
}){
  const [result,set]=useState<Inspection>()
  const [busy,working]=useState(false)
  function inspect(verify:boolean){
    if(verify&&!confirm('Read the full destination locally and compare SHA-256 with the approved transfer? This will not change either file.\n\n'+p.destination))return
    working(true)
    set(undefined)
    run(async()=>{
      try{set(await api<Inspection>('transfers/inspect',{id:p.id,verify}))}
      finally{working(false)}
    })
  }
  return <>
    {p.partial_recovery&&<RecoveryOutcome receipt={p.partial_recovery}/>}
    <div className="row wrap">
      <button disabled={busy} onClick={()=>inspect(false)}>Inspect transfer</button>
      {result?.verification==='available'&&<button onClick={()=>inspect(true)}>Verify destination contents</button>}
    </div>
    {result&&<Findings result={result}/>}
    {result?.can_review_partial&&p.partial_recovery?.status!=='verified'&&
      <PartialControls id={p.id} run={run} track={track} close={()=>{set(undefined);refresh()}}/>}
  </>
}

type Progress={id:string,phase:string,completed:number,total:number,cancelling:boolean}
export function TransferProgress({id}:{id:string}){
  const [status,set]=useState<Progress>()
  const [message,notice]=useState('')
  useEffect(()=>{
    let active=true
    let timer:number
    async function poll(){
      try{
        const value=await api<Progress|null>('transfers/current')
        if(active&&value?.id===id)set(value)
      }catch{if(active)notice('Progress unavailable. Check History before retrying.')}
      if(active)timer=window.setTimeout(poll,500)
    }
    poll()
    return ()=>{active=false;clearTimeout(timer)}
  },[id])
  async function cancel(){
    try{await api('transfers/cancel',{id});notice('Cancellation requested.')}
    catch(e){notice((e as Error).message)}
  }
  return <div className="notice transfer-progress" role="status">
    <div className="grow">
      <b>{status?.phase==='checking_partial'?'Comparing the original and temporary copy':status?label(status.phase):'Preparing transfer'}</b>
      {status&&<><progress aria-label="Current phase" max={status.total||1} value={status.completed}/>
      <small>{bytes(status.completed)} of {bytes(status.total)} in this phase</small></>}
      {message&&<p>{message}</p>}
    </div>
    <button disabled={!status||status.cancelling||status.phase==='finalizing'} onClick={cancel}>Cancel transfer</button>
  </div>
}

export function FinalReview({items, dismiss, approve}:{
  items:Proposal[], dismiss:()=>void, approve:()=>void
}){
  const ref=useRef<HTMLDialogElement>(null)
  const [removal,allow]=useState(false)
  const moves=items.filter(p=>p.action==='move').length
  useEffect(()=>{
    const dialog=ref.current
    dialog?.showModal()
    return ()=>dialog?.close()
  },[])
  return <dialog ref={ref} className="final-review" onCancel={dismiss} aria-labelledby="review-title">
    <div>
      <span className="eyebrow">ONE-TIME APPROVAL</span>
      <h2 id="review-title">Confirm {items.length} transfer{items.length===1?'':'s'}</h2>
      <p>{moves} moves · {items.length-moves} copies · {bytes(items.reduce((sum,p)=>sum+p.impact,0))} estimated source recovery</p>
    </div>
    <ol tabIndex={0} aria-label="Exact transfer list">
      {items.map(p=><li key={p.id}>
        <b className="break">{label(p.action)} · {name(p.item.path)}</b>
        <small>{bytes(p.item.size)} · Modified {when(Number(p.item.mtime_ns)/1e9)}</small>
        <p className="break">{p.item.path}</p>
        <p className="break">→ {p.destination}</p>
        <b>{p.action==='move'?'Remove original after verification':'Keep original'}</b>
      </li>)}
    </ol>
    <div>
      <p>Each transfer runs separately. If one stops, earlier transfers remain in place. Existing links may break.</p>
      {moves>0&&<label className="toggle">
        <input type="checkbox" checked={removal} onChange={e=>allow(e.target.checked)}/>
        I authorize removal of the originals for the {moves} listed move{moves===1?'':'s'} after verification.
      </label>}
      <div className="row wrap">
        <button onClick={dismiss}>Back to review</button>
        <button className="primary" disabled={!!moves&&!removal} onClick={approve}>Approve and run</button>
      </div>
    </div>
  </dialog>
}
