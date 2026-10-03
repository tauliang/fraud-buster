import { render,screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect,it } from 'vitest';
import { App } from './App';
import { mockApi } from './test/fixtures';
it('signs in with verified claims, selects a release and signs out',async()=>{
 mockApi({});render(<App/>);
 await userEvent.type(screen.getByLabelText('Access token'),'fictional-token');
 await userEvent.click(screen.getByRole('button',{name:'Sign in'}));
 expect(await screen.findByText('Signed in as fictional-analyst')).toBeVisible();
 await screen.findByRole('button',{name:/Inspect/});
 await userEvent.click(screen.getByRole('button',{name:'Data health'}));
 await userEvent.click(screen.getByRole('button',{name:'Providers'}));
 expect(screen.getByText(/Select a signal to inspect/)).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'Runs'}));
 await userEvent.type(screen.getByLabelText('Run ID'),'fictional-run');await userEvent.click(screen.getByRole('button',{name:'Open run'}));
 expect(await screen.findByText('Stage: complete')).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'Sign out'}));
 expect(screen.getByLabelText('Access token')).toHaveValue('');
});
it('shows sign-in failures and empty authorized releases',async()=>{
 const state=mockApi({sessionFails:true});render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 expect(await screen.findByRole('alert')).toHaveTextContent('Sign in again');state.sessionFails=false;state.noSnapshots=true;
 await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 expect(await screen.findByText('No authorized published snapshots are available')).toBeVisible();
});
it('offers retry for failed snapshot discovery and rejects failed run reads',async()=>{
 const state=mockApi({snapshotsFail:true});render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 await screen.findByRole('alert');state.snapshotsFail=false;await userEvent.click(screen.getByRole('button',{name:'Retry snapshots'}));
 await screen.findByRole('button',{name:/Inspect/});await userEvent.click(screen.getByRole('button',{name:'Runs'}));
 state.runFail=true;await userEvent.type(screen.getByLabelText('Run ID'),'bad');await userEvent.click(screen.getByRole('button',{name:'Open run'}));
 expect(await screen.findByRole('alert')).toHaveTextContent('Request could not be completed');
});
