import { useState } from 'react';
import { z } from 'zod';
import { request } from '../../api/client';
import { useResource } from '../../api/useResource';

const schema = z.object({
  items: z.array(z.object({
    case_id: z.string().uuid(), title: z.string(), version: z.number(), owner: z.string(), priority: z.string(),
    kind: z.string(), status: z.string(), task_id: z.string().regex(/^[a-f0-9]{64}$/).optional(),
    question: z.string().optional(), round_id: z.string().optional(), source_version: z.number().optional(),
    questions: z.array(z.object({question:z.string(), due_date:z.string().nullish()})).optional(),
    evidence_refs: z.array(z.string()).optional(), due_at: z.string().nullish(), reason: z.string().optional(),
    next_step: z.string().optional(), custodian: z.string().nullish(), age_days: z.number().optional(),
    last_action: z.string().optional(), deadline_state: z.string().optional(),
    change: z.string().optional(), dependency: z.string().optional(),
  })),
});
type Task = z.infer<typeof schema>['items'][number];
type Props = { currentId?: string; onCaseOpened?: (id:string)=>void };

function ResponseButtons({task, refresh}:{task:Task; refresh:()=>void}) {
  const [reason,setReason]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  async function send(action:string) {
    setBusy(true);
    setError('');
    try {
      const check=action==='reassess';
      const payload=check?{version:task.version,reason}:{action,version:task.version,reason:action==='decline'?reason:''};
      await request('/v1/tasks/'+task.task_id+(check?'/reassess':''), z.object({status:z.string()}), {
        method:'POST',body:JSON.stringify(payload),
      });
      refresh();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return <>
    {error && <p role="alert">{error}</p>}
    {task.kind==='handoff' ? <>
      <button type="button" disabled={busy} onClick={()=>send('accept')}>Accept</button>
      <label>Reason for declining<input value={reason} maxLength={1000} onChange={e=>setReason(e.target.value)}/></label>
      <button type="button" disabled={busy || !reason.trim()} onClick={()=>send('decline')}>Decline</button>
    </> : ['reassessment','proposed_reopening'].includes(task.kind) ? <>
      <label>Verification rationale<input value={reason} maxLength={1000} onChange={e=>setReason(e.target.value)}/></label>
      <button type="button" disabled={busy || !reason.trim()} onClick={()=>send('reassess')}>Record reassessment</button>
    </> : <button type="button" disabled={busy} onClick={()=>send('acknowledge')}>Acknowledge</button>}
  </>;
}

function Items({currentId,onCaseOpened}:Props) {
  const {data,error,retry,loading}=useResource('tasks',signal=>request('/v1/tasks',schema,{signal}));
  const [kind,setKind]=useState('');
  const [status,setStatus]=useState('');
  const tasks=data?.items ?? [];
  const visible=tasks.filter(t=>(!kind || t.kind===kind) && (!status || (t.deadline_state || t.status)===status));
  return <>
    <div className="case-filters">
      <label>Task type<select value={kind} onChange={e=>setKind(e.target.value)}>
        <option value="">All types</option>
        {[...new Set(tasks.map(t=>t.kind))].sort().map(k=><option key={k} value={k}>{k.replaceAll('_',' ')}</option>)}
      </select></label>
      <label>Task status<select value={status} onChange={e=>setStatus(e.target.value)}>
        <option value="">All statuses</option>
        {[...new Set(tasks.map(t=>t.deadline_state || t.status))].sort().map(k=><option key={k} value={k}>{k.replaceAll('_',' ')}</option>)}
      </select></label>
      <button type="button" onClick={retry} disabled={loading}>Refresh tasks</button>
    </div>
    {error && <p role="alert">{error.message}</p>}
    {data && !visible.length && <p role="status">No matching tasks.</p>}
    <ol>{visible.map(t=><li key={t.task_id || [t.case_id,t.kind,t.round_id].join('/')}>
      <a href={'#cases/'+t.case_id} aria-current={t.case_id===currentId?'location':undefined}
        onClick={event=>{
          if(!event.altKey && !event.shiftKey && !event.ctrlKey && !event.metaKey) onCaseOpened?.(t.case_id);
        }}>{t.title}</a>
      <p><strong>{t.kind.replaceAll('_',' ')}</strong> · {t.deadline_state || t.status} · {t.owner} · {t.priority} priority · Case v{t.version}</p>
      {t.source_version && <p>Handoff version {t.source_version}</p>}
      {t.question && <p>{t.question} {t.round_id && '· Round '+t.round_id}</p>}
      {t.questions?.map((q,i)=><p key={i}>{q.question} · {q.due_date || 'No deadline'}</p>)}
      {t.evidence_refs?.map(id=><p key={id}><a href={'#cases/'+t.case_id}>Review evidence {id.slice(0,12)}</a></p>)}
      {t.due_at && <p>Due <time dateTime={t.due_at}>{t.due_at}</time></p>}
      {t.age_days!==undefined && <p>Open for {t.age_days} days</p>}
      {t.custodian && <p>Custodian · {t.custodian}</p>}
      {t.last_action && <p>Last action · {t.last_action}</p>}
      {t.change && <p>{t.change} · {t.dependency}</p>}
      <p>{t.reason} {t.next_step}</p>
      {t.task_id && t.status==='pending' && <ResponseButtons task={t} refresh={retry}/>}
    </li>)}</ol>
  </>;
}

export function TaskInbox(props:Props) {
  const [open,setOpen]=useState(false);
  return <section aria-label="My review tasks">
    <button type="button" aria-expanded={open} onClick={()=>setOpen(!open)}>Review tasks</button>
    {open && <Items {...props}/>}
  </section>;
}
