import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,test,vi} from 'vitest';
import {initializeI18n,setAccountLanguage} from '../../i18n';
import {UpdateSettings} from './UpdateSettings';

const page='https://example.invalid/v2.0.0';
/** Answers in order; the last answer of a path repeats. Null is a server that does not answer. */
function server(answers:Record<string,(object|null)[]>){
  const calls:string[]=[];
  vi.stubGlobal('fetch',vi.fn(async(url:string,options:RequestInit)=>{
    const name=(options.method??'GET')+' '+url.replace('/api/v1/admin/updates','');calls.push(name);
    const list=answers[name];const body=list.length>1?list.shift():list[0];
    if(!body)throw new TypeError('Failed to fetch');
    const failed='error' in body;
    return new Response(JSON.stringify(body),{status:failed?409:200});
  }));
  return calls;
}
const state=(value:string|null,version='1.0.0',output='')=>({version,state:value,output});
const press=async(name:string)=>fireEvent.click(await screen.findByRole('button',{name}));

beforeEach(()=>{localStorage.clear();setAccountLanguage(null);initializeI18n();});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

test('nothing is asked of GitHub until a person checks',async()=>{
  const calls=server({'GET ':[state('idle')],'GET /newest':[{version:'1.0.0',newest:'1.0.0',page:null}]});
  render(<UpdateSettings/>);
  await screen.findByText('Version 1.0.0 is installed.');expect(calls).toEqual(['GET ']);
  await press('Check for updates');await screen.findByText('Version 1.0.0 is the newest one.');
  expect(screen.queryByRole('button',{name:'Update now'})).toBeNull();
});

test('an update survives the time without a server and offers the new version',async()=>{
  const calls=server({'GET ':[state('idle'),state('running'),null,state(null),null,state('running','2.0.0'),state('idle','2.0.0')],
    'GET /newest':[{version:'1.0.0',newest:'2.0.0',page}],'POST ':[state('running')]});
  render(<UpdateSettings pause={5}/>);
  await screen.findByText('Version 1.0.0 is installed.');await press('Check for updates');
  expect((await screen.findByRole('link',{name:'What’s new'})).getAttribute('href')).toBe(page);
  await press('Update now');await screen.findByText(/The update is running/);
  await screen.findByRole('button',{name:'Open the new version'});screen.getByText('Version 2.0.0 is installed.');
  expect(calls.filter(call=>call==='POST ')).toHaveLength(1);
});

test('a lost answer to the start is not taken for a failure',async()=>{
  server({'GET ':[state('idle'),state('idle','2.0.0')],'GET /newest':[{version:'1.0.0',newest:'2.0.0',page}],'POST ':[null]});
  render(<UpdateSettings pause={5}/>);
  await screen.findByText('Version 1.0.0 is installed.');await press('Check for updates');await press('Update now');
  await screen.findByRole('button',{name:'Open the new version'});expect(screen.queryByRole('alert')).toBeNull();
});

test('a failed update says what still runs and shows the log',async()=>{
  server({'GET ':[state('running'),state('failed','1.0.0','no space left')]});
  render(<UpdateSettings pause={5}/>);
  await screen.findByText('The update did not finish. Version 1.0.0 is still running.');screen.getByText('no space left');
  expect((screen.getByRole('button',{name:'Check for updates'}) as HTMLButtonElement).disabled).toBe(false);
});

test('without the updater the page names the command',async()=>{
  server({'GET ':[state(null)],'GET /newest':[{version:'1.0.0',newest:'2.0.0',page:null}]});
  render(<UpdateSettings/>);
  await screen.findByText('Version 1.0.0 is installed.');await press('Check for updates');
  await screen.findByText(/run \.\/update\.sh on the server/);expect(screen.queryByRole('button',{name:'Update now'})).toBeNull();
});

test('an updater that never returns ends the waiting',async()=>{
  server({'GET ':[state('running'),state(null)]});
  render(<UpdateSettings pause={1}/>);
  await screen.findByText(/The update is running/);await screen.findByRole('button',{name:'Check for updates'});
});
