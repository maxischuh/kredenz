import {expect,test} from 'vitest';
import {formatExactDecimal} from './format';
test('pre-rounded scores keep exact decimal digits without binary conversion',()=>{
 expect(formatExactDecimal('1.00','de')).toBe('1,00');expect(formatExactDecimal('0.65','en')).toBe('0.65');
 expect(formatExactDecimal('12345678901234567.01','de')).toBe('12.345.678.901.234.567,01');
 expect(formatExactDecimal('-0.01','en')).toBe('-0.01');
 expect(()=>formatExactDecimal('1,2','de')).toThrow();
});
