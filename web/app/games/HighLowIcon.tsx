// High Low's mark: an arrow up and an arrow down, set apart diagonally in a rounded tile.
export function HighLowIcon({ size = 28 }: { size?: number }) {
  return (
    <svg className="hl-icon" width={size} height={size} viewBox="0 0 28 28" aria-hidden="true" focusable="false">
      <rect x="0.5" y="0.5" width="27" height="27" rx="6" fill="var(--gitv-surface-hover)" stroke="var(--gitv-border-muted)" />
      <path d="M9.5 6 L14.5 12 H11.5 V18 H7.5 V12 H4.5 Z" fill="var(--gitv-win)" />
      <path d="M18.5 22 L13.5 16 H16.5 V10 H20.5 V16 H23.5 Z" fill="var(--gitv-loss)" />
    </svg>
  );
}
