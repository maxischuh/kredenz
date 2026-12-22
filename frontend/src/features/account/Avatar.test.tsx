import {cleanup,fireEvent,render} from '@testing-library/react';
import {afterEach,expect,it} from 'vitest';
import {Avatar} from './Avatar';
import {centerSquare} from './picture';

afterEach(cleanup);

it('shows the initial on the chosen color',()=>{
  const {container}=render(<Avatar login="älva" color="blue"/>);
  expect(container.textContent).toBe('Ä');
  expect(container.querySelector('.avatar')?.getAttribute('data-color')).toBe('blue');
});
it('falls back to the initial while a picture cannot load and tries a newer one',()=>{
  const {container,rerender}=render(<Avatar login="alex" pictureId="one"/>);
  fireEvent.error(container.querySelector('img')!);
  expect(container.querySelector('img')).toBeNull();
  expect(container.textContent).toBe('A');
  rerender(<Avatar login="alex" pictureId="two"/>);
  expect(container.querySelector('img')?.getAttribute('src')).toBe('/api/v1/me/avatar/picture?v=two');
});
it('crops the center of wide and tall photos',()=>{
  expect(centerSquare(400,300)).toEqual({x:50,y:0,side:300});
  expect(centerSquare(300,500)).toEqual({x:0,y:100,side:300});
});
