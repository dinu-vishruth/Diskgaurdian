import {useState} from 'react'
import {Bell, Clock3, Pause, Play, RefreshCw, X} from 'lucide-react'
import {api, bytes, when, type Run, type Settings} from './shared'

type Alert = {
  id:string; at:number; drive:string; message:string; free:number|null; trigger:number|null
  delivery:'history'|'submitted'|'failed'|'unknown'; unread:boolean
}
export type BackgroundStatus = {
  mode:'preview'|'manual'|'monitoring'
  last_check:number|null; next_check:number|null
  scans_until:number|null; alerts_until:number|null
  quiet:boolean; battery_hold:boolean
  tray:'available'|'off'|'unavailable'
  alerts:Alert[]
}

const delivery={
  submitted:'Submitted to Windows',
  failed:'Windows request failed',
  history:'In app only',
  unknown:'Delivery unknown'
}

export function statusLabel(status:BackgroundStatus) {
  if(status.mode==='preview')return 'Preview mode'
  if(status.mode==='manual')return 'Manual mode'
  if(status.scans_until||status.battery_hold)return 'Scans paused'
  return 'Monitoring on'
}

export function BackgroundPanel({status:b,settings:s,run,busy,close}:{
  status:BackgroundStatus;settings:Settings;run:Run;busy:boolean;close:()=>void
}) {
  const [minutes,duration]=useState(60)
  const [onlyNew,filter]=useState(false)
  const unread=b.alerts.filter(a=>a.unread)
  const shown=onlyNew?unread:b.alerts
  const active=b.mode==='monitoring'
  function pause(target:'scans'|'alerts',resume:boolean){
    run(()=>api('background/pause',{target,minutes:resume?0:minutes}))
  }
  return <section className="card background-panel" id="background-panel" aria-label="Background monitoring and notifications">
    <div className="row between">
      <h2>Background monitoring</h2>
      <button className="plain" onClick={close} aria-label="Close monitoring panel"><X/></button>
    </div>
    <div className="monitor-grid">
      <div>
        <h3><Clock3/> Capacity checks</h3>
        <p>{active?'Every '+s.interval+' min · '+(s.daily?'Daily investigation at '+s.daily:'No daily investigation'):'Manual mode'}</p>
        <div className="check-times">
          <small>Last check</small><b>{b.last_check?when(b.last_check):'No retained check'}</b>
          <small>Next check</small><b>{active?(b.next_check?when(b.next_check):'Waiting for scheduler'):'Off'}</b>
        </div>
        <button disabled={busy} onClick={()=>run(()=>api('background/check',{}))}><RefreshCw/> Check capacity only</button>
        <small>Records free space on configured drives. No scan, model request or cleanup.</small>
      </div>
      <div>
        <div className="row between wrap">
          <h3>Temporary controls</h3>
          {active&&<select aria-label="Pause duration" value={minutes} onChange={e=>duration(Number(e.target.value))}>
            <option value={15}>15 minutes</option><option value={60}>1 hour</option><option value={240}>4 hours</option><option value={1440}>24 hours</option>
          </select>}
        </div>
        {active?<div className="timer-list">
          <div className="row wrap">
            <div className="grow"><b>Automatic scans and maintenance</b>
              <small>{b.scans_until?'Paused until '+when(b.scans_until):'Follows your schedule and policies'}</small>
              {b.battery_hold&&<small>Battery saver is deferring scans.</small>}
            </div>
            <button disabled={busy} onClick={()=>pause('scans',!!b.scans_until)}>{b.scans_until?<><Play/> Resume scans</>:<><Pause/> Pause scans</>}</button>
          </div>
          <div className="row wrap">
            <div className="grow"><b>Storage alerts</b>
              <small>{!s.notifications?'Off in Settings':b.alerts_until?'Muted until '+when(b.alerts_until):'Enabled'}</small>
              {b.quiet&&<small>Quiet hours active · {s.quiet_start} – {s.quiet_end}</small>}
            </div>
            {s.notifications&&<button disabled={busy} onClick={()=>pause('alerts',!!b.alerts_until)}>{b.alerts_until?'Resume alerts':'Mute alerts'}</button>}
          </div>
          <small>Both timers keep capacity checks running. Missed work is reconsidered on the next scheduled check.</small>
        </div>:<p>Enable monitoring in Settings to schedule checks and alerts.</p>}
        <small>Tray · {b.tray==='available'?'Right-click for quick controls':b.tray==='off'?'Off':'Unavailable'} · Start with Windows {s.startup?'on':'off'}</small>
      </div>
    </div>
    <div className="row wrap">
      <h3 className="grow"><Bell/> Notifications · {unread.length} unread</h3>
      <button aria-pressed={onlyNew} className={onlyNew?'active':''} onClick={()=>filter(!onlyNew)}>Unread only</button>
      <button disabled={busy||!unread.length} onClick={()=>run(()=>api('background/read',{ids:unread.map(a=>a.id)}))}>Mark all as read</button>
    </div>
    <small>Latest 50 retained alerts. Windows may suppress a submitted banner.</small>
    <div className="alert-list">
      {shown.map(a=><div className="entry row wrap" key={a.id||a.drive+a.at}>
        <div className="grow break">
          <b>{a.drive}: {a.message}</b>
          {a.unread&&<span className="status">New</span>}
          {a.free!=null&&a.trigger!=null&&<small>{bytes(a.free)} free · {bytes(a.trigger)} trigger</small>}
        </div>
        <div><small>{when(a.at)}</small><small>{delivery[a.delivery]}</small></div>
        {a.unread&&<button className="plain" disabled={busy} onClick={()=>run(()=>api('background/read',{ids:[a.id]}))}>Mark as read</button>}
      </div>)}
      {!shown.length&&<p>{onlyNew?'No unread notifications.':'No retained storage alerts.'}</p>}
    </div>
  </section>
}
