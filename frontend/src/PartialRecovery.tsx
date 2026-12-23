import {useEffect, useId, useState} from 'react'
import {CheckCircle2, ShieldCheck, TriangleAlert} from 'lucide-react'
import {api, bytes, label, when, type Run} from './shared'

type Action = 'finish_copy' | 'discard_partial'
export type PartialPreview = {
  id:string
  review:string
  expires_at:number
  source:string
  destination:string
  partial:string
  source_id:string
  partial_id:string
  modified:string
  source_size:number
  partial_size:number
  remaining:number
  budget:number
  can_finish:boolean
}
export type PartialReceipt = {
  id:string
  at:number
  status:'verified'|'failed'|'uncertain'|'cancelled'|'executing'|'interrupted'
  action:Action
  source_size:number
  partial_size:number
  verified_removed:number
  free_delta:number|null
  issue:string|null
}

export function RecoveryOutcome({receipt:r}:{receipt:PartialReceipt}) {
  const verified=r.status==='verified'
  const copy=r.action==='finish_copy'
  return <div className="findings partial-outcome" role="status">
    <div className="row between wrap">
      <h3>{verified?<CheckCircle2/>:<TriangleAlert/>}Temporary file · {copy?'Finish as copy':'Discard partial'}</h3>
      <span className={'pill '+(verified?'HEALTHY':'ERROR')}>{label(r.status)}</span>
    </div>
    {verified?<p>{copy?'Verified '+bytes(r.source_size)+' copy. Original retained. No source space was freed.':
      'Removed '+bytes(r.verified_removed)+' of temporary data. Original retained.'}</p>:
      <p>{r.issue||(r.status==='executing'?'Verification in progress.':'Inspect both drives before trying again. No action will restart automatically.')}</p>}
    <small>{when(r.at)}{verified&&r.free_delta!==null?' · Observed destination free-space change '+(r.free_delta>0?'+':'')+bytes(r.free_delta):''}</small>
  </div>
}

export function mayRecover(p:PartialPreview,action:Action|undefined,consent:boolean,now:number) {
  return consent && now<p.expires_at && (action==='discard_partial'||(action==='finish_copy'&&p.can_finish))
}

export function PartialReview({preview:p,busy,decide,dismiss}:{
  preview:PartialPreview
  busy:boolean
  decide:(action:Action)=>void
  dismiss:()=>void
}){
  const [choice,choose]=useState<Action>()
  const [consent,check]=useState(false)
  const [expired,expire]=useState(()=>Date.now()/1000>=p.expires_at)
  const group=useId()
  useEffect(()=>{
    const timer=window.setTimeout(()=>expire(true),Math.max(0,p.expires_at*1000-Date.now()))
    return ()=>clearTimeout(timer)
  },[p.expires_at])
  function select(action:Action){choose(action);check(false)}
  const discard=choice==='discard_partial'
  return <section className="findings cache-review partial-review">
    <div className="row between wrap">
      <h3><ShieldCheck/>Review temporary file</h3>
      <span className="pill">B · One-time approval</span>
    </div>
    <p>All {bytes(p.partial_size)} in the temporary file matched the beginning of the original. Both options keep the original.</p>
    <div className="cache-metrics">
      <div><small>Already copied</small><b>{bytes(p.partial_size)}</b></div>
      <div><small>Remaining to copy</small><b>{bytes(p.remaining)}</b></div>
      <div><small>Destination allowance</small><b>{bytes(p.budget)}</b></div>
    </div>
    <div className="entry break">
      <b>Original · {bytes(p.source_size)}</b><p>{p.source}</p><small>File ID {p.source_id}</small>
    </div>
    <div className="entry break">
      <b>Temporary file</b><p>{p.partial}</p><small>Modified {when(Number(p.modified)/1e9)} · File ID {p.partial_id}</small>
    </div>
    <div className="entry break"><b>Final copy location</b><p>{p.destination}</p></div>
    <fieldset disabled={busy||expired}>
      <legend>Choose one action</legend>
      <label className="toggle">
        <input type="radio" name={group} checked={choice==='finish_copy'} disabled={!p.can_finish} onChange={()=>select('finish_copy')}/>
        <span>Finish as copy<small>Write any remaining bytes, verify the entire copy and finalize without overwriting. Existing links still point to the original.</small></span>
      </label>
      {!p.can_finish&&<p className="warn">Check destination capacity and pending reservations before trying to finish. You can leave the temporary file in place.</p>}
      <label className="toggle">
        <input type="radio" name={group} checked={discard} onChange={()=>select('discard_partial')}/>
        <span>Discard only this temporary file<small>Permanent removal bypasses the Recycle Bin. No undo. A new transfer would start from the beginning.</small></span>
      </label>
      {choice&&<label className="toggle">
        <input type="checkbox" checked={consent} onChange={e=>check(e.target.checked)}/>
        {discard?'I approve rechecking both files and permanently removing the temporary file shown above.':
          'I approve rechecking both files and finishing this copy at the location shown above.'}
      </label>}
    </fieldset>
    <div className="row wrap">
      <button className={discard?'destructive':'primary'} disabled={busy||expired||!mayRecover(p,choice,consent,Date.now()/1000)}
        onClick={()=>choice&&decide(choice)}>{discard?'Permanently discard partial':choice?'Finish verified copy':'Choose an action'}</button>
      <button disabled={busy} onClick={dismiss}>Leave both files</button>
      <small>{expired?'Expired · Inspect again':'Single use · Expires '+when(p.expires_at)}</small>
    </div>
  </section>
}

export function PartialControls({id,run,track,close}:{
  id:string
  run:Run
  track:(id?:string)=>void
  close:()=>void
}){
  const [busy,lock]=useState(false)
  const [preview,show]=useState<PartialPreview>()
  const [consent,allow]=useState(false)
  function submit(action?:Action){
    if(busy||(!action&&!consent)||(action&&!preview))return
    lock(true)
    allow(false)
    track(id)
    run(async()=>{
      let done=false
      try{
        if(action&&preview){
          await api<PartialReceipt>('transfers/partial/decide',{id,review:preview.review,action,confirmed:true})
          done=true
        }else{
          show(await api<PartialPreview>('transfers/partial/preview',{id,allow_local_read:true}))
        }
      }finally{
        lock(false)
        track(undefined)
        if(done||action)close()
      }
    })
  }
  if(preview)return <PartialReview key={preview.review} preview={preview} busy={busy} decide={submit} dismiss={close}/>
  return <div className="partial-consent">
    <label className="toggle">
      <input type="checkbox" checked={consent} disabled={busy} onChange={e=>allow(e.target.checked)}/>
      Allow a one-time local read of the full original and the temporary file shown above for comparison.
    </label>
    <button className="primary" disabled={!consent||busy} onClick={()=>submit()}>Compare temporary file</button>
  </div>
}
