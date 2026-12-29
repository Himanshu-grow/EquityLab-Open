import { useEffect, useRef, type ReactNode } from 'react';

// Native modality keeps keyboard focus inside the form and returns it to the opener.
export function ModalFrame({ labelledBy, close, busy, children, className = '' }: {
  labelledBy: string; close: () => void; busy: boolean; children: ReactNode; className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} className={'dialog ' + className} aria-labelledby={labelledBy}
    onCancel={e => { e.preventDefault(); if (!busy) close(); }}
    onClick={e => {
      if (busy || e.target !== e.currentTarget) return;
      const r = e.currentTarget.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close();
    }}>
    {children}
  </dialog>;
}
