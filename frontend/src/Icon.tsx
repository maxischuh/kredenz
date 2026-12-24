const paths = {
  bowl:'M2 11h20a10 10 0 0 1-20 0ZM9 21h6M7 7c2-2-2-3 0-5m5 5c2-2-2-3 0-5m5 5c2-2-2-3 0-5',
  unlock:'M5 10h14v11H5ZM8 10V7a4 4 0 0 1 8 0M12 14v3',
  sliders:'M3 7h3m4 0h11M3 17h11m4 0h3M10 7a2 2 0 1 0-4 0 2 2 0 1 0 4 0M18 17a2 2 0 1 0-4 0 2 2 0 1 0 4 0',
  search:'M10.5 3a7.5 7.5 0 1 1 0 15 7.5 7.5 0 1 1 0-15M16 16l5 5',
  upload:'M4 15v5h16v-5M12 15V3m-5 5 5-5 5 5',

  discover:'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20Z M16.5 7.5 14 14l-6.5 2.5L10 10Z',
  week:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18M8 14h1m3 0h1m3 0h1m-9 3h1m3 0h1',
  shop:'M2 9h20l-2.5 10q-.3 1-1.5 1H6q-1.2 0-1.5-1ZM6 9l4-6m8 6-4-6m-6 10 .5 3m3.5-3v3m4-3-.5 3',
  books:'M4 4v16m4-16v16M12 5l4-1 3.75 15-4 1Z',
  yes:'M12 21 3.8 12.5C-2 6.4 6 0 12 6.7 18 0 26 6.4 20.2 12.5Z',
  no:'M5 5l14 14M5 19 19 5',
  maybe:'M7 8c0-6.8 10-6.8 10-.4 0 3.8-5 3.3-5 7.2M12 20v.2',
  fav:'M12 2l3.1 6.4L22 9.5l-5 5 1.2 7L12 18l-6.2 3.5 1.2-7-5-5 6.9-1.1Z',
  next:'m9 6 6 6-6 6',back:'m15 6-6 6 6 6', down:'m6 9 6 6 6-6',plus:'M4 12h16M12 4v16',minus:'M4 12h16',
  undo:'M9 4 3 10l6 6M4 10h10q7 0 7 6t-7 6',reset:'M4 5v6h6M4 11a8.6 8.6 0 1 1 2 7',
  clock:'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20M12 6v6l4 2',
  check:'m4 12 5 5L20 6',lock:'M5 10h14v11H5ZM8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  info:'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20M12 11v6M12 7v.3',
  leaf:'M5 18C0 5 12 7 21 3c0 12-4 19-16 15Zm-2 3 11-11',
  moon:'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  snow:'M12 2v20M3.3 7l17.4 10M3.3 17 20.7 7M9 4l3 3 3-3m-6 16 3-3 3 3M4 10l4-1-1-4m10 14-1-4 4-1M4 14l4 1-1 4M17 5l-1 4 4 1',
  cloud:'M6 18a5 5 0 0 1 0-10 6 6 0 0 1 11.6 1A4.5 4.5 0 0 1 18 18H6ZM9 13l2 2 4-4',
  offline:'M3 3l18 18M2 9q2-2 4-2.5m4-1q6-1 12 3.5M5 13q3-3 6-3m4 0 4 3M9 17q3-3 6 0M12 20h.1',
  expand:'M14 4h6v6M20 4l-7 7M10 20H4v-6m0 6 7-7',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  arrow:'M3 12h18m-7-7 7 7-7 7',
  spark:'M10 4q0 8 8 9-8 1-8 9-1-8-9-9 8-1 9-9ZM19 1v6m-3-3h6',
  drag:'M8 6h.1M16 6h.1M8 12h.1M16 12h.1M8 18h.1M16 18h.1',
  swap:'M3 8h17l-5-5M21 16H4l5 5',
  bag:'M5 7h14l2 14H3ZM9 9V6a3 3 0 0 1 6 0v3'
}
export type SymbolName=keyof typeof paths
export function Icon({name,size=22}:{name:SymbolName,size?:number}){
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeLinecap="round" strokeLinejoin="round" strokeWidth={name==='drag'?3:1.5}><path d={paths[name]}/></svg>
}
