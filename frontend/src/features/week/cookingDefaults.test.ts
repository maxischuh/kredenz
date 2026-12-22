import {expect,it} from 'vitest';
import {currentMinute,isFrozen,latest,mealPortions,resumedDeadline,suggestedPortions} from './cookingDefaults';

it('starts at the current whole minute and never in the future',()=>{
 expect(currentMinute(new Date('2027-01-04T18:30:59.999Z'))).toBe('2027-01-04T18:30:00.000Z');
});
it('sums decimal servings exactly',()=>{
 expect(mealPortions({diners:[{portions:'0.1'},{portions:'0.2'}]})).toBe('0.3');
 expect(mealPortions({diners:[{portions:'2'},{portions:'0.0001'},{portions:'1.5'}]})).toBe('3.5001');
 expect(mealPortions({diners:[]})).toBe('0');
});
it('suggests the planned servings but never more than exist',()=>{
 expect(suggestedPortions('2','3')).toBe('2');
 expect(suggestedPortions('2.5','2')).toBe('2');
 expect(suggestedPortions('0','1.5')).toBe('1.5');
});
it('resumes only the time left when the dish was frozen',()=>{
 expect(resumedDeadline('2027-01-04T11:00:00Z','2027-01-03T13:00:00Z','2027-02-01T16:00:00+01:00')).toBe('2027-02-02T13:00:00.000Z');
});
it('distinguishes frozen from thawed food and compares instants, not text',()=>{
 expect(isFrozen({frozen_at:'2027-01-03T13:00:00Z',thawed_at:null})).toBe(true);
 expect(isFrozen({frozen_at:'2027-01-03T13:00:00Z',thawed_at:'2027-01-05T13:00:00Z'})).toBe(false);
 expect(isFrozen({})).toBe(false);
 expect(latest('2027-01-03T14:00:00+02:00','2027-01-03T13:00:00Z')).toBe('2027-01-03T13:00:00Z');
});
