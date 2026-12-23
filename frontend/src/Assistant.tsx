import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { ArrowUpRight, Bookmark, ChevronRight, Send, Sparkles, X } from 'lucide-react'
import { api, bytes, label, when, type Disk, type Page, type Run } from './shared'
import type { Props } from './views'

type Criteria = {intent:string;period:string|null;limit:number;video:boolean}
type Search = {id:string;title:string;at:number;criteria:Criteria}
type Evidence = {
  name:string
  status:string
  origin:string
  rows:[string,string|number][]
  seconds:number
}
type Usage = {rounds:number;attempts:number;seconds:number;tokens:number;reserved_usd:number;issue:string|null}
type ProviderTest = {model:string;provider:string;ready:boolean;status:string;seconds:number;tokens:number;reserved_usd:number}
export type Chat = {
  scope?:string
  folder?:string|null
  id:string
  drive:string
  volume:string
  report:string|null
  question:string
  message:string
  evidence:Evidence[]
  source:string
  step:{page:Page;advice:string;basis:string}
  suggestions:string[]
  savable:boolean
  contextual:boolean
  criteria:Criteria
  inference:Usage
}

const starters=[
  'Why is this drive filling up?', 'What grew this week?', 'Show the top 5 largest videos',
  'When will my drive run out of space?', 'Which app uses the most storage?', 'Find duplicate videos', 'Show development caches',
  'What did previous transfers recover?', 'Suggest files to move'
]

function usage(u:Usage|ProviderTest) {
  return u.tokens+' tokens · '+u.seconds.toFixed(2)+' s'+(u.reserved_usd>0?' · $'+u.reserved_usd.toFixed(6)+' reserved':'')
}

const issues:Record<string,string>={
  unreachable:'The model server could not be reached.',
  model_unavailable:'The configured model is unavailable. Review model selection in Settings.',
  timeout:'The provider timed out.',
  authentication:'The provider rejected the credentials.',
  missing_credential:'Add the API key in Settings.',
  denied_tool:'The model requested an unauthorized tool. The plan was rejected.',
  no_tool_call:'The model did not return the requested diagnostic.',
  invalid_response:'The model response failed validation.',
  token_limit:'The token allowance was exhausted.',
  budget_limit:'The monthly cloud allowance has insufficient room.',
  rate_limited:'The provider rate limit was reached. Try again later.'
}

export function ModelCheck({provider,model,run}:{provider:string;model:string;run:Run}) {
  const [result,set]=useState<ProviderTest>()
  const [busy,lock]=useState(false)
  const [confirmed,confirm]=useState(false)
  if(!provider||provider==='offline') return <p>Offline mode uses local measurements. Choose a model in Settings to add diagnostic tools.</p>
  function test() {
    if(!confirmed||busy)return
    lock(true)
    set(undefined)
    confirm(false)
    run(async()=>{
      try {set(await api<ProviderTest>('provider/test',{provider,model,confirmed:true}))}
      finally {lock(false)}
    })
  }
  return <details className="entry">
    <summary>Check saved model · {model}</summary>
    <p>Request a diagnostic plan using synthetic input. No disk information is sent.</p>
    <label className="toggle">
      <input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>confirm(e.target.checked)}/>
      {provider==='groq'?'Allow a billable Groq test within my saved limits.':'Allow the local Ollama model to load for this test.'}
    </label>
    <button className="inspect-app" disabled={!confirmed||busy} onClick={test}>{busy?'Testing…':'Test saved model'}</button>
    {result&&<div role="status" className="entry">
      <b>{result.ready?'Valid diagnostic plan received':issues[result.status]||'Model check failed.'}</b>
      <small>{usage(result)}</small>
    </div>}
  </details>
}

export function criteriaText(x:Criteria) {
  return [label(x.intent),x.period?'Last '+x.period:'',x.video?'Videos':'','Up to '+x.limit+' rows per tool'].filter(Boolean).join(' · ')
}

export function recentTurn(chat:Chat[],d:Disk) {
  return chat.filter(m=>m.drive===d.drive&&m.volume===d.volume).at(-1)
}

export function Reply({m,fresh,save,go}:{m:Chat;fresh:boolean;save:()=>void;go:(p:Page)=>void}) {
  return <div className="answer">
    <div className="bubble">{m.drive}: {m.question}</div>
    <div className="row wrap">
      <small>{m.contextual?'Follow-up · ':''}{criteriaText(m.criteria)}</small>
      <span className="grow"/>
      {fresh&&m.savable&&<button className="plain" onClick={save}><Bookmark/> Save search</button>}
    </div>
    <p className="break">{m.message}</p>
    <small>{m.source} · {m.evidence.length} tools{m.inference.rounds>0?' · '+m.inference.rounds+' planning rounds · '+m.inference.attempts+' requests · '+usage(m.inference):''}</small>
    {m.inference.issue&&<p className="warn">{issues[m.inference.issue]||'Provider unavailable.'} Showing local evidence.</p>}
    {m.evidence.map((e,i)=><details open={i===0||e.origin==='model'} key={e.name}>
      <summary>{label(e.name)} · {label(e.status)} · {e.origin==='model'?'Model selected':e.origin==='adaptive'?'Follow-up check':'Requested'} · {(1000*e.seconds).toFixed(1)} ms</summary>
      {!e.rows.length&&<p>No evidence available for this check.</p>}
      {e.rows.map(([k,v])=><div key={k} className="row between evidence">
        <span className="break">{k}</span><b>{typeof v==='number'?bytes(v):v}</b>
      </div>)}
    </details>)}
    {fresh?<div className="chat-next row wrap">
      <div className="grow"><small>Suggested next step · {label(m.step.basis)}</small><p>{m.step.advice}</p></div>
      <button onClick={()=>go(m.step.page)}>{m.step.page}<ChevronRight/></button>
    </div>:<small>Earlier report · Ask again to use the latest observations.</small>}
  </div>
}

export function Assistant({nav,d,data,run,chat,setChat,focus,setFocus}:Props&{
  chat:Chat[];setChat:Dispatch<SetStateAction<Chat[]>>
}) {
  const [text,type]=useState('')
  const [thinking,busy]=useState(false)
  const [saved,store]=useState<Search[]>([])
  const [editing,edit]=useState<{turn?:string;id?:string;title:string}>()
  const [issue,warn]=useState('')
  const [status,notice]=useState('')
  const [standalone,reset]=useState(false)
  const latest=useRef<HTMLDivElement>(null)
  const newest=chat.at(-1)
  useEffect(()=>{
    if(newest?.volume===d?.volume) latest.current?.scrollIntoView({block:'start'})
  },[newest?.id,d?.volume])
  const settings=data.settings
  useEffect(()=>{
    if(!d||focus)return
    let active=true
    api<Search[]>('searches?drive='+d.drive).then(items=>{if(active)store(items)}).catch(e=>{if(active)warn(e.message)})
    return ()=>{active=false}
  },[d?.volume,d?.drive,focus])
  if(!d||!settings)return <p>Choose a monitored drive.</p>
  const {drive,volume}=d
  const scope=JSON.stringify(focus?.folder)
  const shown=chat.filter(m=>m.drive===drive&&m.volume===volume&&m.scope===scope)
  const last=recentTurn(shown,d)
  const report=d.reports[0]?.id||null
  if(focus&&focus.folder.report!==report)return <section className="card">
    <p role="alert">This folder selection expired after the index changed. Select a folder in the latest report to continue.</p>
    <div className="row wrap"><button onClick={()=>{setFocus?.(undefined);nav('Storage explorer')}}>Browse latest report</button>
    <button onClick={()=>setFocus?.(undefined)}>Exit folder mode</button></div>
  </section>
  const current=last&&last.report===report?last:undefined
  function ask(question:string,search?:string) {
    if(thinking||!question.trim())return
    busy(true)
    notice('')
    edit(undefined)
    run(async()=>{
      try {
        const body=search?{drive,search}:{drive,text:question,folder:focus?.folder,previous:standalone?undefined:current?.id}
        const result=await api<Chat>('ask',body)
        setChat(chat=>[...chat,{...result,question,drive,volume,scope}].slice(-20))
        type('')
        reset(false)
      } finally {busy(false)}
    })
  }
  function mutate(action:'save'|'rename'|'delete',id?:string) {
    if(action==='delete'&&!confirm('Delete this saved search?'))return
    run(async()=>{
      if(action==='save')await api('searches',{drive,title:editing?.title,turn:editing?.turn})
      else await api('searches/edit',{drive,id,action,title:action==='rename'?editing?.title:undefined})
      edit(undefined)
      store(await api<Search[]>('searches?drive='+drive))
      notice(action==='delete'?'Search deleted.':'Search saved on this PC.')
      warn('')
    })
  }
  return <section className="card assistant">
    <div className="row wrap">
      <span className="tile"><Sparkles/></span>
      <div className="grow">
        <h3>Ask DiskGuardian</h3>
        <small>{focus?'Local folder mode':settings.provider} · Read-only tools · {drive}: · Chat stays in this tab</small>
      </div>
      <button disabled={thinking} onClick={()=>run(async()=>{
        await api('chat/clear',{})
        setChat([]);type('');edit(undefined);reset(false);notice('Cleared chat for all drives in this tab.')
      })}>Clear chat</button>
    </div>
    {focus?<div className="notice wrap">
      <div className="grow break"><b><bdi>{focus.path}</bdi></b>
        <p>Includes subfolders. Uses indexed metadata only. No model requests or saved searches.</p>
      </div>
      <button onClick={()=>nav('Storage explorer')}>View folder</button>
      <button disabled={thinking} onClick={()=>setFocus?.(undefined)}>Exit folder mode</button>
    </div>:<>
    <ModelCheck key={settings.provider+settings.model} provider={settings.provider} model={settings.model} run={run}/>
    <details className="entry" open={!!saved.length&&!shown.length}>
      <summary>Saved searches · {saved.length}</summary>
      <p>Save a label and filters for this drive. Each run uses current evidence. No transcript or approval is saved.</p>
      {saved.map(x=><div key={x.id} className="row entry wrap">
        <div className="grow break"><b>{x.title}</b><small>{criteriaText(x.criteria)} · {when(x.at)}</small></div>
        <button disabled={thinking} onClick={()=>ask(x.title,x.id)}>Run</button>
        <button onClick={()=>edit({id:x.id,title:x.title})}>Rename</button>
        <button onClick={()=>mutate('delete',x.id)}>Delete</button>
      </div>)}
    </details></>}
    {issue&&<p role="alert">{issue}</p>}
    {status&&<p role="status">{status}</p>}
    {!shown.length&&<div className="suggestions">
      <h2>What would you like to investigate?</h2>
      {(focus?['Show the largest folders','Show the largest files','Show the oldest modified files','What grew here?','Which app uses the most storage?','Show development caches','Suggest files to move']:starters).map(s=><button key={s} disabled={thinking} onClick={()=>ask(s)}>{s}<ArrowUpRight/></button>)}
    </div>}
    {shown.map(m=><div className="chat-turn" ref={m.id===last?.id?latest:undefined} key={m.id}><Reply m={m} fresh={m.report===report} save={()=>edit({turn:m.id,title:label(m.criteria.intent)})} go={nav}/></div>)}
    {editing&&<div className="chat-next">
      <label>Private search label<input autoFocus maxLength={60} value={editing.title} onChange={e=>edit({...editing,title:e.target.value})}/></label>
      <p>The label and search filters are retained locally for up to {settings.retention} days.</p>
      <div className="row">
        <button disabled={!editing.title.trim()} onClick={()=>mutate(editing.id?'rename':'save',editing.id)}>Save</button>
        <button onClick={()=>edit(undefined)}><X/> Cancel</button>
      </div>
    </div>}
    {thinking&&<p role="status">Checking local evidence and diagnostic limits…</p>}
    {!thinking&&current&&!standalone&&<div className="row wrap follow-ups">
      {current.suggestions.map(x=><button key={x} onClick={()=>ask(x)}>{x}<ArrowUpRight/></button>)}
      <button className="plain" onClick={()=>reset(true)}>Start a new topic</button>
    </div>}
    <form className="row" onSubmit={e=>{e.preventDefault();ask(text)}}>
      <input className="grow" aria-label="Question" placeholder={current&&!standalone?'Ask a follow-up or a new question…':'Ask about your storage…'}
        value={text} disabled={thinking} onChange={e=>type(e.target.value)} maxLength={1500}/>
      <button className="primary" disabled={thinking||!text.trim()}><Send/> Send</button>
    </form>
  </section>
}
