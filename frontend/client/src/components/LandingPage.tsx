import { useState } from 'react';
import { ArrowRight, Check, ChevronDown, Copy, Github, Menu, ArrowDownRight, RotateCw, X } from 'lucide-react';
import { AuthService } from '../lib/auth';
import bug from './landing/bug.png';
import './landing/home.css';
import { NightHero } from './landing/NightHero';

import { DesignHero, DesignMark, type Theme } from './landing/Designs';

import { SpecimenLab } from './landing/SpecimenLab';

const examples = [
  {
    title: 'SQL injection', severity: 'Critical', file: 'services/identity/users.py', rule: 'CWE-89',
    detail: 'The query treats user input as SQL. Bind the organization ID as a parameter to keep it separate from the query.',
    before: 'query = f"SELECT id FROM users WHERE org_id = {org_id}"\nrecords = session.execute(query)',
    after: 'query = text("SELECT id FROM users WHERE org_id = :id")\nrecords = session.execute(query, {"id": org_id})',
    trace: ['Request parameter', 'Formatted SQL string', 'session.execute(query)'],
  },
  {
    title: 'Hardcoded secret', severity: 'High', file: 'scripts/deploy/worker.ts', rule: 'CWE-798',
    detail: 'Anyone with access to this file can read the token. Load it from the environment and rotate the exposed credential separately.',
    before: 'const token = "example-token";',
    after: 'const token = process.env.DEPLOY_TOKEN;\nif (!token) throw new Error("Missing deploy token");',
    trace: ['Repository source', 'Token literal', 'Deployment client'],
  },
  {
    title: 'Unsafe deserialization', severity: 'High', file: 'services/cache/worker.py', rule: 'CWE-502',
    detail: 'Pickle can execute code when reading a job. For JSON jobs, use a JSON parser and validate the payload against the job schema.',
    before: 'job = pickle.loads(raw_bytes)',
    after: 'job = Job.model_validate_json(raw_bytes)',
    trace: ['Queue message', 'Raw job bytes', 'pickle.loads(raw_bytes)'],
  },
  {
    title: 'Missing CSRF check', severity: 'Medium', file: 'routes/members.ts', rule: 'CWE-352',
    detail: 'A forged request could change a member’s role. Run the application’s CSRF middleware before the role update.',
    before: 'router.post("/role", authenticate, updateRole);',
    after: 'router.post("/role", authenticate, verifyCsrf, updateRole);',
    trace: ['Cross-site form', 'Authenticated POST', 'Role change handler'],
  },
];

function ExampleReview({ item }: { item: typeof examples[number] }) {
  const [trace, setTrace] = useState(false);
  const [checked, setChecked] = useState(false);
  const [copy, setCopy] = useState('Copy patch');
  async function copyPatch() {
    try {
      await navigator.clipboard.writeText(item.after);
      setCopy('Copied');
    } catch { setCopy('Select code to copy'); }
    window.setTimeout(() => setCopy('Copy patch'), 2200);
  }
  return <article>
    <div className="rv-file"><span>{item.file}</span><span>{item.rule}</span></div>
    <p>{item.detail}</p>
    <div className="rv-tools">
      <button aria-pressed={!trace} onClick={() => setTrace(false)}>Patch</button>
      <button aria-pressed={trace} onClick={() => setTrace(true)}>Data flow</button>
      {!trace && <button onClick={copyPatch} aria-live="polite"><Copy size={14}/>{copy}</button>}
    </div>
    {trace ? <ol>{item.trace.map(step => <li key={step}>{step}</li>)}</ol> :
      <pre><code>{[item.before, item.after].map((block, i) =>
        <span key={block}>{block.split('\n').map(line => (i ? '+ ' : '- ') + line).join('\n')}</span>)}</code></pre>}
    <div className="rv-result" aria-live="polite">
      {checked ? <><Check size={18}/>Sample checks passed. Ready for review.</> :
        <button onClick={() => setChecked(true)}><RotateCw size={15}/>Simulate verification</button>}
    </div>
  </article>;
}

const links = [['demo','Playground'], ['workflow','How it works'], ['faq','FAQ']];
const steps = [
  ['Connect GitHub', 'Choose a repository and branch you have permission to scan.'],
  ['Review findings', 'ReVAMP detects languages, runs configured scanners and groups duplicate findings by severity.'],
  ['Check the patch', 'Inspect the AI-generated diff and verification results before deciding what to merge.'],
];
const questions = [
  ['What does verification check?', 'ReVAMP checks syntax, patch constraints and custom rules. A Semgrep rescan can also run when configured. Review and test each change in your project.'],
  ['Does ReVAMP merge changes for me?', 'No. You review the proposed patch and decide whether to apply it.'],
  ['Which scanners will run?', 'ReVAMP supports Semgrep, Bandit, ESLint Security and optional CodeQL. The repository languages and your deployment settings determine which engines run.'],
  ['Can I revisit a scan?', 'Yes. Open Scan History after signing in to review previous results.'],
];

function PixelBug() {
  return <svg width="36" height="32" viewBox="0 0 13 11" fill="currentColor" aria-hidden="true">
    <path fillRule="evenodd" d="M2 0h2v2H2zm7 0h2v2H9zM4 2h5v1h2v2h2v3h-2V6h-1v3H3V6H2v2H0V5h2V3h2zm0 2v2h1V4zm4 0v2h1V4zM1 9h2v2H1zm9 0h2v2h-2z"/>
  </svg>;
}

function Brand({ theme }: { theme: Theme }) {
  return <a href="#top" className="rv-brand">{theme === "night" ? <svg viewBox="0 0 16 14" fill="currentColor" aria-hidden="true"><path fillRule="evenodd" d="M1 1h2v1h2v2h6V2h2V1h2v11h-2v1H3v-1H1ZM4 7v3h2V7zm6 0v3h2V7z"/></svg> : theme ? <DesignMark theme={theme}/> : <PixelBug/>}ReVAMP</a>;
}
export function LandingPage({ theme = '' }: { theme?: Theme }) {
  const voyage = theme === 'voyage';
  const professional = voyage || theme === 'sky' || theme === 'lab' || theme === 'review' || theme === 'studio';
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const login = () => AuthService.startGitHubAuth();
  const menuButton = <button className="rv-menu" aria-label="Toggle navigation" aria-controls="rv-nav" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? <X/> : <Menu/>}{voyage && (open ? "Close" : "Menu")}</button>;
  return <div className={"rv " + theme} id="top" onKeyDown={e => { if (e.key === 'Escape') setOpen(false); }}>
    {(voyage || theme === "sky" || theme === "lab") && <a className="lab-skip" href="#demo">Skip to patch review</a>}<header><div className="rv-wrap rv-bar">
      {voyage && menuButton}
      <Brand theme={theme}/>
      <nav aria-label="Main" id="rv-nav" className={open ? 'expanded' : ''}>
        {links.map(([id,label]) => <a key={id} href={'#'+id} onClick={() => setOpen(false)}>{professional && id === 'demo' ? 'Interactive demo' : label}</a>)}
      </nav>
      <button className="rv-btn" onClick={login}>Sign in <ArrowRight size={18}/></button>
      {!voyage && menuButton}
    </div></header>
    <main>
      {theme === "lab" ? <SpecimenLab login={login} examples={examples} active={active} select={setActive}/> : theme === "night" ? <NightHero login={login}/> : theme ? <DesignHero theme={theme} login={login}/> : <section className="rv-wrap rv-hero">
        <div className="rv-intro">
          <h1>Ship code.<br/>Not <span>bugs.<svg viewBox="0 0 300 35" aria-hidden="true">
            <path d="M4 25Q100 -4 289 5L295 11Q157 8 13 34ZM60 32Q150 14 265 17L252 23Q165 21 60 35Z"/>
          </svg></span></h1>
          <p>Catch security flaws in your GitHub repos and review AI-generated fixes before you merge.</p>
          <div className="rv-actions">
            <button className="rv-btn primary" onClick={login}><Github size={20}/>Scan with GitHub</button>
            <a className="rv-btn" href="#demo">Try the demo <ArrowDownRight size={20}/></a>
          </div>
        </div>
        <div className="rv-art" aria-hidden="true">
          <svg className="rv-doodles" viewBox="0 0 600 600">
            <path d="M86 146Q91 199 130 203Q91 206 86 260Q81 207 43 203Q81 199 86 146ZM36 125Q39 152 59 154Q39 157 36 184Q33 157 13 154Q33 152 36 125ZM564 406Q568 447 600 450Q568 455 564 494Q560 455 528 450Q560 447 564 406Z"/>
            <path d="M502 113l26-44M521 132l50-28M535 152l38-3" stroke="currentColor" strokeWidth="8" strokeLinecap="round"/>
          </svg>
          <img src={bug} width="1254" height="1254" alt=""/>
        </div>
      </section>}
      {!professional && <nav className="rv-strip" aria-label="Explore sample vulnerabilities">
        {examples.map((item,i) => <a key={item.rule} href="#demo" onClick={() => setActive(i)}><PixelBug/>{item.title}</a>)}
      </nav>}
      <section id="demo" className="rv-wrap rv-block">
        <h2>{voyage ? "Inside a patch" : theme === "sky" ? "See the patch." : professional ? "Explore a security finding" : theme === "meadow" ? "Explore a fix" : theme === "pocket" ? "Select a bug" : "Pick a bug."}</h2>
        <p>Choose a sample finding to inspect the code and try verification.</p>
        <div className="rv-demo">
          <div className="rv-list">{examples.map((item,i) =>
            <button key={item.rule} aria-pressed={active===i} onClick={() => setActive(i)}>
              <small>{item.severity}</small>{item.title}
            </button>)}</div>
          <ExampleReview key={active} item={examples[active]}/>
        </div>
      </section>
      <section id="workflow" className="rv-wrap rv-block">
        <h2>How it works</h2>
        <div className="rv-steps">{steps.map(([title,body],i) => <div key={title}><span>0{i+1}</span><h3>{title}</h3><p>{body}</p></div>)}</div>
      </section>
      <section id="faq" className="rv-wrap rv-block">
        <h2>{voyage || theme === 'sky' ? 'Common questions' : 'FAQ'}</h2>
        {questions.map(([title,body]) => <details key={title}><summary>{title}<ChevronDown size={19}/></summary><p>{body}</p></details>)}
      </section>
    </main>
    <footer className="rv-wrap rv-bar"><Brand theme={theme}/><button onClick={login}>Connect GitHub <ArrowRight size={16}/></button></footer>
  </div>;
}
