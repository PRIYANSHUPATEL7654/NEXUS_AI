import type { ReactNode } from "react";

import { parseDate } from "../lib/dates";

export function Notice({kind="info",children}:{kind?:"info"|"success"|"warning"|"error";children:ReactNode}) {
  return <div className={`notice ${kind}`} role={kind==="error"?"alert":"status"}>{children}</div>;
}
export function Busy({label="Loading…"}:{label?:string}) { return <div className="inline-busy"><span className="loader" />{label}</div>; }
export function Empty({children}:{children:ReactNode}) { return <div className="empty-state compact-empty">{children}</div>; }
export function Status({value}:{value:string}) { return <span className={`record-status status-${value}`}>{value.replaceAll("_"," ")}</span>; }
export const readableDate = (value:string|null|undefined) => value ? parseDate(value).toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"}) : "No date";
/** "2026-12" as "December 2026". */
export const monthLabel = (value:string) => /^\d{4}-\d{2}$/.test(value) ? parseDate(`${value}-01`).toLocaleDateString(undefined,{month:"long",year:"numeric"}) : value;
export const money = (value:string|number,currency="INR") => new Intl.NumberFormat(currency==="INR"?"en-IN":undefined,{style:"currency",currency,maximumFractionDigits:2}).format(Number(value));
export const minutes = (value:number) => value < 60 ? `${value} min` : `${Math.floor(value/60)}h ${value%60}m`;
export const minuteRange = (low:number, high:number) => low === high ? minutes(low) : `${minutes(low)}–${minutes(high)}`;
export function Tabs<Key extends string>({tabs,selected,onSelect}:{tabs:[Key,string][];selected:Key;onSelect:(key:Key)=>void}) {
  return <div className="tab-row">{tabs.map(([key,label])=><button type="button" key={key} aria-pressed={key===selected} onClick={()=>onSelect(key)}>{label}</button>)}</div>;
}
export function FieldError({message}:{message:string}) { return message ? <Notice kind="error">{message}</Notice> : null; }
