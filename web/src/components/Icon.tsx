const paths = {
  projects: 'M3 19V5a1 1 0 0 1 1-1h6l2 3h8a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1ZM3 10h18',
  waveform: 'M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5',
  export: 'M13 4h7v7m0-7L10 14m0-9H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5',
  download: 'M12 3v13m-5-5 5 5 5-5M4 17v3h16v-3',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  refresh: 'M20 10a8 8 0 1 0-1.6 7M20 4v6h-6',
  right: 'm9 6 6 6-6 6', down: 'm6 9 6 6 6-6', back: 'M20 12H4m7-7-7 7 7 7',
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  close: 'M6 6l12 12M6 18 18 6',
  settings: 'M3 7h3m5 0h10M3 17h10m5 0h3M11 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm7 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z',
  film: 'M3 5h18v14H3zM7 5v14M17 5v14M3 10h4m-4 4h4m10-4h4m-4 4h4',
  check: 'm5 12 4 4L19 6',
  monitor: 'M3 4h18v13H3zM8 21h8m-4-4v4',
  flag: 'M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0',
  previous: 'M5 5v14M19 5 9 12l10 7z', next: 'M19 5v14M5 5l10 7-10 7z',
  play: 'M6 4v16l13-8Z', pause: 'M5 4h4v16H5zm10 0h4v16h-4z',
  speaker: 'M3 9h4l5-5v16l-5-5H3zM16 8q3 4 0 8m3-11q5 7 0 14',
  muted: 'M3 9h4l5-5v16l-5-5H3zM16 10l5 5m0-5-5 5',
  fullscreen: 'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  transcript: 'M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h3',
  captions: 'M2 5h20v14H2zM5 11h3m3 0h8M5 15h8m3 0h3',
};

export default function Icon({ name, size = 18 }: { name: keyof typeof paths; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
      fill={name === 'play' || name === 'pause' ? 'currentColor' : 'none'}
      stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
      <path d={paths[name]} />
    </svg>
  );
}
