import { useEffect, useRef, useState, type ReactNode } from 'react';

export type Design = 'four_lane' | 'spot_widening' | 'six_lane';
export type Period = 'AM' | 'PM';
export const DESIGN_LABEL: Record<Design, string> = {
  four_lane: 'Four lanes', spot_widening: 'Spot widening', six_lane: 'Six lanes',
};
export const PERIOD_LABEL: Record<Period, string> = { AM: 'Morning', PM: 'Afternoon' };

export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

export function Segmented<T extends string>({ label, value, options, onChange }: {
  label: string;
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map(([id, text]) => (
        <button key={id} type="button" aria-pressed={id === value} onClick={() => onChange(id)}>{text}</button>
      ))}
    </div>
  );
}

export function Key({ kind, children }: { kind: string; children: ReactNode }) {
  return <span className="key"><i className={`swatch ${kind}`} aria-hidden="true" />{children}</span>;
}

export const PERIODS = [['AM', 'Morning'], ['PM', 'Afternoon']] as const;
