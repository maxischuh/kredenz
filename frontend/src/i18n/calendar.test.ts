import {expect,test} from 'vitest';
import {mondayForInstant} from './format';

test('week defaults use the configured household calendar across UTC and DST boundaries',()=>{
  const instant=new Date('2027-01-03T23:30:00Z');
  expect(mondayForInstant(instant,'Europe/Berlin')).toBe('2027-01-04');
  expect(mondayForInstant(instant,'America/New_York')).toBe('2026-12-28');
  expect(mondayForInstant(new Date('2027-03-28T22:30:00Z'),'Europe/Berlin')).toBe('2027-03-29');
});
