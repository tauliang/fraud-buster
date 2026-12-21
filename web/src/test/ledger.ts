const paid = {
  complete:true, submitted_lines:2, distinct_claims:1, paid_lines:1, distinct_service_dates:1,
  covered_units:4, net_paid_cents:8000, reversed_cents:10000, reversed_lines:0, denied_lines:0,
  voided_lines:0, unresolved_lines:0, unmatched_lines:0,
};
export const ledger = ({
  source_version:'v1', as_of:'2025-12-31',
  months:Array.from({length:9},(_,i)=>{
    const record = i===6?paid:{...paid,complete:false,net_paid_cents:null};
    return {...record,month:new Date(Date.UTC(2022,i+5,1)).toISOString().slice(0,7),
      published_lines:i===6?1:null,published_gap:i===6?0:null,
      release_counts:{included:1,filtered:0,withheld:0,unlinked:0},
      payers:[{...record,program:'A',payer:'B',policy_version:i===6?'edition-1':null}]};
  }),
  lines:[
    {line_id:'one',month:'2022-12',status:'paid',submissions:2,units:4,net_paid_cents:8000,
      adjustment_cents:-10000,reason:null,patient_key:'must-be-removed'},
    {line_id:'two',month:'2023-01',status:'unresolved',submissions:1,units:null,net_paid_cents:null,
      adjustment_cents:null,reason:'broken_lineage'},
  ],
});
