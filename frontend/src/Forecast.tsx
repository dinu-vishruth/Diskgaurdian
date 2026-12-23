import {useState} from 'react'
import {Bell, TrendingDown} from 'lucide-react'
import {bytes, when, type Disk, type Nav} from './shared'

export type Forecast = {
  status:'collecting'|'stale'|'steady'|'variable'|'projected'
  detail:string
  latest:number|null
  anchors:number
  span_days:number
  free:number
  trigger:number
  horizon_days:number
  daily:number|null
  recent_daily:number|null
  fast_daily:number|null
  slow_daily:number|null
  trigger_days:number|null
  full_days:number|null
  checks:number
  median_error:number|null
  consistent:boolean
}

const statuses = {collecting:'Collecting data',stale:'Stale readings',steady:'No sustained loss',variable:'Variable use',projected:'Estimate'}
const decimal = (n:number) => n.toLocaleString(undefined,{maximumFractionDigits:1})

export function timing(f:Forecast, days:number|null) {
  if(days===0)return 'Already reached'
  if(f.status!=='projected')return statuses[f.status]
  if(days===null || days>f.horizon_days)return 'Beyond '+f.horizon_days+' days'
  if(days<1/24)return 'Under an hour'
  if(days<1)return '≈ '+decimal(days*24)+' h'
  return '≈ '+decimal(days)+(Math.round(days*10)===10?' day':' days')
}

export function scenario(f:Forecast,total:number,amount:string,sign:number) {
  if(!amount.trim() || f.status!=='projected' || !f.daily)return
  const delta=Math.round(Number(amount)*1e9)
  const free=f.free+sign*delta
  if(!Number.isFinite(delta)||delta<=0||free<0||free>total)return
  return {free,trigger:Math.max(0,free-f.trigger)/f.daily,full:free/f.daily}
}

function Calculator({f,total}:{f:Forecast;total:number}){
  const [amount,set]=useState('')
  const [sign,direction]=useState(1)
  const result=scenario(f,total,amount,sign)
  return <details className="what-if">
    <summary>What if I free up or use more space?</summary>
    <p>Try a one-time change at the same daily rate. This stays in this tab and cannot change files or settings.</p>
    <div className="row wrap">
      <label>Change
        <select value={sign} onChange={e=>direction(Number(e.target.value))}>
          <option value={1}>Free up</option><option value={-1}>Use</option>
        </select>
      </label>
      <label>Amount (GB)
        <input type="number" min="0" step="any" placeholder="Enter GB" value={amount} onChange={e=>set(e.target.value)}/>
      </label>
      <div className="grow" aria-live="polite">
        {result?<><b>{bytes(result.free)} free after change</b>
          <small>To trigger · {timing(f,result.trigger)}　To full · {timing(f,result.full)}</small></>
          :amount?<p className="warn">Enter a positive amount within {bytes(sign===1?total-f.free:f.free)}.</p>:null}
      </div>
    </div>
  </details>
}

function Projection({f}:{f:Forecast}) {
  const [range,setRange]=useState(30)
  const rate=f.daily!, slow=f.slow_daily!, fast=f.fast_daily!
  const value=(day:number,speed:number)=>Math.max(0,f.free-day*speed)
  const max=Math.max(f.free,f.trigger)
  const y=(v:number)=>10+128*(1-v/max)
  const curve=(speed:number)=>{
    const end=Math.min(range,f.free/speed)
    return '0,'+y(f.free)+' '+600*end/range+','+y(value(end,speed))+' 600,'+y(value(range,speed))
  }
  const center=value(range,rate)
  const band=curve(fast)+' '+curve(slow).split(' ').reverse().join(' ')
  return <div className="projection">
    <div className="row between wrap">
      <div><small>Estimated free space in {range} days</small>
        <strong>{bytes(center)}</strong>
        <small>At observed faster and slower rates · {bytes(value(range,fast))} – {bytes(value(range,slow))}</small>
      </div>
      <select aria-label="Projection period" value={range} onChange={e=>setRange(Number(e.target.value))}>
        {[7,30,90].map(n=><option key={n} value={n}>{n} days</option>)}
      </select>
    </div>
    <div className="graph">
      <div><small>{bytes(max)}</small><small>0 B</small></div>
      <svg viewBox="0 0 600 150" role="img" preserveAspectRatio="none"
        aria-label={'Projected free space from '+bytes(f.free)+' to '+bytes(center)+' in '+range+' days. Trigger '+bytes(f.trigger)+'.'}>
        {[10,42,74,106,138].map(n=><path key={n} d={'M0 '+n+'h600'} stroke="currentColor" opacity=".12"/>)}
        <polygon points={band} fill="var(--blue)" opacity=".15"/>
        <polyline points={curve(rate)} stroke="var(--blue)" fill="none" strokeWidth="3" vectorEffect="non-scaling-stroke"/>
        <path d={'M0 '+y(f.trigger)+'h600'} stroke="var(--danger)" strokeDasharray="6 4" strokeWidth="2"/>
      </svg>
    </div>
    <div className="row between"><small>Now · {bytes(f.free)}</small><small>Day {range}</small></div>
    <div className="row wrap projection-key"><small>Estimated free space</small><small>Trigger · {bytes(f.trigger)}</small></div>
    {f.free>f.trigger&&<p>Time to trigger at the faster rate · <b>{timing(f,(f.free-f.trigger)/fast)}</b><br/>
      At the slower rate · <b>{timing(f,(f.free-f.trigger)/slow)}</b></p>}
    <small>Shading uses the middle half of observed rates. These scenarios have no assigned probabilities.</small>
  </div>
}

export function Outlook({disk:d,warning,paused,nav}:{disk:Disk;warning?:number|null;paused:boolean;nav:Nav}){
  const h=d.history
  const f=h?.forecast
  if(!h||!f)return null
  const projected=f.status==='projected'
  return <section className="card outlook">
    <div className="row between wrap">
      <h3><TrendingDown/> Capacity forecast</h3>
      <span className="pill">{projected?(f.consistent?'Consistent trend':'Tentative estimate'):statuses[f.status]}</span>
    </div>
    <p>{f.detail}</p>
    <div className="grid forecast-layout">
      {projected?<Projection f={f}/>:<div className="forecast-wait">
        <b>How to build a forecast</b>
        <p>Capacity checks supply the history. A file scan is unnecessary. Keep monitoring enabled and retain at least a week of history for early warnings.</p>
      </div>}
      <div>
        <h3>Forecast evidence</h3>
        <dl>
          <div><dt>Daily readings</dt><dd>{f.anchors} over {decimal(f.span_days)} days</dd></div>
          <div><dt>Typical use per day</dt><dd>{f.daily==null?'—':bytes(f.daily)}</dd></div>
          <div><dt>Last four readings · per day</dt><dd>{f.recent_daily==null?'—':bytes(f.recent_daily)}</dd></div>
          <div><dt>Median error · {f.checks} prior checks</dt><dd>{f.median_error==null?'—':bytes(f.median_error)}</dd></div>
        </dl>
        <small>{f.latest==null?'No retained samples':'Last recorded check · '+when(f.latest)}</small>
        <details>
          <summary>How the estimate works</summary>
          <p>We take the median daily change between pairs of readings over up to 30 days and apply it to free space now. Negative use means space was gained. Error compares estimates made from earlier readings with the next day’s actual free space.</p>
        </details>
      </div>
    </div>
    {projected&&<Calculator f={f} total={d.total}/>}
    <div className="row wrap warning-preference"><Bell/>
      <span className="grow">Early warning · {warning?warning+(warning===1?' day':' days')+' before trigger'+(paused?' (paused)':' · consistent trends only'):'Off'}</span>
      <button className="plain" onClick={()=>nav('Settings','limits')}>Settings → Free space</button>
    </div>
  </section>
}
