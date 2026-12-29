import {render,screen,fireEvent} from '@testing-library/react';
import {expect,it} from 'vitest';
import {Quality} from './Quality';

const result={policy_version:'v1', status:'blocked', blocked:true, omitted:4, resolved:['r1'],checks:[
 {id:'a',code:'citation',severity:'blocking',owner:'ana',action:'Pin a supporting exhibit.',evidence_refs:['abc']},
 {id:'b',code:'request',severity:'gap',owner:'team',action:'Prepare the request.',evidence_refs:[]},
]};
it('distinguishes blocked, missing and cleared checks and links evidence inside the case',()=>{
 const {rerender}=render(<Quality data={result}/>);
 expect(screen.getByText(/Pin a supporting/)).toBeVisible();
 expect(screen.getByRole('link',{name:/abc/})).toHaveAttribute('href','#abc');
 const link=screen.getByRole('link');
 fireEvent.click(link);
 const details=document.createElement("details");
 details.id="abc"; details.appendChild(document.createElement('summary')); document.body.appendChild(details);
 fireEvent.click(link); expect(details.open).toBe(true); details.remove();
 expect(screen.getByText(/4 additional/)).toBeVisible();
 expect(screen.getByText(/1 resolved/)).toBeVisible();
 rerender(<Quality data={{...result,status:'clear',blocked:false,checks:[],resolved:[],omitted:0}}/>);
 expect(screen.getByText(/No outstanding/)).toBeVisible();
 expect(screen.queryByRole('link')).toBeNull();
 rerender(<Quality data={{}}/>);
 expect(screen.getByRole('alert')).toBeVisible();
});
