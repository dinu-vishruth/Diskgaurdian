import { useState } from 'react';
import { ArrowRight, ArrowLeft, Check, ShieldCheck, HardDrive, LockKeyhole, Clock3, Shield, BrainCircuit } from 'lucide-react';
import { Art, api, bytes, DriveCard, Overview, Run, Settings, Watch } from './shared';
const sections = ['Drives', 'Free space', 'Monitoring', 'Protection', 'AI & privacy'];
export function Setup({
  limits=false,
  data,
  finish,
  run,
  preview
}: {
  limits?: boolean;
  data: Overview;
  finish: () => void;
  run: Run;
  preview: () => void;
}) {
  const fresh = !data.settings;
  const [draft, set] = useState<Settings>(data.settings || data.defaults);
  const [step, go] = useState(limits && !fresh ? 1 : 0);
  const [models, setModels] = useState<string[] | null>(null);
  const [secret, key] = useState('');
  const update = (change: Partial<Settings>) => set({
    ...draft,
    ...change
  });
  const patch = (w: Watch, changes: Partial<Watch>) => update({
    drives: draft.drives.map(a => a === w ? {
      ...w,
      ...changes
    } : a)
  });
  const get = (drive: string) => data.disks.find(x => x.drive === drive);
  const errors = draft.drives.map(w => {
    const d = get(w.drive);
    const max = w.unit === '%' ? 100 : (d?.total ?? Infinity) / 1e9;
    if (w.warning_days != null && (!Number.isInteger(w.warning_days) || w.warning_days < 1 || w.warning_days > 90)) return 'Enter a whole number of warning days from 1 to 90 or leave it blank.';
    return !w.trigger || !w.target ? 'Enter both values.' : Number(w.trigger) <= 0 || Number(w.target) <= Number(w.trigger) || Number(w.target) > max ? 'Target must be higher than the trigger and within capacity.' : '';
  });
  const valid = draft.drives.length > 0 && errors.every(e => !e);
  const save = () => run(async () => {
    await api('settings', {
      ...draft,
      protected: draft.protected.map(p => p.trim()).filter(Boolean)
    });
    if (secret && draft.provider === 'groq') await api('credential', {
      key: secret
    });
    finish();
  });
  const field = (k: string, title: string, type = 'number') => <label>
  {title}
  <input type={type} value={draft[k] ?? ''} onChange={e => update({
      [k]: type === 'number' ? e.target.value : e.target.value || null
    })} />
</label>;
  const toggle = (k: string, title: string, desc = '') => <label className="toggle">
  <input type="checkbox" checked={!!draft[k]} onChange={e => update({
      [k]: e.target.checked
    })} />
  <span>
    {title}
    {desc && <small>
      {desc}
    </small>}
  </span>
</label>;
  return <>
  {fresh && <section className="hero">
    <div>
      <span className="eyebrow">QUICK SETUP</span>
      <h1>Welcome to DiskGuardian AI</h1>
      <p>Choose how to monitor your storage. You’re in control of every file move.</p>
    </div>
    <Art />
  </section>}
  <div className={'steps ' + (fresh ? '' : 'tabs')}>
    {sections.map((n, i) => <button key={n} disabled={fresh && i > step} className={i === step ? 'active' : i < step ? 'done' : ''} onClick={() => go(i)}>
      <span>
        {fresh && i < step ? <Check size={14} /> : i + 1}
      </span>
      {n}
    </button>)}
  </div>
  {step === 0 && <>
    <h2>Which drives should we monitor?</h2>
    <p>Select one or more drives. You can change this anytime in Settings.</p>
    <div className="grid drives">
      {data.disks.map(d => {
          const w = draft.drives.find(w => w.drive === d.drive);
          return <DriveCard key={d.volume} disk={d} setup selected={!!w && w.volume === d.volume} choose={() => update({
            drives: w?.volume === d.volume ? draft.drives.filter(a => a !== w) : [...draft.drives.filter(a => a !== w), {
              drive: d.drive,
              volume: d.volume,
              unit: 'GB',
              trigger: '',
              target: '',
              destination: null,
              destination_volume: null
            }]
          })} />;
        })}
    </div>
    {!data.disks.length && <p>No local drives are currently available.</p>}
    {draft.drives.filter(w => get(w.drive)?.volume !== w.volume).map(w => <button key={w.volume} onClick={() => update({
        drives: draft.drives.filter(a => a !== w)
      })}>{w.drive}: disconnected · Remove watch</button>)}
    <div className="notice">
      <ShieldCheck />
      <div>
        <b>Read-only by default</b>
        <p>DiskGuardian checks capacity and file metadata. Setup won’t move or delete personal files.</p>
      </div>
    </div>
  </>}
  {step === 1 && <>
    <h2>Set your free-space limits</h2>
    <p>Investigation starts at or below your trigger. Alerts reset when free space reaches your target.</p>
    {draft.drives.map((w, i) => <section className="card form" key={w.drive}>
      <h3><HardDrive /> Local Disk ({w.drive}:) <small>
          {get(w.drive) ? bytes(get(w.drive)!.free) + ' free' : 'Offline'}
        </small></h3>
      <div className="grid fields">
        <label>Unit<select value={w.unit} onChange={e => patch(w, {
              unit: e.target.value as Watch['unit'],
              trigger: '',
              target: ''
            })}>
            <option>GB</option>
            <option>%</option>
          </select></label>
        {(['trigger', 'target'] as const).map(k => <label key={k}>{k === 'trigger' ? 'Trigger' : 'Recovery target'} ({w.unit})<input required type="number" min="0" step="any" value={w[k]} onChange={e => patch(w, {
              [k]: e.target.value
            })} placeholder="Enter value" /></label>)}
        <label>Preferred destination<select value={w.destination || ''} onChange={e => patch(w, {
              destination: e.target.value || null,
              destination_volume: get(e.target.value)?.volume || null
            })}>
            <option value="">Ask each time</option>
            {data.disks.filter(d => d.drive !== w.drive).map(d => <option value={d.drive} key={d.drive}>{d.drive}: · {bytes(d.free)} free</option>)}
          </select></label>
      </div>
      <label>Early warning (days before trigger)
        <input type="number" min="1" max="90" step="1" value={w.warning_days ?? ''} placeholder="Off"
          onChange={e=>patch(w,{warning_days:e.target.value===''?null:e.target.valueAsNumber})}/>
        <small>Optional · 1–90 whole days. Leave blank to disable. Requires background monitoring, notifications and a consistent forecast. An early warning never starts a scan or cleanup.</small>
      </label>
      {errors[i] && <small className="warn">
        {errors[i]}
      </small>}
    </section>)}
  </>}
  {step === 2 && <>
    <h2>Monitoring preferences</h2>
    <section className="card form">
      <h3><Clock3 /> Schedule</h3>
      {toggle('monitoring', 'Monitor in the background')}
      {toggle('startup', 'Start with Windows')}
      {toggle('tray', 'Show system tray icon', 'Right-click the icon to pause scans or mute alerts. Changes apply when you save.')}
      {toggle('battery_saver', 'Pause automatic scans on battery')}
      {toggle('notifications', 'Low storage, sudden growth and configured early warnings')}
      <div className="grid fields">
        {field('interval', 'Check every (min)')}
        {field('cooldown', 'Scan cooldown (min)')}
        {field('notify_minutes', 'Alert cooldown (min)')}
        {field('daily', 'Daily investigation', 'time')}
        {field('quiet_start', 'Quiet hours from', 'time')}
        {field('quiet_end', 'Until', 'time')}
      </div>
      <details>
        <summary>Scan resource limits</summary>
        <div className="grid fields">
          {field('scan_entries', 'Entries per pass')}
          {field('scan_seconds', 'Seconds per pass')}
          {field('scan_rate', 'Entries per second')}
          {field('comparison_mib_s', 'Comparison read limit (MiB/s)')}
          {field('comparison_seconds', 'Comparison timeout (s)')}
        </div>
      </details>
    </section>
  </>}
  {step === 3 && <>
    <h2>Protection and cleanup</h2>
    <section className="card form">
      <h3><Shield /> Protected locations</h3>
      <p>Enter one full local file or folder path per line. Protection blocks modifications. Metadata may still appear in scans.</p>
      <textarea aria-label="Protected locations" value={draft.protected.join('\n')} onChange={e => update({
          protected: e.target.value.split('\n')
        })} placeholder={'C:\\Users\\…\\Projects'} onBlur={() => update({
          protected: draft.protected.map(x => x.trim()).filter(Boolean)
        })} />
      {toggle('auto_index_cleanup', 'Allow automatic cleanup of DiskGuardian’s file index', 'Only during scheduled low-space investigations on the database drive. Removes cached metadata. Rebuild by scanning again. No personal file deletion.')}
      <p>Manage individual pip wheel permissions in Cleanup after setup. They start disabled. Changes to protected paths or a watched drive suspend affected rules.</p>
      <p>System files, recognized code and sensitive data are protected. Unknown items have no available action.</p>
    </section>
  </>}
  {step === 4 && <>
    <h2>AI and privacy</h2>
    <section className="card form">
      <h3><BrainCircuit /> Investigation assistant</h3>
      <div className="grid fields">
        <label>Inference provider<select value={draft.provider} onChange={e => update({
              provider: e.target.value,
              cloud_consent: false,
              model: ''
            })}>
            <option value="offline">Offline · No model</option>
            <option value="ollama">Ollama · Local</option>
            <option value="groq">Groq · Cloud</option>
          </select></label>
        {field('retention', 'History retention (days)')}
      </div>
      <p>Capacity checks and automatic investigations always run locally. Chat uses measured evidence even if a model is unavailable. After saving, use Test saved model in AI assistant to check the connection.</p>
      {draft.provider === 'ollama' && <div className="row wrap">
        <button onClick={() => run(async () => setModels((await api('models')).models))}>Find local models</button>
        <select aria-label="Local model" value={draft.model} onChange={e => update({
            model: e.target.value
          })}>
          <option value="">Select model</option>
          {Array.from(new Set([...(models || []), draft.model])).filter(Boolean).map(x => <option key={x}>
            {x}
          </option>)}
        </select>
        {models?.length === 0 && <small>No installed models found. Check Ollama.</small>}
      </div>}
      {draft.provider === 'groq' && <>
        <div className="grid fields">
          {field('model', 'Groq model ID', 'text')}
          <label>API key<input type="password" autoComplete="off" placeholder={data.key ? 'Key saved in Windows' : 'Enter Groq key'} value={secret} onChange={e => key(e.target.value)} /></label>
          {field('monthly_usd', 'Monthly USD budget')}
          {field('usd_per_million', 'Max USD / 1M tokens')}
        </div>
        {toggle('cloud_consent', 'Share aggregate diagnostics with Groq', 'Only tool names, predefined intent, counts and byte totals are sent. Configure the higher model rate as your cost ceiling.')}
      </>}
      {!fresh && data.key && <button onClick={() => run(() => api('credential', {
          key: ''
        }))}>Remove saved key</button>}
      {draft.provider !== 'offline' && <details>
        <summary>Agent limits</summary>
        <div className="grid fields">
          {field('iterations', 'Iterations')}
          {field('tool_calls', 'Tool calls')}
          {field('tokens', 'Token budget')}
          {field('inference_seconds', 'Inference timeout (s)')}
          {field('tool_seconds', 'Tool timeout (s)')}
          {field('retries', 'Retries')}
          {field('temperature', 'Temperature')}
        </div>
      </details>}
    </section>
    <div className="notice">
      <LockKeyhole />
      <div>
        {draft.drives.map(w => <b key={w.drive}>{w.drive}: {w.trigger} {w.unit} → {w.target} {w.unit}　</b>)}
        <p>{draft.monitoring ? 'Check every ' + draft.interval + ' min' : 'Manual monitoring'} · Index cleanup {draft.auto_index_cleanup ? 'enabled' : 'off'} · {draft.provider}</p>
      </div>
    </div>
  </>}
  <footer>
    <button className="plain" onClick={() => step ? go(step - 1) : preview()}>
      {step ? <><ArrowLeft /> Back</> : fresh ? 'Preview dashboard' : 'Cancel'}
    </button>
    <span className="grow" />
    {step === 0 && <small>{draft.drives.length} selected</small>}
    {!fresh && step < 4 && <button disabled={!valid} onClick={save}>Save settings</button>}
    <button className="primary" disabled={!draft.drives.length || step === 1 && !valid || step === 4 && !valid} onClick={() => step < 4 ? go(step + 1) : save}>{step === 4 ? fresh ? 'Finish setup' : 'Save settings' : 'Continue'} <ArrowRight /></button>
  </footer>
</>;
}
