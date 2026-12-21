import {useState} from 'react';

export const titles={identifiers:'Where did the servicing IDs disappear?',volume:'What explains the increase in lines?'};
export type QuestionId=keyof typeof titles;
type Question={status:string,owner:string,due_date:string|null,hypothesis:string,checks:{hypothesis:string,record:string}[],contrary:string,rationale:string,citation:string|null};
export type Investigation={
  questions:Record<QuestionId,Question>,approved_on:string|null,
  milestones:{day:number,hours:number,actual_minutes:number,task:string,due?:string,done:boolean}[]
};
export type Apply=(action:string,parameters:Record<string,unknown>)=>void;
export type Choice={value:string,label:string};

function Editor({id,item,apply,choices}:{id:QuestionId,item:Question,apply:Apply,choices:Choice[]}){
 const [hypothesis,set]=useState(item.hypothesis);
 return <form onSubmit={e=>{
   e.preventDefault();
   const f=Object.fromEntries(new FormData(e.currentTarget));
   apply('question',{...f,question_id:id,citation:f.citation||null,due_date:f.due_date||null});
 }}>
   <div className="dd-fields">
     <label>Owner<input required name="owner" defaultValue={item.owner}/></label>
     <label>Due date<input type="date" name="due_date" defaultValue={item.due_date??''}/></label>
     <label>Finding<select name="status" defaultValue={item.status}>{['open','blocked','contested','explained','data_defect','concern'].map(s=><option key={s} value={s}>{s.replace('_',' ')}</option>)}</select></label>
     <label>Hypothesis<select name="hypothesis" value={hypothesis} onChange={e=>set(e.target.value)}>{item.checks.map(c=><option key={c.hypothesis}>{c.hypothesis}</option>)}</select></label>
   </div>
   <p>{item.checks.find(c=>c.hypothesis===hypothesis)!.record}</p>
   <label>Evidence against this explanation<textarea name="contrary" defaultValue={item.contrary} maxLength={500}/></label>
   <label>Reason and next step<textarea name="rationale" defaultValue={item.rationale} maxLength={500} required/></label>
   <label>Supporting evidence<select name="citation" defaultValue={item.citation??''}><option value="">Still needed</option>{choices.map(c=><option key={c.value} value={c.value}>{c.label}</option>)}</select></label>
   <button>Save finding</button>
 </form>;
}

export function Questions({state,apply,editable,choices,today}:{state:Investigation,apply:Apply,editable:boolean,choices:Record<QuestionId,Choice[]>,today:string}){
 return <div>
  <h3>Two questions to resolve</h3>
  <p>Record only case-safe observations. Keep names and protected records in the authorized source system.</p>
  {(['identifiers','volume'] as const).map(id=>{
    const q=state.questions[id];
    return <details key={id}><summary>{titles[id]} · {q.status.replace('_',' ')}</summary>
      <p>{q.owner} · {q.due_date??'No deadline'} {q.due_date&&q.due_date<today&&['open','blocked','contested'].includes(q.status)&&'· Overdue'}</p>
      {editable?<Editor id={id} item={q} apply={apply} choices={choices[id]}/>:<p>{q.hypothesis} · {q.rationale} · {q.contrary}</p>}
    </details>;
  })}
  <details><summary>Assessment milestones · {state.approved_on??'Awaiting sponsor approval'}</summary>
    {!state.approved_on&&editable&&<form onSubmit={e=>{e.preventDefault();apply('approve',{date:new FormData(e.currentTarget).get('date')});}}>
     <label>Recorded sponsor approval<input name="date" type="date" required max={today}/></label><button>Record approval</button></form>}
    {state.milestones.map(m=><form key={m.day} className="dd-fields" onSubmit={e=>{
     e.preventDefault();const f=new FormData(e.currentTarget);
     apply('milestone',{day:m.day,actual_minutes:Number(f.get('minutes')),done:f.has('done')});
    }}>
      <b>Day {m.day} · {m.task} · {m.hours}h planned</b>
      {m.due&&<>{m.due} {!m.done&&m.due<today&&'Overdue'}
      <label>Minutes worked<input name="minutes" type="number" min="0" required disabled={!editable} defaultValue={m.actual_minutes}/></label>
      <label><input type="checkbox" name="done" disabled={!editable} defaultChecked={m.done}/> Complete</label>
      {editable&&<button>Save effort</button>}</>}
    </form>)}
  </details>
 </div>;
}
