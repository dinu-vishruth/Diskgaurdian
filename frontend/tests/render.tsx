import assert from 'node:assert/strict';
import { renderToStaticMarkup as html } from 'react-dom/server';
import { Setup } from '../src/Setup';
import { Explorer, Assistant, Dashboard, Records } from '../src/views';
import { DriveCard, bytes } from '../src/shared';
const d = {
  drive: 'C',
  fs: 'NTFS',
  volume: 'abc',
  total: 100e9,
  free: 50e9,
  state: 'HEALTHY',
  limits: [11, 12],
  reports: [],
  history: null
};
const data: any = {
  disks: [d],
  defaults: {
    drives: []
  },
  settings: null,
  usage: []
};
const blank = () => {};
const view = html(<Setup data={data} run={blank} preview={blank} finish={blank} />);
assert.match(view, /Welcome to DiskGuardian AI/);
assert.match(view, /50 GB/);
assert.match(view, /aria-pressed="false"/);
assert.match(view, /<button class="primary" disabled=""/);
assert.equal(bytes(-2000), '-2 KB');
const props: any = {
  d,
  data,
  nav: blank,
  run: blank,
  change: blank
};
assert.match(html(<Dashboard {...props} />), /Read-only preview/);
data.settings = {
  drives: [{
    drive: 'C'
  }]
};
const now = Date.now() / 1000;
Object.assign(d, {
  history: {
    days: null,
    daily: null,
    points: [{
      at: now - 60,
      free: 10
    }, {
      at: now,
      free: 12
    }]
  },
  reports: [{
    id: 'test',
    at: now,
    reason: 'manual',
    complete: false,
    files: 1,
    folders: {
      '<script>bad</script>': 10
    },
    reviewable: 10,
    categories: {
      Media: 10
    },
    skipped: {},
    errors: [],
    recurring: [],
    growth: {},
    duplicates: []
  }]
});
assert.match(html(<Dashboard {...props} />), /Free storage in bytes/);
const explorer = html(<Explorer {...props} />);
assert.match(explorer, /Partial scan/);
assert.match(explorer, /&lt;script&gt;/);
assert.doesNotMatch(explorer, /<script>/);
assert.match(html(<Assistant {...props} chat={[]} setChat={blank} />), /Read-only tools/);
assert.match(html(<Records {...props} track={blank} history={false} />), /Nothing waiting/);
assert.match(html(<Records {...props} track={blank} history />), /Audit trail/);
console.log('Setup and five dashboard views rendered successfully');

import { impact, SelectionView, Planner, Findings, FinalReview, type Plan } from '../src/Recovery'
const destination={...d,drive:'D',volume:'target'}
const plan:Plan={
  id:'example',drive:'C',target:'D',source_volume:'abc',target_volume:'target',
  source_free:10e9,target_free:40e9,goal:20e9,gap:10e9,
  trigger:20e9,reserved:5e9,budget:15e9-1,suggested_bytes:10e9,
  shortfall:0,considered:3,limited:false,excluded:{Protected:1},expires_at:now+600,investigation:'test',
  choices:[10e9,6e9].map((size,i)=>({
    identity:'test-'+i, path:'C:\\Videos\\<script>bad</script>'+i+'.mp4',
    destination:'D:\\DiskGuardian Transfers\\movie-'+i+'.mp4',size,modified:'0',
    category:'Media',suggested:i===0,classification:'B'
  }))
}
const one=['test-0']
assert.deepEqual(impact(plan,one),{amount:10e9,after:20e9,remaining:0,destination:25e9,allowed:true})
assert.equal(impact(plan,[]).allowed,false)
assert.equal(impact(plan,['test-1']).remaining,4e9)
assert.equal(impact(plan,['test-0','test-1']).allowed,false)
assert.equal(impact(plan,['unknown']).allowed,false)
assert.equal(impact(plan,['test-0','test-0']).allowed,false)
assert.match(html(<Planner {...props}/>),/Connect a second local NTFS drive/)
const fresh=html(<Planner {...props} d={{...d,free:10e9,limits:[15e9,20e9]}} data={{...data,disks:[d,destination]}}/>)
assert.match(fresh,/Find 10 GB/)
const selected=html(<SelectionView plan={plan} selected={one} select={blank} queue={blank} busy={false}/>)
assert.match(selected,/Projected to meet target/)
assert.match(selected,/Send to Approvals/)
assert.match(selected,/&lt;script&gt;/)
assert.doesNotMatch(selected,/<script>/)
const over=html(<SelectionView plan={plan} selected={['test-0','test-1']} select={blank} queue={blank} busy={false}/>)
assert.match(over,/exceeds available headroom/)
assert.match(over,/<button disabled="" class="primary">Send to Approvals/)
const item={...plan.choices[0],mtime_ns:'0',links:1,app:'',created_ns:'0',owner:'',policy:['B','review']}
const proposal={id:'id',action:'move',at:now,drive:'C',destination:item.destination,restore:false,item,impact:item.size,reason:'test',status:'pending'}
const review=html(<FinalReview items={[proposal]} dismiss={blank} approve={blank}/>)
assert.match(review,/authorize removal/)
assert.match(review,/<button class="primary" disabled="">Approve and run/)
assert.doesNotMatch(review,/<script>/)
const copy=html(<FinalReview items={[{...proposal,action:'copy',impact:0}]} dismiss={blank} approve={blank}/>)
assert.match(copy,/Keep original/)
assert.doesNotMatch(copy,/authorize removal/)
const observed=html(<Findings result={{id:'id',phase:'copy_verified',source:{path:item.path,state:'matched',size:1},destination:{path:item.destination,state:'missing',size:null},partial:null,verification:'unavailable',guidance:'Keep the original'}}/>)
assert.match(observed,/Metadata matches/)
assert.match(observed,/Content verification · Unavailable/)
assert.doesNotMatch(observed,/<script>/)
console.log('Recovery planner, capacity projections, confirmation and inspection checks passed')

import { Applications, Duplicates, PairReview, Outcome, canSelect, type Insights } from '../src/Insights'

const files=['B','B','C','D'].map((policy,i)=>({
  identity:'1:'+i,path:'C:\\Videos\\<script>test</script>'+i+'.mp4',modified:'0',policy
}))
const group={size:123,extension:'.mp4',count:4,files}
const scan:Insights={
  indexed:5,logical:594,report:'id',categories:{Media:492,'Browser cache':102},
  apps:[{name:'<script>App</script>',count:1,size:102,basis:'Known product layout',
    sample_folder:'C:\\Cache',categories:{'Browser cache':102}}],
  app_count:1,unattributed:492,groups:[group],more_groups:false
}
const apps=html(<Applications index={scan} choose={blank}/>)
assert.match(apps,/Known product layout/)
assert.match(apps,/Browser cache/)
assert.match(apps,/492 B unassigned/)
assert.match(apps,/Show indexed files/)
assert.doesNotMatch(apps,/<script>/)
assert.match(html(<Applications index={{...scan,apps:[]}} choose={blank}/>),/No known application paths/)
const groups=html(<Duplicates d={d} index={scan} run={blank} busy={false}/>)
assert.match(groups,/Matching size and extension are clues only/)
assert.doesNotMatch(groups,/<script>/)
const reviewPair=html(<PairReview group={group} report="id" d={d} busy={false} run={blank}/>)
assert.equal(reviewPair.match(/type="checkbox"/g)?.length,4)
assert.equal(reviewPair.match(/disabled=""/g)?.length,2)
assert.doesNotMatch(reviewPair,/checked=""|Compare contents|<script>/)
assert.equal(canSelect(files[0],false,[]),false)
assert.equal(canSelect(files[2],true,[]),false)
assert.equal(canSelect(files[3],true,[]),false)
assert.equal(canSelect(files[1],true,['1:0']),true)
assert.equal(canSelect(files[0],true,['1:0','1:1']),true)
assert.equal(canSelect(files[0],true,['1:8','1:9']),false)
for(const outcome of ['identical','different','cancelled','timed_out'] as const){
  const result=html(<Outcome result={{outcome,compared:123,seconds:0.2}}/>)
  assert.match(result,/DiskGuardian made no changes/)
  if(outcome==='identical') assert.match(result,/identical bytes/)
  else assert.doesNotMatch(result,/identical bytes/)
  if(outcome==='cancelled'||outcome==='timed_out') assert.match(result,/No conclusion/)
}
console.log('Application breakdown, candidate restrictions and comparison outcomes passed')

import { criteriaText, ModelCheck, recentTurn, Reply, type Chat } from '../src/Assistant'
const entry:Chat={
  drive:'C',volume:d.volume,id:'turn',report:'test',source:'offline fallback',
  question:'<script>user</script>',message:'Evidence <script>name</script>',savable:true,
  contextual:true,criteria:{intent:'largest',video:true,limit:3,period:null},
  evidence:[{name:'get_largest_files',origin:'required',status:'observed',rows:[['<script>bad</script>',2345]],seconds:0.01},
    {name:'get_disk_usage',origin:'model',status:'observed',rows:[['Free',100]],seconds:0.01}],
  step:{page:'Storage explorer',advice:'Review evidence',basis:'get_largest_files'},
  suggestions:['Can I move those?'],
  inference:{rounds:1,attempts:1,tokens:110,seconds:0.12,reserved_usd:0.0001,issue:'rate_limited'}
}
assert.match(criteriaText(entry.criteria),/Videos/)
assert.equal(recentTurn([entry,{...entry,volume:'changed'}],d)?.volume,d.volume)
assert.equal(recentTurn([entry],{...d,volume:'replacement'}),undefined)
const reply=html(<Reply m={entry} fresh save={blank} go={blank}/>)
assert.match(reply,/Model selected/)
assert.match(reply,/Save search/)
assert.match(reply,/Follow-up/)
assert.match(reply,/rate limit/)
assert.match(reply,/110 tokens/)
assert.doesNotMatch(reply,/<script>/)
const old=html(<Reply m={entry} fresh={false} save={blank} go={blank}/>)
assert.match(old,/Earlier report/)
assert.doesNotMatch(old,/Save search/)
assert.doesNotMatch(html(<Reply m={{...entry,savable:false}} fresh save={blank} go={blank}/>),/Save search/)
const groqCheck=html(<ModelCheck provider="groq" model="test" run={blank}/>)
assert.match(groqCheck,/billable Groq/)
assert.match(groqCheck,/disabled="">Test saved model/)
assert.doesNotMatch(html(<ModelCheck provider="offline" model="" run={blank}/>),/Test saved model/)
const conversation=html(<Assistant {...props} chat={[entry]} setChat={blank}/>)
assert.match(conversation,/Saved searches/)
assert.match(conversation,/Can I move those/)
assert.doesNotMatch(conversation,/<script>/)
console.log('Drive-bound follow-ups, evidence, saved searches and provider confirmation passed')

import {CacheReview, Cleanup, Rules, CacheLog, Outcome as CacheOutcome, eligible, type Receipt} from '../src/Cleanup'
const cleanup=html(<Cleanup {...props}/>)
assert.match(cleanup,/Inspect cache/)
assert.match(cleanup,/disabled="">.*Inspect cache/)
assert.doesNotMatch(cleanup,/checked=""/)
const wheelEntry={identity:'1:2',package:'safe',version:'1.0',path:'C:\\Cache\\<script>test</script>.whl',size:110,modified:'0'}
const cacheReview=html(<CacheReview wheel={wheelEntry} preview="review" expired={false} blocked={false}
  decide={blank} dismiss={blank} cooldown={15}/>)
assert.match(cacheReview,/Permanent removal/)
assert.match(cacheReview,/There is no undo/)
assert.match(cacheReview,/disabled="">Choose a permission/)
assert.doesNotMatch(cacheReview,/checked=""|<script>/)
assert.equal(eligible(undefined,true,'',false),false)
assert.equal(eligible('remove_once',false,'',false),false)
assert.equal(eligible('remove_once',true,'',false),true)
assert.equal(eligible('remove_once',true,'',true),false)
for(const hours of ['','0','-1','1.5','999999','1e5'])assert.equal(eligible('authorize_identical',true,hours,false),false)
assert.equal(eligible('authorize_identical',true,'2',true),false)
assert.equal(eligible('authorize_identical',true,'2',false),true)
const ruleList=html(<Rules rules={[{...wheelEntry,drive:'C',id:'rule',minimum_hours:3,at:now,active:false}]} revoke={blank} busy={false}/>)
assert.match(ruleList,/Suspended/)
assert.match(ruleList,/Revoke/)
const receipt:Receipt={drive:'C',id:'test',status:'verified',at:now,path:wheelEntry.path,mode:'once',
  before:90,target:100,after:80,observed_delta:-10,shortfall:20,size:110,verified_logical:110,issue:null}
const confirmedCache=html(<CacheOutcome r={receipt}/>)
assert.match(confirmedCache,/-10 B/)
assert.match(confirmedCache,/110 B/)
assert.match(confirmedCache,/20 B/)
const uncertain=html(<CacheLog receipts={[{...receipt,status:'interrupted'}]}/>)
assert.match(uncertain,/0 B logical removed/)
assert.doesNotMatch(uncertain,/110 B|<script>/)
console.log('Cache permission defaults, scope, revocation and recovery receipts passed')

import {scenario, timing, type Forecast} from '../src/Forecast'
const forecast:Forecast={
  status:'projected',latest:now,detail:'Rate is consistent.',free:50e9,trigger:10e9,
  anchors:11,span_days:10,daily:2e9,recent_daily:1.9e9,slow_daily:1.8e9,fast_daily:2.2e9,
  trigger_days:20,full_days:25,checks:7,median_error:12e6,consistent:true,horizon_days:90
}
const forecastData={...data,settings:{...data.settings,drives:[{drive:'C',volume:d.volume,unit:'%',trigger:10,target:20,warning_days:7}],monitoring:true,notifications:true}}
const renderForecast=(f:Forecast)=>html(<Dashboard {...props} data={forecastData}
  d={{...d,limits:[10e9,20e9],history:{...d.history,forecast:f}}}/>)
const chart=renderForecast(forecast)
assert.match(chart,/Capacity forecast/)
assert.match(chart,/≈ 20 days/)
assert.match(chart,/≈ 25 days/)
assert.match(chart,/Projected free space from 50 GB to 0 B/)
assert.match(chart,/Early warning · 7 days before trigger/)
assert.match(chart,/12 MB/)
assert.match(chart,/What if I free up/)
assert.doesNotMatch(chart,/NaN|Infinity/)
for(const status of ['collecting','stale','steady','variable'] as const){
  const waiting=renderForecast({...forecast,status,consistent:false,trigger_days:null,full_days:null})
  assert.doesNotMatch(waiting,/Projected free space|What if I free up|Beyond 90 days/)
}
assert.deepEqual(scenario(forecast,100e9,'5',1),{free:55e9,trigger:22.5,full:27.5})
assert.deepEqual(scenario(forecast,100e9,'49',-1),{free:1e9,trigger:0,full:0.5})
for (const x of ['','-1','0','NaN','Infinity','51'])assert.equal(scenario(forecast,100e9,x,-1),undefined)
assert.equal(timing(forecast,0.02),'Under an hour')
assert.equal(timing(forecast,null),'Beyond 90 days')
assert.equal(timing(forecast,0),'Already reached')
const limits=html(<Setup data={forecastData} limits run={blank} preview={blank} finish={blank}/>)
assert.match(limits,/Early warning \(days before trigger\)/)
assert.match(limits,/placeholder="Off" value="7"/)
console.log('Forecast evidence, sparse histories, scenarios and per-drive warning settings passed')

import {PartialControls, PartialReview, RecoveryOutcome, mayRecover, type PartialPreview, type PartialReceipt} from '../src/PartialRecovery'
const partialInfo:PartialPreview={
  id:'operation',review:'review-token',source:'C:\\Videos\\<script>file</script>.mp4',partial:'D:\\DiskGuardian Transfers\\.guardian-test.partial',
  destination:'D:\\DiskGuardian Transfers\\file.mp4',expires_at:now+600,source_id:'1:2',partial_id:'3:4',
  modified:'0',source_size:10e9,partial_size:7e9,remaining:3e9,budget:5e9,can_finish:true
}
const compareControls=html(<PartialControls id="operation" run={blank} track={blank} close={blank}/>)
assert.match(compareControls,/one-time local read/)
assert.match(compareControls,/disabled="">Compare temporary file/)
assert.doesNotMatch(compareControls,/checked=""/)
const renderPartial=(preview:PartialPreview)=>html(<PartialReview preview={preview} busy={false} decide={blank} dismiss={blank}/>)
const partialHtml=renderPartial(partialInfo)
assert.match(partialHtml,/Both options keep the original/)
assert.match(partialHtml,/Remaining to copy<\/small><b>3 GB/)
assert.match(partialHtml,/Permanent removal bypasses the Recycle Bin/)
assert.match(partialHtml,/disabled="">Choose an action/)
assert.doesNotMatch(partialHtml,/checked=""|<script>/)
assert.match(partialHtml,/&lt;script&gt;/)
assert.match(renderPartial({...partialInfo,can_finish:false}),/Check destination capacity/)
assert.match(renderPartial({...partialInfo,expires_at:now-1}),/Expired/)
assert.equal(mayRecover(partialInfo,undefined,true,now),false)
for(const action of ['finish_copy','discard_partial'] as const){
  assert.equal(mayRecover(partialInfo,action,false,now),false)
  assert.equal(mayRecover(partialInfo,action,true,now+600),false)
  assert.equal(mayRecover(partialInfo,action,true,now),true)
}
assert.equal(mayRecover({...partialInfo,can_finish:false},'finish_copy',true,now),false)
const partialReceipt:PartialReceipt={id:'receipt',at:now,status:'verified',action:'finish_copy',source_size:10e9,
  partial_size:7e9,free_delta:-3e9,verified_removed:0,issue:null}
assert.match(html(<RecoveryOutcome receipt={partialReceipt}/>),/No source space was freed/)
assert.match(html(<RecoveryOutcome receipt={{...partialReceipt,action:'discard_partial',verified_removed:7e9,free_delta:0}}/>),/Removed 7 GB of temporary data/)
assert.doesNotMatch(html(<RecoveryOutcome receipt={{...partialReceipt,status:'interrupted'}}/>),/Verified|free-space change/)
console.log('Partial recovery permission boundaries, stale previews and destination receipts passed')

import {FolderMap, layout, Pager, type FolderView} from '../src/Folders'
const folderRef={report:'test',depth:1,anchor:'1:2'}
const folderView:FolderView={
  path:'<script>',count:23,direct_count:1,direct_size:1,folder_count:12,size:79,
  crumbs:[],categories:{},children:Array.from({length:12},(_,i)=>({
    name:i===0?'<script>unsafe</script>':'Folder '+i,size:12-i,ref:folderRef,count:1
  }))
}
const folderHtml=html(<FolderMap view={folderView} open={blank} here={blank}/>)
assert.match(folderHtml,/aria-label="Folder · &lt;script&gt;/)
assert.match(folderHtml,/aria-label="Files here/)
assert.match(folderHtml,/Other folders · /)
assert.doesNotMatch(folderHtml,/<script>/)
assert.equal((folderHtml.match(/<button/g)||[]).length,9)
assert.match(html(<Pager offset={0} more={true} go={blank} noun="files"/>),/disabled="">Previous files/)
for(const sizes of [[0],[0,2],[8,5,0,4,3,1],[900,1,1,1,1,1],Array(10).fill(1)]){
  const boxes=layout(sizes.map((size,i)=>({name:String(i),size})))
  assert.equal(boxes.length,sizes.filter(x=>x>0).length)
  for(const a of boxes){
    assert.ok(a.x>=0&&a.y>=0&&a.x+a.w<=100.00001&&a.y+a.h<=50.00001)
    assert.ok(Math.abs(a.w*a.h/5000-a.size/sizes.reduce((sum,n)=>sum+n,0))<0.00001)
    for(const b of boxes)if(a!==b)assert.ok(a.x+a.w<=b.x+1e-6||b.x+b.w<=a.x+1e-6||a.y+a.h<=b.y+1e-6||b.y+b.h<=a.y+1e-6)
  }
}
const renderFolderChat=(report:string)=>html(<Assistant {...props} d={{...d,reports:[{id:'test'}] as any}}
  focus={{volume:d.volume,folder:{...folderRef,report},path:folderView.path}}
  chat={[entry]} setChat={blank}/>)
const localChat=renderFolderChat('test')
assert.match(localChat,/Local folder mode/)
assert.match(localChat,/&lt;script&gt;/)
assert.match(localChat,/Exit folder mode/)
assert.doesNotMatch(localChat,/Saved searches|Test saved model|Save search|<script>/)
assert.match(renderFolderChat('expired'),/selection expired/)
assert.doesNotMatch(renderFolderChat('expired'),/aria-label="Question"/)
console.log('Folder area, escaped labels, paging, local chat and stale selections passed')

import {BackgroundPanel, statusLabel, type BackgroundStatus} from '../src/Background'
const monitoring:BackgroundStatus={
  mode:'monitoring',last_check:now,next_check:now+300,scans_until:null,alerts_until:null,
  battery_hold:false,quiet:false,tray:'available',alerts:[
    {id:'abc',drive:'C',at:now,free:1e9,trigger:2e9,message:'<script>bad</script>',delivery:'submitted',unread:true},
    {id:'def',drive:'D',at:now,free:null,trigger:null,message:'Low storage',delivery:'failed',unread:false}
  ]
}
const panel=(changes:Partial<BackgroundStatus>={},busy=false)=>html(<BackgroundPanel
  status={{...monitoring,...changes}} settings={{drives:[],protected:[],interval:5,notifications:true,daily:'18:00'}}
  run={blank} busy={busy} close={blank}/>)
const monitorHtml=panel()
assert.match(monitorHtml,/Daily investigation at 18:00/)
assert.match(monitorHtml,/Pause scans/)
assert.match(monitorHtml,/Mute alerts/)
assert.match(monitorHtml,/1 unread/)
assert.match(monitorHtml,/1 GB free · 2 GB trigger/)
assert.match(monitorHtml,/Submitted to Windows/)
assert.match(monitorHtml,/Windows request failed/)
assert.match(monitorHtml,/&lt;script&gt;/)
assert.doesNotMatch(monitorHtml,/<script>/)
const paused=panel({scans_until:now+3600,alerts_until:now+3600,battery_hold:true,quiet:true})
assert.match(paused,/Resume scans/)
assert.match(paused,/Resume alerts/)
assert.match(paused,/Quiet hours active/)
assert.match(paused,/Battery saver/)
assert.match(panel({alerts:[]}),/No retained storage alerts/)
assert.match(panel({},true),/disabled="">Mark all as read/)
assert.doesNotMatch(panel({mode:'manual'}),/Pause scans|Mute alerts/)
assert.equal(statusLabel({...monitoring,battery_hold:true}),'Scans paused')
assert.equal(statusLabel({...monitoring,mode:'preview'}),'Preview mode')
console.log('Background controls, muted alerts, safe rendering and delivery states passed')
