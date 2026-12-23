import type { BackgroundStatus } from './Background';
import type { PartialReceipt } from './PartialRecovery';
import type { Forecast } from './Forecast';
import { HardDrive, Check } from 'lucide-react';
export type Totals = Record<string, number>;
export type Watch = {
  drive: string;
  volume: string;
  unit: 'GB' | '%';
  trigger: number | string;
  target: number | string;
  warning_days?: number | null;
  destination: string | null;
  destination_volume: string | null;
};
export type Settings = {
  drives: Watch[];
  protected: string[];
  [key: string]: any;
};
export type Report = {
  id: string;
  at: number;
  reason: string;
  logical: number;
  entries: number;
  files: number;
  complete: boolean;
  remaining: number;
  errors: string[];
  skipped: Totals;
  categories: Totals;
  folders: Totals;
  apps: Totals;
  counts: Totals;
  baseline?: Totals;
  reviewable: number;
  recurring: string[];
  growth: {
    folders?: Totals;
    categories?: Totals;
    apps?: Totals;
  };
  duplicates: string[][];
  restarted?:number;
  folder?:string;
  index?:{ new:number;changed:number;unchanged:number;retired:number;trimmed:number };
};
export type Disk = {
  drive: string;
  volume: string;
  fs: string;
  free: number;
  total: number;
  state: string;
  limits: number[] | null;
  history: null | {
    points: {
      at: number;
      free: number;
    }[];
    changes: Totals;
    forecast?: Forecast;
    days: number | null;
    daily: number | null;
    sudden: boolean;
    count: number;
  };
  reports: Report[];
};
export type Overview = {
  background: BackgroundStatus;
  disks: Disk[];
  settings: Settings | null;
  defaults: Settings;
  job: null | {
    id: string;
    drive: string;
    reason:string;
    completed?:number;
    total?:number;
  };
  error: string;
  key: boolean;
  pending: number;
  transfer?:{id:string}|null;
  usage: {
    month: string;
    tokens: number;
    reserved: number;
  }[];
};
export type Item = {
  path: string;
  size: number;
  identity: string;
  mtime_ns: string;
  created_ns: string;
  category: string;
  links: number;
  app: string;
  owner: string;
  policy: string[];
};
export type Proposal = {
  id: string;
  drive: string;
  at: number;
  action: string;
  destination: string;
  status: string;
  item: Item;
  reason: string;
  impact: number;
  restore: boolean;
  plan_id?: string | null;
  error?: string;
  free_delta?: number;
  verified_logical?: number;
  partial_recovery?: PartialReceipt;
};
export type Page = 'Overview' | 'Storage explorer' | 'Recovery planner' | 'AI assistant' | 'Approvals' | 'Cleanup' | 'History' | 'Settings';
export type Nav = (page: Page, section?: 'limits') => void;
export type Run = (fn: () => Promise<unknown>) => void;
export function bytes(n: number): string {
  if (!Number.isFinite(n)) return '—';
  const order = Math.max(0, Math.min(5, Math.floor(Math.log10(Math.abs(n) || 1) / 3)));
  return (n / 1000 ** order).toLocaleString(undefined, {
    maximumFractionDigits: 2
  }) + ' ' + ['B', 'KB', 'MB', 'GB', 'TB', 'PB'][order];
}
export const when = (n: number) => new Date(n * 1000).toLocaleString(undefined, {
  dateStyle: 'medium',
  timeStyle: 'short'
});
export const label = (n: string) => n.toLowerCase().replaceAll('_', ' ').replace(/^./, s => s.toUpperCase());
export const name = (path: string) => path.split('\\').at(-1);
export const percent = (d: Disk) => (1 - d.free / d.total) * 100;
export async function api<T = any>(endpoint: string, body?: unknown): Promise<T> {
  const res = await fetch('/api/' + endpoint, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {
      'X-Guardian': sessionStorage.getItem('guardian') || '',
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(body)
  });
  if (!res.ok) throw Error((await res.json().catch(() => ({}))).detail || 'Unable to finish this request.');
  return res.json();
}
export function DriveCard({
  disk: d,
  selected,
  choose,
  setup = false
}: {
  disk: Disk;
  selected: boolean;
  choose: () => void;
  setup?: boolean;
}) {
  const used = percent(d);
  return <button className={'card disk ' + (selected ? 'selected' : '')} onClick={choose} aria-pressed={selected}>
  <div className="row">
    <span className="tile">
      <HardDrive />
    </span>
    <div className="grow">
      <b>Local Disk ({d.drive}:)</b>
      <small>{d.fs} · {bytes(d.total)} capacity</small>
    </div>
    {setup ? <span className="box">
      {selected && <Check size={16} />}
    </span> : <span className={'pill ' + d.state}>
      {d.state === 'UNCONFIGURED' ? 'Preview' : label(d.state)}
    </span>}
  </div>
  <div className="row between">
    <div><strong>
        {bytes(d.free)}
      </strong> free</div>
    <span>{used.toFixed(1)}% used</span>
  </div>
  <div className="bar">
    <div style={{
        width: used + '%'
      }} />
    {d.limits && <i style={{
        left: 100 - d.limits[0] / d.total * 100 + '%'
      }} />}
  </div>
  {!setup && d.limits && <div className="row between">
    <span>Trigger {bytes(d.limits[0])}</span>
    <span>Target {bytes(d.limits[1])}</span>
  </div>}
</button>;
}
export function Emblem() {
  return <svg className="emblem" viewBox="0 0 42 46" fill="none" aria-hidden="true">
  <path d="M21 2 39 9v13c0 11-9 17-18 22C12 39 3 33 3 22V9Z" fill="#26d4b5" stroke="#58e4c9" strokeWidth="1.4" />
  <path d="M21 3v40C12 38 4 32 4 22V10Z" fill="#6ce9cf" />
  <path d="m10 17 11-5 11 5-11 5zM10 23l11 5 11-5M10 29l11 5 11-5" stroke="#112942" strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round" />
</svg>;
}
export function Art() {
  return <svg viewBox="0 0 330 150" className="art" aria-hidden="true">
  <defs>
    <linearGradient id="top" x1="0" x2=".85" y1="0" y2="1">
      <stop stopColor="#f6fffe" />
      <stop offset="1" stopColor="#a6ece4" />
    </linearGradient>
    <linearGradient id="side">
      <stop stopColor="#09978f" />
      <stop offset="1" stopColor="#1fcab8" />
    </linearGradient>
    <linearGradient id="shield" x2="1" y2="1">
      <stop stopColor="#40e3c2" />
      <stop offset="1" stopColor="#04a59a" />
    </linearGradient>
  </defs>
  <g stroke="#53cbb8" fill="none" opacity=".55">
    <path d="M5 87h45l18-18h62M21 104h48l14-14h33M26 40h44l18 18h25M220 47h25l20-20h43M197 100h58l14 14h47M235 70h95" />
    {[[5, 87], [21, 104], [27, 40], [308, 27], [316, 114], [325, 70]].map(([x, y]) => <circle key={x} cx={x} cy={y} r="3.5" fill="#92e7d7" />)}
  </g>
  <ellipse cx="168" cy="123" rx="99" ry="16" fill="#27ae9f" opacity=".13" />
  {[48, 23, -2].map((y, i) => <g transform={'translate(0 ' + y + ')'} key={y}>
    <path d="M88 49v18q0 5 7 8l66 23q9 3 18 0l62-23q6-2 6-7V49" fill="url(#side)" />
    <path d="M88 49v18q0 5 7 8l66 23q9 3 10 2V77Z" fill="#106974" />
    <path d="M95 43l64-23q10-4 20 0l62 23q13 5 0 11l-62 23q-10 4-19 0L95 54q-14-5 0-11Z" fill="url(#top)" stroke="white" strokeWidth="2" />
    <path d="m104 67 32 11" stroke="#66e4d5" strokeWidth="3" strokeLinecap="round" />
    <circle cx="231" cy="67" r="3" fill="white" />
    <circle cx="221" cy="70" r="2" fill="white" />
  </g>)}
  <path d="m225 51 35 13v25q0 25-35 42-35-17-35-42V64Z" fill="url(#shield)" stroke="white" strokeWidth="5" strokeLinejoin="round" />
  <path d="m209 89 11 11 21-22" fill="none" stroke="white" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
</svg>;
}
