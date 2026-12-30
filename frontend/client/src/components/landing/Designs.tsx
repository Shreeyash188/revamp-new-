import { ArrowDownRight, Flower2, Gamepad2, Github, Play, Zap } from 'lucide-react';
import skate from './skate.png';
import pocket from './pocket.png';
import './designs.css';
import { VoyageHero, Sails } from './Voyage';
import { SkyHero, SkyMark } from './SkyHero';
import { ProfessionalHero, ProfessionalMark } from './Professional';

export const designs = [
  ['', 'Playful Mascot'],
  ['night', 'Midnight Arcade'],
  ['skate', 'Kickflip'],
  ['meadow', 'Open Air'],
  ['pocket', 'Pocket Mode'],
  ['review', 'Code Review'],
  ['studio', 'Structure'],
  ['lab', 'Specimen Lab'],
  ['sky', 'Skyline'],
  ['voyage', 'Voyage'],
] as const;

export type Theme = typeof designs[number][0];
type NewTheme = Exclude<Theme, '' | 'night'>;

export function DesignMark({ theme }: { theme: NewTheme }) {
  if (theme === 'voyage') return <Sails/>;
  if (theme === 'sky') return <SkyMark/>;
  if (theme === 'lab') return <svg viewBox='0 0 36 32' width='36' height='32' fill='currentColor' aria-hidden='true'><path d='M0 2h8l12 28h-8zm12 0h8l5 12-4 10zm16 0h8L25 30h-2l-2-5 4-10z'/></svg>;
  if (theme === 'review' || theme === 'studio') return <ProfessionalMark/>;
  if (theme === 'meadow') return <Flower2 size={32}/>;
  if (theme === 'pocket') return <Gamepad2 size={36}/>;
  return <Zap fill="currentColor" size={32}/>;
}

export function DesignHero({ theme, login }: { theme: Exclude<NewTheme, 'lab'>; login: () => void }) {
  if (theme === 'voyage') return <VoyageHero login={login}/>;
  if (theme === 'sky') return <SkyHero login={login}/>;
  if (theme === 'review' || theme === 'studio') return <ProfessionalHero theme={theme} login={login}/>;
  const actions = <div className="rv-actions">
    <button className="rv-btn primary" onClick={login}><Github size={20}/>Scan with GitHub</button>
    <a className="rv-btn" href="#demo">
      {theme === 'pocket' && <Play size={16} fill="currentColor"/>}
      Try the demo {theme !== 'pocket' && <ArrowDownRight size={19}/>}
    </a>
  </div>;

  if (theme === 'skate') return <section className="kick rv-wrap">
    <div>
      <h1>Ship code.<br/><em>Not bugs.</em></h1>
      <p>Catch security flaws in your GitHub repos and review AI-generated fixes before you merge.</p>
      {actions}
    </div>
    <img src={skate} alt="A cat kickflipping with a laptop under one arm"/>
  </section>;

  if (theme === 'meadow') return <section className="open-air">
    <h1>Ship with <em>peace of mind.</em></h1>
    <p>Find security issues in your GitHub repos and review AI-generated patches before you merge.</p>
    {actions}
  </section>;

  return <section className="handheld rv-wrap">
    <h1>Bug hunter</h1>
    <img src={pocket} alt="A translucent blue handheld console with a pixel bug on its screen"/>
    <div className="handheld-controls">
      <p>Scan GitHub repos for security flaws.<br/>Review AI fixes before you merge.</p>
      {actions}
    </div>
  </section>;
}
