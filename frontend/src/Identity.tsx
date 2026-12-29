import { type ReactNode } from 'react';
import mark from './art/mark.svg';
import ribbon from './art/ribbon.webp';

export function Brand() {
  return <span className="brand"><img src={mark} width="34" height="34" alt=""/>EquityLab</span>;
}

export function Forward() {
  return <svg className="forward" width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"
    fill="none" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round">
    <path d="M2.75 12H21m-7-7 7 7-7 7"/>
  </svg>;
}

export function Entry({ welcome, children }: { welcome: boolean; children?: ReactNode }) {
  return <main className={'entry' + (welcome ? '' : ' signing-in')}>
    <div className="entry-frame">
      <div className="entry-brand"><Brand/></div>
      <div className="sculpture" aria-hidden="true">
        <img src={ribbon} width="1254" height="1254" alt=""/>
      </div>
      {welcome ? <div className="introduction" key="welcome">
        <h1>See beyond <br/><em>the numbers.</em></h1>
        <a href="#home" className="continue">Continue <Forward/></a>
      </div> : <div className="sign-in" key="login">{children}</div>}
    </div>
  </main>;
}
