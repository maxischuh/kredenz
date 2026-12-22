import {expect,it} from 'vitest';
import {responseError} from './client';

it('keeps scalar parameters and lists only string reasons',()=>{
 const error=responseError(409,{error:{code:'ACTUAL_SAFETY_CONFLICT',params:{current_revision:2,reasons:['DEADLINE_UNKNOWN',3,null],nested:{private:true}},message:'diagnostic'}});
 expect(error.code).toBe('ACTUAL_SAFETY_CONFLICT');
 expect(error.params).toEqual({current_revision:2});
 expect(error.reasons).toEqual(['DEADLINE_UNKNOWN']);
});
it('tolerates malformed error bodies',()=>{
 for(const body of [null,'text',{error:{params:['x']}},{error:{code:'X',params:{reasons:'DEADLINE_UNKNOWN'}}}])expect(responseError(500,body).reasons).toEqual([]);
});
