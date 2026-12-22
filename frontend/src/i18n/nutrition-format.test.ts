import {expect,test} from 'vitest';
import {formatAmount,formatExactDecimal} from './format';
test('pre-rounded scores keep exact decimal digits without binary conversion',()=>{
 expect(formatExactDecimal('1.00','de')).toBe('1,00');expect(formatExactDecimal('0.65','en')).toBe('0.65');
 expect(formatExactDecimal('12345678901234567.01','de')).toBe('12.345.678.901.234.567,01');
 expect(formatExactDecimal('-0.01','en')).toBe('-0.01');
 expect(()=>formatExactDecimal('1,2','de')).toThrow();
});
test('amounts keep short decimals and shorten endless fractions',()=>{
 expect(formatAmount('12.5','g','en')).toBe('12.5');expect(formatAmount('1250','ml','de')).toBe('1.250');
 expect(formatAmount('117.2727272727272727272727273','g','en')).toBe('117');
 expect(formatAmount('6.818181818181818181818181818','g','de')).toBe('6,82');
 expect(formatAmount('0.3333333333333333333333333333','count','en')).toBe('0.333');
 expect(formatAmount('1234.567','kg','en')).toBe('1,235');expect(formatAmount('0.0416666667','g','en')).toBe('0.0417');
});
