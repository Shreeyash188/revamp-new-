import { useRef, useState } from 'react';
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUpRight } from 'lucide-react';
import sailing from './voyage0.webp';
import canvas from './voyage1.webp';
import arrival from './voyage2.webp';
import './voyage.css';

const chapters = [
  {
    name: 'Scan', image: sailing, title: 'Security in', emphasis: 'clear view.',
    body: 'Scan your GitHub repositories with ReVAMP and see which vulnerabilities need your attention first.',
  },
  {
    name: 'Review', image: canvas, title: 'Every change,', emphasis: 'in context.',
    body: 'Trace a finding back to its source and compare the original code with a proposed AI-generated patch.',
  },
  {
    name: 'Verify', image: arrival, title: 'Confidence', emphasis: 'before merge.',
    body: 'Inspect syntax and rule checks for each proposed fix. Your team decides which changes to apply.',
  },
];

export function Sails() {
  return <svg viewBox="0 0 40 32" width="38" height="31" fill="currentColor" aria-hidden="true">
    <path d="M2 4h12l-3 2 9 20L29 6l-4-2h12l-4 3-12 24h-3L6 7z"/>
    <path d="M20 1l5 12-5 9-5-9z" fill="none" stroke="currentColor"/>
  </svg>;
}

export function VoyageHero({ login }: { login: () => void }) {
  const [index, setIndex] = useState(0);
  const start = useRef<number | null>(null);
  const current = chapters[index];
  const move = (step: number) => setIndex(i => (i + step + chapters.length) % chapters.length);

  return <section className="voyage-hero" aria-label="Repository security" aria-roledescription="carousel"
    onTouchStart={event => { start.current = event.touches[0].clientX; }}
    onTouchEnd={event => {
      if (start.current === null) return;
      const distance = start.current - event.changedTouches[0].clientX;
      if (Math.abs(distance) > 65) move(Math.sign(distance));
      start.current = null;
    }}>
    <div className="voyage-frames" aria-hidden="true">
      {chapters.map(({ image, name }, i) => <img key={name} src={image} alt="" width="1672" height="941"
        fetchPriority={i === 0 ? 'high' : 'low'} className={index === i ? 'is-selected' : ''}/>)}
    </div>
    <div className="rv-wrap voyage-copy">
      <div aria-live="polite" aria-atomic="true">
        <div key={index} className="voyage-chapter">
          <h1>{current.title}<br/><em>{current.emphasis}</em></h1>
          <p>{current.body}</p>
        </div>
      </div>
      <div className="rv-actions">
        <button className="rv-btn primary" onClick={login}>Connect GitHub <ArrowUpRight size={18}/></button>
        <a href="#demo">Explore the demo</a>
      </div>
    </div>
    <div className="rv-wrap voyage-controls">
      <a href="#demo" aria-label="Scroll to demo"><ArrowDown size={17}/><span>Discover ReVAMP</span></a>
      <div className="voyage-index" aria-label="Security workflow">
        {chapters.map(({ name }, i) => <button key={name} aria-pressed={i === index} onClick={() => setIndex(i)}>
          <span>0{i+1}</span>{name}
        </button>)}
      </div>
      <div className="voyage-arrows">
        <button aria-label="Previous chapter" onClick={() => move(-1)}><ArrowLeft size={19}/></button>
        <button aria-label="Next chapter" onClick={() => move(1)}><ArrowRight size={19}/></button>
      </div>
    </div>
  </section>;
}
