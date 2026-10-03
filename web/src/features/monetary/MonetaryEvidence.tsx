export type MonetaryResult={status:'available'|'blocked';activation:'fixture'|'live';reasons:string[];source_amount:string|null;qualified_observed_exposure:string|null;benchmark_amount:string|null;benchmark_difference:string|null;confirmed_improper_payment:null;policy:{version:string;units?:string|null;payer?:string|null;state?:string|null;service_context?:string|null;denominator?:string|null;currency?:string|null}};
/** Read-only exhibit; qualifying a policy requires trusted operator evidence. */
export function MonetaryEvidence({result}:{result?:MonetaryResult}){
 const available=result?.status==='available';const policy=result?.policy;
 return <section aria-label="Monetary qualification"><h3>Monetary qualification</h3>
 {!available&&<p>Amounts are unreconciled source diagnostics; monetary comparison is not qualified.</p>}
 {result?.activation==='fixture'&&<p>Fictional qualification fixture; live use remains blocked.</p>}
 {result?.reasons.map(reason=><p key={reason}>{reason}</p>)}
 {available&&<table><caption>Separate monetary metrics, {policy?.currency}</caption><thead><tr><th>Metric class</th><th>Amount</th></tr></thead><tbody>
 <tr><th>Source amount diagnostic</th><td>{result.source_amount??'Unavailable'}</td></tr>
 <tr><th>Qualified observed exposure</th><td>{result.qualified_observed_exposure??'Unavailable'}</td></tr>
 <tr><th>Approved benchmark amount</th><td>{result.benchmark_amount??'Unavailable'}</td></tr>
 <tr><th>Benchmark difference</th><td>{result.benchmark_difference??'Unavailable'}</td></tr>
 <tr><th>Confirmed improper payment</th><td>Not established</td></tr></tbody></table>}
 {policy?<><p>Policy version: <span>{policy.version}</span></p>
 <p>Units: {policy.units??'Unavailable'} · Payer: {policy.payer??'Unavailable'} · State: {policy.state??'Unavailable'}</p>
 <p>Service context: {policy.service_context??'Unavailable'}</p><p>Denominator: {policy.denominator??'Unavailable'}</p>
 <details><summary>Exact monetary policy</summary><pre>{JSON.stringify(policy,null,2)}</pre></details></>:<p>Policy: unavailable</p>}
 </section>;
}
