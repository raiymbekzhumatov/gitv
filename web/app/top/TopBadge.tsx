import { useState } from "react";
import { badgeUrl } from "./api";

// A place's badge, or its number when the year has no badges
// eager: load at once, for a badge always in the first screen (the player page's header)
export function TopBadge({ year, place, className, label, eager = false }: { year: number; place: number; className: string; label: string; eager?: boolean }) {
  const [missing, setMissing] = useState(false);
  if (missing) return <div className={`${className} is-number`} aria-label={label}>{place}</div>;
  return <img className={className} src={badgeUrl(year, place)} alt={label} width={320} height={416} loading={eager ? "eager" : "lazy"} decoding="async" onError={() => setMissing(true)} />;
}
