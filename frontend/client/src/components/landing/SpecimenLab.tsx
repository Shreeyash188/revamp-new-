import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { ArrowDownRight, ArrowLeft, ArrowRight, ChevronsLeftRight, Github, ScanLine } from 'lucide-react';
import specimen from './specimen.png';
import './specimen.css';

interface LabProps {
  login: () => void;
  examples: { title: string; rule: string; before: string; after: string }[];
  active: number;
  select: (index: number) => void;
}

function Mechanism() {
  return <svg aria-hidden="true" viewBox="0 0 500 500" className="lab-wiring" fill="none" stroke="currentColor">
    <defs>
      <filter id="lab-edge" colorInterpolationFilters="sRGB">
        <feConvolveMatrix order="3" kernelMatrix="-1 -1 -1 -1 8 -1 -1 -1 -1" preserveAlpha="true"/>
        <feColorMatrix values="1.4 1.4 1.4 0 0 .55 .55 .55 0 0 .21 .21 .21 0 0 0 0 0 1 0"/>
      </filter>
    </defs>
    {[1,-1].map(sign => <g key={sign} transform={sign === 1 ? '' : 'translate(500 0) scale(-1 1)'}>
      {Array.from({length:9},(_,i) => <g key={i}>
        <path d={'M250 '+(238+i*15)+'l'+(33+i*3)+' 28v'+(153-i*18)+'l-13 13'}/>
        <circle cx={270+i*3} cy={432-i*3} r="2"/>
      </g>)}
      <path d="M250 111L300 152 323 198 297 228 250 245M250 162H289L311 193 294 212H250"/>
    </g>)}
    {[146,199,249,293,337,382].map(y => <g key={y}>
      <circle cx="250" cy={y} r="17" strokeDasharray="2 2" strokeWidth="4"/>
      <circle cx="250" cy={y} r="11"/><circle cx="250" cy={y} r="4"/>
    </g>)}
  </svg>;
}

export function SpecimenLab({ login, examples, active, select }: LabProps) {
  const [position, setPosition] = useState(55);
  const scope = useRef<HTMLDivElement>(null);
  const sweep = useRef<Animation | null>(null);

  // Animate only the decorative overlay. Input always interrupts the opening pass.
  useEffect(() => {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (reduced.matches || !scope.current) return;
    const animation = scope.current.animate(
      [{ '--cut': '100%' }, { '--cut': '55%' }],
      { duration: 1050, easing: 'cubic-bezier(.16,1,.3,1)' },
    );
    sweep.current = animation;
    return () => animation.cancel();
  }, []);

  const update = (value: number) => {
    sweep.current?.cancel();
    setPosition(value);
  };
  const patched = position < 50;
  const sample = examples[active];
  const move = (step: number) => select((active + step + examples.length) % examples.length);
  const firstLine = (patched ? sample.after : sample.before).split('\n')[0];

  return <>
    <section className="lab-hero rv-wrap">
      <div className="lab-copy">
        <h1>Catch bugs.<br/>Ship clean<span>.</span></h1>
        <p>Scan your GitHub repos for security flaws. Review AI-generated patches and check the results before you merge.</p>
        <div className="rv-actions">
          <button className="rv-btn primary" onClick={login}><Github size={19}/>Connect GitHub</button>
          <a className="rv-btn" href="#demo">Review patch <ArrowDownRight size={18}/></a>
        </div>
      </div>
      <div className="lab-view">
        <div className="lab-scope" ref={scope} style={{ '--cut': position + '%' } as CSSProperties}>
          <div className="lab-grid"/>
          <svg aria-hidden="true" className="lab-dial" viewBox="0 0 600 600">
            <circle cx="300" cy="300" r="266" fill="none" stroke="currentColor"/>
            <circle cx="300" cy="300" r="220" fill="none" strokeDasharray="3 7" stroke="currentColor"/>
            {Array.from({length:120},(_,i) => <path key={i} transform={'rotate(' + (i*3) + ' 300 300)'} d={i%5?'M300 34v5':'M300 34v13'} stroke="currentColor"/>)}
            <path fill="none" stroke="currentColor" d="M2 28V2H28M572 2H598V28M2 572V598H28M572 598H598V572"/>
          </svg>
          <div className="lab-photo"><img src={specimen} alt="Mechanical stag beetle with black chrome armor and orange trim"/></div>
          <div className="lab-xray"><img src={specimen} alt=""/><Mechanism/></div>
          <div className="lab-beam"><ChevronsLeftRight size={32}/></div>
          <input aria-label="Scan beetle to compare original code and patch" type="range" min="0" max="100" value={position}
            aria-valuetext={patched ? 'Proposed patch' : 'Original finding'} onChange={e=>update(e.currentTarget.valueAsNumber)}/>
        </div>
        <div className="lab-guide"><ScanLine size={15}/>{patched ? 'Drag right to see the original' : 'Drag left to reveal the patch'}</div>
      </div>
    </section>
    <section className="lab-console" aria-label="Sample security findings">
      <div className="rv-wrap lab-row">
        <div className="lab-selector">
          <button aria-label="Previous finding" onClick={()=>move(-1)}><ArrowLeft size={18}/></button>
          <span>0{active+1} / 0{examples.length}</span>
          <button aria-label="Next finding" onClick={()=>move(1)}><ArrowRight size={18}/></button>
        </div>
        <div className="lab-sample" aria-live="polite"><small>Sample · {sample.rule}</small><strong>{sample.title}</strong></div>
        <code aria-live="polite"><span>{patched ? '+' : '−'}</span>{firstLine}</code>
        <button className="lab-toggle" onClick={()=>update(patched?80:20)}>{patched ? 'Show original' : 'Show patch'}<ArrowRight size={16}/></button>
      </div>
    </section>
  </>;
}
