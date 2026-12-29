import { useEffect, useRef, useState } from 'react';
import { ArrowDownToLine, ChartNoAxesCombined, ChevronDown, Columns2, FileCode2,
  FileSpreadsheet, FolderOpen, House, LogOut, Upload } from 'lucide-react';
import { Brand } from './Identity';

const views = [
  { id: 'home', label: 'Home', icon: House },
  { id: 'overview', label: 'Research', icon: ChartNoAxesCombined },
  { id: 'compare', label: 'Compare', icon: Columns2 },
  { id: 'library', label: 'Library', icon: FolderOpen }
] as const;
export type View = typeof views[number]['id'];
export type ImportKind = 'import' | 'filing' | 'sec';
export function currentView() {
  return views.find(n => n.id === window.location.hash.slice(1))?.id ?? 'home';
}

export function WorkspaceBar({ view, go, onLogout, onImport }: {
  view: View; go: (next: View) => void; onLogout: () => void; onImport: (kind: ImportKind) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const menu = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!expanded) return;
    const dismiss = (event: Event) => {
      if (!menu.current?.contains(event.target as Node)) setExpanded(false);
    };
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('focusin', dismiss);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      document.removeEventListener('focusin', dismiss);
    };
  }, [expanded]);

  function importData(kind: ImportKind) {
    setExpanded(false);
    trigger.current?.focus();
    onImport(kind);
  }

  return <header className="workspace-bar">
    <div className="bar-inner">
      <a className="home-link" href="#home" aria-label="EquityLab home"><Brand/></a>
      <nav aria-label="Workspace">
        {views.map(({ id, label, icon: Icon }) =>
          <button key={id} aria-current={view === id ? 'page' : undefined}
            onClick={() => go(id)}><Icon size={18}/>{label}</button>)}
      </nav>
      <div className="bar-actions">
        <div className="import-menu" ref={menu} onKeyDown={e => {
          if (e.key === 'Escape' && expanded) { setExpanded(false); trigger.current?.focus(); }
        }}>
          <button ref={trigger} className="import-trigger" aria-expanded={expanded}
            onClick={() => setExpanded(v => !v)}><Upload size={15}/>Import<ChevronDown size={13}/></button>
          {expanded && <div className="import-options">
            <button onClick={() => importData('import')}><FileSpreadsheet/>Excel or CSV</button>
            <button onClick={() => importData('sec')}><FolderOpen/>SEC filings</button>
            <button onClick={() => importData('filing')}><FileCode2/>Import XBRL</button>
            <a href="/api/template" onClick={() => setExpanded(false)}><ArrowDownToLine/>CSV template</a>
          </div>}
        </div>
        <button className="icon-button" aria-label="Sign out" title="Sign out" onClick={onLogout}><LogOut size={17}/></button>
      </div>
    </div>
  </header>;
}
