import { useState } from 'react'
import { CheckCircle2, ChevronRight, Copy, LockKeyhole } from 'lucide-react'
import { api, bytes, Disk, name, Run, Totals, when } from './shared'

type AppUsage = {
  name: string
  size: number
  count: number
  categories: Totals
  sample_folder: string
  basis: string
}
type Candidate = { identity:string; path:string; modified:string; policy:string }
export type Group = { size:number; extension:string; count:number; files:Candidate[] }
export type Insights = {
  report:string
  indexed:number
  logical:number
  apps:AppUsage[]
  app_count:number
  unattributed:number
  categories:Totals
  groups:Group[]
  more_groups:boolean
}
type Comparison = {
  outcome:'identical'|'different'|'cancelled'|'timed_out'
  compared:number
  seconds:number
}

export function Applications({index,choose}:{index:Insights;choose:(app:string)=>void}) {
  const [selection,select]=useState(0)
  const app=index.apps[selection]
  if (!app) return <p>No known application paths in the current index. Try another investigation.</p>
  return <>
    <p>Showing {index.apps.length} of {index.app_count} likely apps · {bytes(index.unattributed)} unassigned. Folder names suggest ownership and can include shared files.</p>
    <div className="app-insights grid">
      <div className="app-list">
        {index.apps.map((x,i)=><button type="button" key={x.name} aria-pressed={i===selection}
          className={'stat '+(i===selection?'active':'')} onClick={()=>select(i)}>
          <div className="row"><span className="clip" title={x.name}>{x.name}</span><b>{bytes(x.size)}</b></div>
          <div className="bar"><div style={{width:100*x.size/(index.apps[0].size||1)+'%'}}/></div>
        </button>)}
      </div>
      <div className="findings">
        <div className="row between"><h3 className="break">{app.name}</h3><b>{bytes(app.size)}</b></div>
        <p>{app.count.toLocaleString()} indexed files · {app.basis}</p>
        <small className="break">{app.sample_folder}</small>
        {Object.entries(app.categories).sort((a,b)=>b[1]-a[1]).map(([cat,n])=>
          <div className="entry row between" key={cat}>{cat}<b>{bytes(n)}</b></div>)}
        <button className="inspect-app" onClick={()=>choose(app.name)}>Show indexed files <ChevronRight/></button>
      </div>
    </div>
  </>
}

export function canSelect(file:Candidate, ntfs:boolean, ids:string[]) {
  return ntfs && file.policy==='B' && (ids.length<2 || ids.includes(file.identity))
}

export function Outcome({result}:{result:Comparison}) {
  const message={
    identical:'The two files had identical bytes at comparison time.',
    different:'The contents differ. Comparison stopped at the first differing block.',
    cancelled:'Comparison cancelled. No conclusion.',
    timed_out:'Time limit reached. No conclusion. Review the comparison limits under Settings.'
  }[result.outcome]
  return <div className="entry" role="status">
    <b>{message}</b>
    <p>{bytes(result.compared)} read per file · {result.seconds.toFixed(2)} s. DiskGuardian made no changes.</p>
  </div>
}

export function PairReview({group,d,report,run,busy}:{
  group:Group;d:Disk;report:string;run:Run;busy:boolean
}) {
  const [ids,select]=useState<string[]>([])
  const [consent,allow]=useState(false)
  const [checking,pending]=useState(false)
  const [result,show]=useState<Comparison>()
  function toggle(id:string) {
    allow(false)
    show(undefined)
    select(ids.includes(id)?ids.filter(x=>x!==id):[...ids,id])
  }
  function compare() {
    if (!consent || ids.length!==2 || busy || checking) return
    pending(true)
    allow(false)
    show(undefined)
    run(async()=>{
      try {
        show(await api<Comparison>('duplicates/compare',{drive:d.drive,report,identities:ids,consent:true}))
      } finally {
        pending(false)
      }
    })
  }
  return <div className="pair-review">
    <p>Choose two supported personal files. Protected, unknown, linked and managed files are excluded from content checks.</p>
    {d.fs!=='NTFS' && <p>Comparisons need a local NTFS volume.</p>}
    {group.files.length<group.count && <small>Showing the first {group.files.length} indexed paths in this group.</small>}
    {group.files.map(file=>{
      const selected=ids.includes(file.identity)
      return <label key={file.identity} className={'candidate '+(selected?'marked':'')}>
        <input type="checkbox" checked={selected} onChange={()=>toggle(file.identity)}
          disabled={checking || !canSelect(file,d.fs==='NTFS',ids)} />
        <span className="grow break"><b>{name(file.path)}</b>
          <small>{file.path}</small><small>Modified {when(Number(file.modified)/1e9)}</small>
        </span>
        {file.policy!=='B' && <span className="pill"><LockKeyhole/> {file.policy}</span>}
      </label>
    })}
    {ids.length===2 && <div className="findings">
      <label className="toggle">
        <input type="checkbox" checked={consent} disabled={checking} onChange={e=>allow(e.target.checked)}/>
        I allow DiskGuardian to read these two files locally once, up to {bytes(group.size*2)} total.
      </label>
      <p>Comparison holds both files exclusively. No contents or fingerprints are stored or sent. Matching files may both be needed.</p>
      <div className="row wrap">
        <button className="primary" disabled={!consent||checking||busy} onClick={compare}>
          <CheckCircle2/> {checking?'Comparing…':'Compare contents'}
        </button>
        {checking && <button onClick={()=>run(()=>api('cancel',{}))}>Cancel comparison</button>}
      </div>
      {result && <Outcome result={result}/>}
    </div>}
  </div>
}

export function Duplicates({index,d,run,busy}:{index:Insights;d:Disk;run:Run;busy:boolean}) {
  const [selected,select]=useState<number|null>(null)
  return <>
    <p>{index.groups.length}{index.more_groups?'+':''} candidate groups. Matching size and extension are clues only. No automatic action is available.</p>
    {index.groups.map((group,i)=><div key={group.size+group.extension} className="entry">
      <button className="file row" aria-expanded={selected===i} onClick={()=>select(selected===i?null:i)}>
        <Copy/><span className="grow clip">{group.count} × {group.extension} · {name(group.files[0].path)}</span>
        <b>{bytes(group.size)} each</b><ChevronRight/>
      </button>
      {selected===i && <PairReview group={group} d={d} report={index.report} busy={busy} run={run}/>}
    </div>)}
  </>
}
