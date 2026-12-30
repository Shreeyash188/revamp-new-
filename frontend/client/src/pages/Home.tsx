import { useState } from 'react';
import { ArrowUpRight, ChevronLeft, ChevronRight } from 'lucide-react';
import { LandingPage } from '../components/LandingPage';
import { designs } from '../components/landing/Designs';

function Compare() {
  const [index, setIndex] = useState(designs.length - 1);
  const [theme, title] = designs[index];
  const url = theme ? '/?theme=' + theme : '/';
  const move = (delta: number) => setIndex(i => (i + delta + designs.length) % designs.length);
  return <main className="rv-compare">
    <nav aria-label="Landing page previews">
      <button aria-label="Previous design" onClick={() => move(-1)}><ChevronLeft/></button>
      <select aria-label="Choose design" value={index} onChange={e => setIndex(Number(e.target.value))}>
        {designs.map(([id, name], i) => <option value={i} key={id}>V{i+1} — {name}</option>)}
      </select>
      <button aria-label="Next design" onClick={() => move(1)}><ChevronRight/></button>
      <a href={url} target="_blank" rel="noreferrer" aria-label="Open full page"><ArrowUpRight/></a>
    </nav>
    <iframe title={title} src={url} key={theme}/>
  </main>;
}

export default function Home() {
  const choice = new URLSearchParams(window.location.search).get('theme');
  if (choice === 'compare') return <Compare/>;
  const theme = designs.find(([id]) => id === choice)?.[0] ?? '';
  return <LandingPage theme={theme}/>;
}
