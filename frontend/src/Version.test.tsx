import {cleanup,render} from '@testing-library/react';
import {afterEach,expect,test} from 'vitest';
import {VersionLabel,version} from './Version';
import packageInfo from '../package.json';

afterEach(cleanup);
test('the version comes from the package and beta releases carry a beta',()=>{
  expect(version).toBe(packageInfo.version);
  const {container,rerender}=render(<VersionLabel value="0.3.0-beta.2"/>);
  expect(container.textContent).toBe('Version 0.3.0 βBeta');expect(container.querySelector('p')!.title).toBe('0.3.0-beta.2');
  rerender(<VersionLabel value="1.0.0"/>);
  expect(container.textContent).toBe('Version 1.0.0');
});
