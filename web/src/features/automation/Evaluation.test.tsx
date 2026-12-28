import {render,screen} from '@testing-library/react';
import {it,expect} from 'vitest';
import {Evaluation} from './Evaluation';

it('requires independent outcomes and separates governance from promotion',()=>{
  const {rerender}=render(<Evaluation data={null}/>);
  expect(screen.getByText(/Insufficient evidence/)).toBeVisible();
  const current={selected:12,supported:4,known_false_positives:3,concerns_per_hour:null};
  const study={current,candidate:{...current,concerns_per_hour:2},coverage:{n:24,total:36},
    recommendation:'hold',reasons:['subgroup_harm'],controls:{missed:0,total:8},
    effort:{status:'measured',pairs:8,reduction:0.76,exception_minutes:30,correction_minutes:12}};
  rerender(<Evaluation data={study}/>);
  expect(screen.getByText(/76%/)).toBeVisible();
  expect(screen.getByText(/subgroup harm/)).toBeVisible();
  rerender(<Evaluation data={{...study,controls:{missed:null,total:0},effort:{...study.effort,reduction:null}}}/>);
  expect(screen.getByText(/Insufficient evidence/)).toBeVisible();
});
