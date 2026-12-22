import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it} from 'vitest';
import {changeLanguage,setAccountLanguage,setDefaultLanguage} from './index';
import {useDecimalInput} from './useDecimalInput';

beforeEach(()=>{localStorage.clear();setAccountLanguage(null);setDefaultLanguage('de');});
afterEach(()=>cleanup());
function Form(){const input=useDecimalInput();return <><input aria-label="quantity" value={input.value} onChange={event=>input.change(event.target.value)}/><output>{input.value ? (()=>{try{return input.parse();}catch{return 'incomplete';}})() : ''}</output><button onClick={()=>input.reset('1234.5')}>Reset</button></>;}
it('preserves the exact decimal across language changes without grouping editable values',async()=>{
 render(<Form/>);
 fireEvent.change(screen.getByLabelText('quantity'),{target:{value:'1,0001'}});
 await act(async()=>changeLanguage('en'));
 expect((screen.getByLabelText('quantity') as HTMLInputElement).value).toBe('1.0001');
 expect(screen.getByRole('status').textContent).toBe('1.0001');
 fireEvent.click(screen.getByRole('button',{name:'Reset'}));
 expect((screen.getByLabelText('quantity') as HTMLInputElement).value).toBe('1234.5');
 await act(async()=>changeLanguage('de'));
 expect((screen.getByLabelText('quantity') as HTMLInputElement).value).toBe('1234,5');
});
it('keeps incomplete drafts intact rather than interpreting ambiguous separators',async()=>{
 render(<Form/>);
 fireEvent.change(screen.getByLabelText('quantity'),{target:{value:'1,'}});
 await act(async()=>changeLanguage('en'));
 expect((screen.getByLabelText('quantity') as HTMLInputElement).value).toBe('1,');
 expect(screen.getByRole('status').textContent).toBe('incomplete');
});
