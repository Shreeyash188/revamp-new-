import { useState } from 'react';
import { ArrowDownRight, CheckCircle2, FileCode2, GitPullRequest, Github, TriangleAlert } from 'lucide-react';
import structure from './structure.png';
import './professional.css';

export function ProfessionalMark() {
  return <svg aria-hidden="true" width="32" height="32" viewBox="0 0 32 32" fill="currentColor">
    <path d="M0 3h10l8 17-5 10zm14 0h18L21 25l-5-10 3-5h-2z"/>
  </svg>;
}

function PatchPreview() {
  const [patch, setPatch] = useState(true);
  return <div className="patch-preview">
    <div className="patch-bar"><GitPullRequest size={17}/>Sample review <span>auth/session.ts</span></div>
    <div className="patch-info">
      <div><TriangleAlert size={18}/>Hardcoded secret</div>
      <div className="patch-switch">
        <button aria-pressed={!patch} onClick={() => setPatch(false)}>Finding</button>
        <button aria-pressed={patch} onClick={() => setPatch(true)}>Patch</button>
      </div>
    </div>
    <pre aria-live="polite"><code>
      <span><i>12</i><b>export function</b> createSession() {'{'}</span>
      <span className="minus"><i>13</i>{patch ? '-' : ' '} const key = "sample-key"</span>
      {patch && <><span className="plus"><i>13</i>+ const key = process.env.SESSION_KEY</span>
      <span className="plus"><i>14</i>+ if (!key) throw Error("Missing key")</span></>}
      <span><i>{patch ? 15 : 14}</i>  <b>return</b> signSession(key)</span>
      <span><i>{patch ? 16 : 15}</i>{'}'}</span>
    </code></pre>
    <div className="patch-status">{patch ? <><CheckCircle2 size={16}/>Syntax passed <CheckCircle2 size={16}/>Guardrails passed</> : <><FileCode2 size={16}/>Move the key out of source control and rotate it.</>}</div>
  </div>;
}

export function ProfessionalHero({ theme, login }: { theme: 'review' | 'studio'; login: () => void }) {
  const review = theme === 'review';
  return <>
    <section className="pro-hero rv-wrap">
      <div className="pro-copy">
        {review ? <h1>From security<br/>finding to <em>fix.</em></h1> :
          <h1>Secure code,<br/><em>by design.</em></h1>}
        <p>{review ? 'Scan your GitHub repositories, prioritize vulnerabilities, and review AI-generated patches with automated checks.' :
          'Bring security into code review. Find vulnerabilities in GitHub repositories and inspect suggested fixes before you merge.'}</p>
        <div className="rv-actions">
          <button className="rv-btn primary" onClick={login}><Github size={19}/>Connect GitHub</button>
          <a href="#demo" className="rv-btn">Explore demo <ArrowDownRight size={18}/></a>
        </div>
      </div>
      {review ? <div className="pro-stage">
        <svg aria-hidden="true" viewBox="0 0 900 620" preserveAspectRatio="none">
          {Array.from({length:52},(_,i)=><path key={i} d={'M0 '+(510-i*5)+' C300 '+(810-i*13)+' 530 '+(-260+i*10)+' 900 '+(85+i*8)}/>)}
        </svg>
        <PatchPreview/>
      </div> : <img src={structure} width="1254" height="1254" alt=""/>}
    </section>
    {review ? <div className="pro-engines rv-wrap"><span>Supported scanners</span>
      {['Semgrep','Bandit','ESLint Security','CodeQL'].map(name => <strong key={name}>{name}</strong>)}
    </div> : <nav className="pro-index rv-wrap" aria-label="On this page">
      <a href="#demo"><span>01</span>Review a patch <ArrowDownRight/></a>
      <a href="#workflow"><span>02</span>How it works <ArrowDownRight/></a>
      <a href="#faq"><span>03</span>Questions <ArrowDownRight/></a>
    </nav>}
  </>;
}
