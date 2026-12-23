import {useEffect, useState} from 'react'
import {ChevronRight, FolderOpen, Sparkles} from 'lucide-react'
import {api, bytes, when, type Totals} from './shared'

export type FolderRef = {report:string; anchor:string|null; depth:number}
export type Focus = {volume:string; path:string; folder:FolderRef}
type Crumb = {name:string; ref:FolderRef}
type Child = Crumb & {count:number; size:number; growth?:number|null; since?:number|null}
export type FolderView = {
  path:string; crumbs:Crumb[]; size:number; count:number; direct_count:number; direct_size:number
  children:Child[]; folder_count:number; categories:Totals
}
export const pageSize=50
type Tile = {name:string; size:number; child?:Child; direct?:boolean}
type Box = Tile & {x:number;y:number;w:number;h:number}

// Split the longest edge near half of the remaining area. Zero-byte entries stay in the list.
export function layout(tiles:Tile[],x=0,y=0,w=100,h=50):Box[] {
  const entries=tiles.filter(t=>t.size>0)
  if(!entries.length)return []
  if(entries.length===1)return [{...entries[0],x,y,w,h}]
  const total=entries.reduce((n,t)=>n+t.size,0)
  let cut=1, sum=entries[0].size
  while(cut<entries.length-1 && sum+entries[cut].size/2<total/2)sum+=entries[cut++].size
  const a=entries.slice(0,cut), b=entries.slice(cut)
  const split=(w>=h?w:h)*sum/total
  return w>=h
    ? [...layout(a,x,y,split,h),...layout(b,x+split,y,w-split,h)]
    : [...layout(a,x,y,w,split),...layout(b,x,y+split,w,h-split)]
}

export function FolderMap({view,open,here}:{view:FolderView;open:(ref:FolderRef)=>void;here:()=>void}) {
  const tiles:Tile[]=view.children.slice(0,8).map(child=>({child,name:child.name,size:child.size}))
  tiles.push({direct:true,name:'Files here',size:view.direct_size})
  const rest=view.size-tiles.reduce((n,t)=>n+t.size,0)
  if(rest>0)tiles.push({name:'Other folders',size:rest})
  const boxes=layout(tiles.sort((a,b)=>b.size-a.size))
  if(!boxes.length)return <p>No indexed bytes here. Empty files may still be listed.</p>
  return <div className="folder-map" role="group" aria-label="Indexed logical size by folder">
    {boxes.map(({name,size,x,y,w,h,child,direct},i)=>{
      const caption=(child?'Folder · ':'')+name+' · '+bytes(size)
      const style={left:x+'%',top:2*y+'%',width:w+'%',height:2*h+'%'}
      const content=<>{w>11&&h>6&&<b className="clip" dir="auto">{name}</b>}{w>11&&h>11&&<span>{bytes(size)}</span>}</>
      return child||direct
        ? <button style={style} title={caption} aria-label={caption} key={i} onClick={()=>child?open(child.ref):here()}>{content}</button>
        : <div style={style} title={caption} key={i}>{content}</div>
    })}
  </div>
}

export function Pager({offset,more,go,noun}:{offset:number;more:boolean;go:(v:number)=>void;noun:string}) {
  if(!offset&&!more)return null
  return <div className="row wrap pager">
    <button disabled={!offset} onClick={()=>go(offset-pageSize)}>Previous {noun}</button>
    <small>Page {1+offset/pageSize}</small>
    <button disabled={!more} onClick={()=>go(offset+pageSize)}>Next {noun}</button>
  </div>
}

export function Folders({drive,folder,open,here,ask,loaded}:{
  drive:string;folder:FolderRef;open:(ref:FolderRef)=>void;here:()=>void;ask:(path:string)=>void;loaded:(path:string)=>void
}) {
  const [offset,page]=useState(0)
  const [view,set]=useState<FolderView>()
  const [issue,warn]=useState('')
  useEffect(()=>{
    let active=true
    set(undefined);warn('')
    api<FolderView>('folders',{drive,folder,offset}).then(x=>{if(active){set(x);loaded(x.path)}})
      .catch(e=>{if(active)warn(e.message)})
    return ()=>{active=false}
  },[drive,folder,offset,loaded])
  if(issue)return <p role="alert">{issue}</p>
  if(!view)return <p role="status">Reading indexed folders…</p>
  return <div className="directory">
    <div className="row wrap crumbs" role="group" aria-label="Folder path">
      {view.crumbs.map(({name,ref},i)=>i===view.crumbs.length-1
        ? <b className="break" aria-current="location" key={i}><bdi>{name}</bdi></b>
        : <button className="plain break" key={i} onClick={()=>open(ref)}><bdi>{name}</bdi><ChevronRight/></button>)}
    </div>
    <div className="row wrap between">
      <div>
        <h2>{bytes(view.size)}</h2>
        <small>{view.count.toLocaleString()} indexed files including descendants · {view.folder_count.toLocaleString()} subfolders at this level</small>
      </div>
      <button onClick={()=>ask(view.path)}><Sparkles/> Ask about this folder</button>
    </div>
    <p>Area shows logical bytes in this scan cycle. Coverage may be partial. Open a folder below to explore it.</p>
    <div className="folder-split">
      <FolderMap view={view} open={open} here={here}/>
      <div className="folder-list" role="group" aria-label="Folders and direct files">
        <button className="row" onClick={here}><FolderOpen/><span className="grow clip">Files here ({view.direct_count})</span>{bytes(view.direct_size)}</button>
        {view.children.map(x=><button className="row" key={x.name} onClick={()=>open(x.ref)}>
          <FolderOpen/><span className="grow clip"><bdi title={x.name}>{x.name}</bdi>
            <small>{x.count} files{x.growth?' · Direct +'+bytes(x.growth)+(x.since?' since '+when(x.since):''):''}</small>
          </span>{bytes(x.size)}<ChevronRight/>
        </button>)}
      </div>
    </div>
    <small>Up to eight folders on this page are mapped separately. The “Other folders” tile groups the remaining subfolders. Growth covers direct files only.</small>
    <Pager offset={offset} more={offset+view.children.length<view.folder_count} go={page} noun="folders"/>
  </div>
}
