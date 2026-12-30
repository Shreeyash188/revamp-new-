import { useState } from 'react';
import { Github, MoonStar, Play, Sun, Sunset } from 'lucide-react';
import day from './day.webp';
import sunset from './sunset.webp';
import night from './aurora.webp';
import './sky.css';

const skies = [
  { name: 'Day', icon: Sun, src: day },
  { name: 'Sunset', icon: Sunset, src: sunset },
  { name: 'Night', icon: MoonStar, src: night },
];

export function SkyMark() {
  return <svg width="39" height="32" viewBox="0 0 39 32" fill="currentColor" aria-hidden="true">
    <path d="M0 4h10l9 23H9zM13 4h9l3 8-5 12zM27 4h11L27 27h-6l7-16z"/>
  </svg>;
}

export function SkyHero({ login }: { login: () => void }) {
  const [sky, setSky] = useState('Sunset');
  return <section className="horizon" data-sky={sky}>
    <div className="sky-images" aria-hidden="true">
      {skies.map(({ name, src }) =>
        <img key={name} src={src} alt="" width="1672" height="941"
          className={sky === name ? 'current' : ''} fetchPriority={name === 'Sunset' ? 'high' : 'low'}/>
      )}
    </div>
    <div className="rv-wrap sky-body">
      <h1>Ship with<br/><em>confidence.</em></h1>
      <p>Find security flaws in your GitHub repos and review AI-generated fixes backed by automated checks.</p>
      <div className="rv-actions">
        <button className="rv-btn primary" onClick={login}><Github size={19}/>Connect GitHub</button>
        <a className="rv-btn" href="#demo"><Play size={14} fill="currentColor"/>Try the demo</a>
      </div>
    </div>
    <div className="sky-switch" role="group" aria-label="Choose the sky">
      {skies.map(({ name, icon: Icon }) =>
        <button key={name} aria-pressed={sky === name} onClick={() => setSky(name)}>
          <Icon size={17}/>{name}
        </button>
      )}
    </div>
  </section>;
}
