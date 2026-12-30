import { Github, Play } from 'lucide-react';
import './night.css';

// Each row is a six-pixel bitmap. Leave two rows below the baseline for descenders.
const pixels: Record<string, number[]> = {
  S: [30,51,48,30,3,51,30],
  h: [48,48,62,51,51,51,51],
  i: [12,0,28,12,12,12,30],
  p: [0,0,62,51,51,51,62,48,48],
  c: [0,0,30,51,48,51,30],
  o: [0,0,30,51,51,51,30],
  d: [3,3,31,51,51,51,31],
  e: [0,0,30,51,63,48,31],
  '.': [0,0,0,0,0,48,48],
  N: [51,59,59,63,55,55,51],
  t: [12,12,63,12,12,12,7],
  b: [48,48,62,51,51,51,62],
  u: [0,0,51,51,51,51,31],
  g: [0,0,31,51,51,51,31,3,30],
  s: [0,0,31,48,30,3,62],
  ' ': [],
};

function PixelText({ text }: { text: string }) {
  let x = 0;
  let path = '';
  for (const letter of text) {
    pixels[letter].forEach((row, y) => {
      for (let col = 0; col < 6; col++) {
        if (row & (32 >> col)) path += 'M' + (x + col) + ' ' + y + 'h1v1h-1z';
      }
    });
    x += letter === '.' ? 3 : letter === ' ' ? 4 : 7;
  }
  return <svg aria-hidden="true" viewBox={'0 0 ' + (x - 1) + ' 9'} fill="currentColor">
    <path d={path}/>
  </svg>;
}

export function NightHero({ login }: { login: () => void }) {
  return <section className="night-hero">
    <div className="night-stars" aria-hidden="true">
      {Array.from({ length: 32 }, (_, i) => <i key={i} style={{
        left: (i * 37 % 98) + '%', top: (i * i * 17 % 97) + '%',
        animationDelay: -i * 0.43 + 's',
      }}/>)}
    </div>
    <h1 aria-label="Ship code. Not bugs."><PixelText text="Ship code."/><PixelText text="Not bugs."/></h1>
    <p>Catch security flaws in your GitHub repos and review AI-generated fixes before you merge.</p>
    <div className="rv-actions">
      <button className="rv-btn primary" onClick={login}><Github size={19}/>Scan with GitHub</button>
      <a className="rv-btn" href="#demo"><Play size={16} fill="currentColor"/>Try the demo</a>
    </div>
  </section>;
}
