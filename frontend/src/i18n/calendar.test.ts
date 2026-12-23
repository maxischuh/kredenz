import {expect,test} from 'vitest';
import {addDays,formatWeek,mondayForInstant,weekdayForInstant} from './format';

test('week defaults use the configured household calendar across UTC and DST boundaries',()=>{
  const instant=new Date('2027-01-03T23:30:00Z');
  expect(mondayForInstant(instant,'Europe/Berlin')).toBe('2027-01-04');
  expect(mondayForInstant(instant,'America/New_York')).toBe('2026-12-28');
  expect(mondayForInstant(new Date('2027-03-28T22:30:00Z'),'Europe/Berlin')).toBe('2027-03-29');
});
test('names the days of a week without years, also across New Year',()=>{
  expect(formatWeek('2027-01-04','en')).toMatch(/^4\s?–\s?10 Jan$/);expect(formatWeek('2026-12-28','en')).toBe('28 Dec – 3 Jan');
  expect(formatWeek('2026-12-28','de')).toBe('28. Dez. – 3. Jan.');
  expect(addDays('2026-12-28',7)).toBe('2027-01-04');
  // Late on a Sunday in Berlin is still Sunday, although it is Monday further east.
  expect(weekdayForInstant(new Date('2027-01-03T22:30:00Z'),'Europe/Berlin')).toBe(6);expect(weekdayForInstant(new Date('2027-01-03T23:30:00Z'),'Europe/Berlin')).toBe(0);
});
