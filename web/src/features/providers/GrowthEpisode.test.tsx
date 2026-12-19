import {render,screen} from '@testing-library/react';
import {expect,it} from 'vitest';
import userEvent from '@testing-library/user-event';
import {GrowthEpisode} from './GrowthEpisode';

it('opens a window and follows the source coordinates, even with missing roles',async()=>{
 const user=userEvent.setup();
 const entry={start_month:'2020-02',end_month:'2020-10',baseline:'22',counts:[22,22,22,22,22,22,104,106,108],
  calculation:{scoring_ratios:[{display:'4.73'},{display:'4.82'},{display:'4.91'}],
    trigger:{ratio_multiplier:'4',minimum_lines:100}},
  largest_cell_share:1,known_concentration:null,coverage:0,first_row:{physical_ordinal:31,row_group:2,row_in_group:3},rows:9,rows_hash:'a'.repeat(64)};
 render(<GrowthEpisode episode={{windows:[entry,{...entry,end_month:'2020-11',known_concentration:.25,coverage:.5}]}} id="demo"/>);
 await user.click(screen.getByText('Growth episode (2 windows)'));
 expect(screen.getByText('Unavailable')).toBeVisible();
 expect(screen.getAllByText(/Monthly servicing ID coverage is unavailable/)).toHaveLength(2);
 expect(screen.getAllByText(/4.73×, 4.82×, 4.91×/)).toHaveLength(2);
 expect(screen.getAllByText(/above 4× the median and at least 100/)).toHaveLength(2);
 expect(screen.getByText('25%')).toBeVisible();
 const link=screen.getAllByRole('link')[0];
 await user.click(link);
 expect(document.querySelector(link.getAttribute('href')!)).toHaveTextContent('ordinal 31');
});
it('omits a timeline for an unflagged observation',()=>{
 const {container}=render(<GrowthEpisode episode={{windows:[]}} id="test"/>);
 expect(container).toBeEmptyDOMElement();
});
