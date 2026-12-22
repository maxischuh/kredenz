import {describe,expect,it} from 'vitest';
import {validQuantity} from './QuantityField';
import {localMinute,localInput} from './TimestampField';

describe('shopping form boundaries',()=>{
 it('validates exact four-place quantities without binary rounding',()=>{
  expect(validQuantity('9999999999.9999')).toBe(true);
  expect(validQuantity('10000000000')).toBe(false);
  expect(validQuantity('0.0001',true)).toBe(true);
  expect(validQuantity('0.00001')).toBe(false);
  expect(validQuantity('1.00000')).toBe(true);
  expect(validQuantity('000000000000001.25')).toBe(true);
 });
 it('rejects unknown, negative, exponent and locale text at the canonical boundary',()=>{
  for(const value of ['','-1','NaN','Infinity','1e3','1,5'])expect(validQuantity(value)).toBe(false);
  expect(validQuantity('0',true)).toBe(false);
  expect(validQuantity('0')).toBe(true);
 });
 it('shows wall times in the household zone independently of the UI or browser zone',()=>{
  expect(localMinute('2027-01-04T20:30:00Z','Europe/Berlin')).toBe('2027-01-04T21:30');
  expect(localMinute('2027-01-04T20:30:00Z','Asia/Kathmandu')).toBe('2027-01-05T02:15');
  expect(localInput('2027-01-04T20:30:45.123456Z','Europe/Berlin')).toBe('2027-01-04T21:30:45.123');
 });
});
