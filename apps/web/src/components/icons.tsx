import type { ReactNode, SVGProps } from 'react';

/**
 * Hand-drawn inline icon set (24×24, 1.7 stroke). No icon package, no network.
 */
export type IconName =
  | 'overview'
  | 'documents'
  | 'advisor'
  | 'scenario'
  | 'privacy'
  | 'benchmark'
  | 'audit'
  | 'logout'
  | 'lock'
  | 'shield'
  | 'shieldAlert'
  | 'upload'
  | 'check'
  | 'checkCircle'
  | 'x'
  | 'alert'
  | 'info'
  | 'refresh'
  | 'search'
  | 'chevronRight'
  | 'chevronDown'
  | 'chevronLeft'
  | 'arrowRight'
  | 'arrowUpRight'
  | 'arrowDownRight'
  | 'play'
  | 'sparkles'
  | 'cloud'
  | 'local'
  | 'clock'
  | 'link'
  | 'eye'
  | 'eyeOff'
  | 'plus'
  | 'edit'
  | 'trash'
  | 'wallet'
  | 'bank'
  | 'trendUp'
  | 'trendDown'
  | 'coins'
  | 'receipt'
  | 'file'
  | 'key'
  | 'layers'
  | 'activity'
  | 'wifiOff'
  | 'copy'
  | 'flag'
  | 'vault';

const PATHS: Record<IconName, ReactNode> = {
  overview: (
    <>
      <rect x="3" y="3" width="7.5" height="7.5" rx="1.8" />
      <rect x="13.5" y="3" width="7.5" height="7.5" rx="1.8" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="1.8" />
      <rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.8" />
    </>
  ),
  documents: (
    <>
      <path d="M14 2.5H6.5A2 2 0 0 0 4.5 4.5v15a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V8z" />
      <path d="M14 2.5V8h5.5" />
      <path d="M8.5 12.5h7M8.5 16h7M8.5 9h3" />
    </>
  ),
  advisor: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m15.5 8.5-2.1 4.9-4.9 2.1 2.1-4.9z" />
    </>
  ),
  scenario: (
    <>
      <path d="M4 7h10M18 7h2M4 17h2M10 17h10" />
      <circle cx="16" cy="7" r="2" />
      <circle cx="8" cy="17" r="2" />
      <path d="M4 12h16" opacity="0.35" />
    </>
  ),
  privacy: (
    <>
      <path d="M12 2.8 4.5 5.8v5.7c0 4.4 3 7.6 7.5 9.7 4.5-2.1 7.5-5.3 7.5-9.7V5.8z" />
      <path d="m8.8 11.8 2.2 2.2 4.2-4.4" />
    </>
  ),
  benchmark: (
    <>
      <path d="M4 20V4M4 20h16" />
      <rect x="7.5" y="12" width="3" height="5" rx="0.8" />
      <rect x="12.5" y="8" width="3" height="9" rx="0.8" />
      <rect x="17.5" y="5" width="3" height="12" rx="0.8" />
    </>
  ),
  audit: (
    <>
      <path d="M9 6.5h11M9 12h11M9 17.5h11" />
      <circle cx="4.5" cy="6.5" r="1.4" />
      <circle cx="4.5" cy="12" r="1.4" />
      <circle cx="4.5" cy="17.5" r="1.4" />
    </>
  ),
  logout: (
    <>
      <path d="M9.5 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h3.5" />
      <path d="M15 8.5 18.5 12 15 15.5M18.5 12H9.5" />
    </>
  ),
  lock: (
    <>
      <rect x="4.5" y="10.5" width="15" height="10" rx="2.2" />
      <path d="M8 10.5V7.8a4 4 0 0 1 8 0v2.7" />
      <circle cx="12" cy="15.5" r="1.3" />
    </>
  ),
  shield: (
    <>
      <path d="M12 2.8 4.5 5.8v5.7c0 4.4 3 7.6 7.5 9.7 4.5-2.1 7.5-5.3 7.5-9.7V5.8z" />
    </>
  ),
  shieldAlert: (
    <>
      <path d="M12 2.8 4.5 5.8v5.7c0 4.4 3 7.6 7.5 9.7 4.5-2.1 7.5-5.3 7.5-9.7V5.8z" />
      <path d="M12 8v4.5M12 15.8v.2" />
    </>
  ),
  upload: (
    <>
      <path d="M12 16V4.5M7.5 8.5 12 4l4.5 4.5" />
      <path d="M4.5 15.5v2.7a1.8 1.8 0 0 0 1.8 1.8h11.4a1.8 1.8 0 0 0 1.8-1.8v-2.7" />
    </>
  ),
  check: <path d="m4.5 12.5 5 5 10-11" />,
  checkCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12.3 2.7 2.7 5.3-5.7" />
    </>
  ),
  x: <path d="M5.5 5.5 18.5 18.5M18.5 5.5 5.5 18.5" />,
  alert: (
    <>
      <path d="M12 3.5 2.8 19.5h18.4z" />
      <path d="M12 9.5v4.5M12 16.8v.2" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5.5M12 7.8v.2" />
    </>
  ),
  refresh: (
    <>
      <path d="M20 11.5A8 8 0 0 0 5.6 6.6L4 8.2" />
      <path d="M4 4v4.2h4.2" />
      <path d="M4 12.5a8 8 0 0 0 14.4 4.9L20 15.8" />
      <path d="M20 20v-4.2h-4.2" />
    </>
  ),
  search: (
    <>
      <circle cx="10.8" cy="10.8" r="6.8" />
      <path d="m16 16 4.5 4.5" />
    </>
  ),
  chevronRight: <path d="m9 5.5 6.5 6.5L9 18.5" />,
  chevronDown: <path d="m5.5 9 6.5 6.5L18.5 9" />,
  chevronLeft: <path d="M15 5.5 8.5 12 15 18.5" />,
  arrowRight: <path d="M4.5 12h15M13.5 6l6 6-6 6" />,
  arrowUpRight: <path d="M7 17 17 7M8 7h9v9" />,
  arrowDownRight: <path d="M7 7l10 10M17 8v9H8" />,
  play: <path d="M7.5 4.8v14.4L19 12z" />,
  sparkles: (
    <>
      <path d="m11 3.5 1.8 4.7L17.5 10l-4.7 1.8L11 16.5l-1.8-4.7L4.5 10l4.7-1.8z" />
      <path d="m18.5 14 .9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z" />
    </>
  ),
  cloud: (
    <path d="M7 18.5a4.2 4.2 0 0 1-.7-8.3 5.6 5.6 0 0 1 10.8-1.4A4 4 0 0 1 17.5 18.5z" />
  ),
  local: (
    <>
      <rect x="5" y="5" width="14" height="14" rx="2.5" />
      <rect x="9" y="9" width="6" height="6" rx="1" />
      <path d="M9 2.5v2.5M15 2.5v2.5M9 19v2.5M15 19v2.5M2.5 9H5M2.5 15H5M19 9h2.5M19 15h2.5" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5.2l3.3 2" />
    </>
  ),
  link: (
    <>
      <path d="M10 13.5a4 4 0 0 0 5.7.1l3-3a4 4 0 0 0-5.7-5.7L11.5 6.4" />
      <path d="M14 10.5a4 4 0 0 0-5.7-.1l-3 3a4 4 0 0 0 5.7 5.7l1.5-1.5" />
    </>
  ),
  eye: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  eyeOff: (
    <>
      <path d="M3 3l18 18" />
      <path d="M10.6 6c.5-.1.9-.2 1.4-.2 6 0 9.5 6.2 9.5 6.2a16 16 0 0 1-2.7 3.4M6.4 7.8A16 16 0 0 0 2.5 12S6 18.5 12 18.5c1.3 0 2.5-.3 3.6-.8" />
      <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  edit: (
    <>
      <path d="M4 20h4l10.5-10.5a2.1 2.1 0 0 0 0-3L17 5a2.1 2.1 0 0 0-3 0L3.5 15.5V20z" />
      <path d="m13 6 5 5" />
    </>
  ),
  trash: (
    <>
      <path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l.8 12a2 2 0 0 0 2 1.8h5.4a2 2 0 0 0 2-1.8L17.5 7" />
      <path d="M10 11v5.5M14 11v5.5" />
    </>
  ),
  wallet: (
    <>
      <path d="M3.5 7.5A2.5 2.5 0 0 1 6 5h12a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H6a2.5 2.5 0 0 1-2.5-2.5z" />
      <path d="M3.5 9h14a2 2 0 0 1 2 2v3.5h-4.2a1.8 1.8 0 0 1 0-3.6h4.2" />
    </>
  ),
  bank: (
    <>
      <path d="M3 9.5 12 4l9 5.5M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18" />
    </>
  ),
  trendUp: (
    <>
      <path d="m3.5 17 5.5-5.5 3.5 3.5 7-7.5" />
      <path d="M14.5 7.5H20V13" />
    </>
  ),
  trendDown: (
    <>
      <path d="m3.5 7 5.5 5.5L12.5 9l7 7.5" />
      <path d="M14.5 16.5H20V11" />
    </>
  ),
  coins: (
    <>
      <circle cx="9" cy="9" r="5.5" />
      <path d="M15.5 5.4a5.5 5.5 0 1 1-5.8 8.4" />
      <path d="M9 6.8v4.4M7.5 9h3" />
    </>
  ),
  receipt: (
    <>
      <path d="M6 2.8h12v18l-2.2-1.4-2.4 1.4-2.4-1.4L8.6 20 6 18.6z" />
      <path d="M9 7.5h6M9 11h6M9 14.5h3.5" />
    </>
  ),
  file: (
    <>
      <path d="M14 2.5H6.5a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V8z" />
      <path d="M14 2.5V8h5.5" />
    </>
  ),
  key: (
    <>
      <circle cx="7.5" cy="15.5" r="4" />
      <path d="m10.5 12.5 8-8M15 8l2.5 2.5M18 5l2 2" />
    </>
  ),
  layers: (
    <>
      <path d="m12 3 9 5-9 5-9-5z" />
      <path d="m3 12.5 9 5 9-5M3 16.5l9 5 9-5" />
    </>
  ),
  activity: <path d="M2.5 12h4l2.5-6.5 5 13 2.5-6.5h5" />,
  wifiOff: (
    <>
      <path d="M3 3l18 18M8.5 15.5a5 5 0 0 1 7 0M5.5 12a9.5 9.5 0 0 1 2.2-1.6M10.2 12.3a4.4 4.4 0 0 1 1.9-.4M13.5 9.2A9.5 9.5 0 0 1 18.5 12M2.5 8.5a14 14 0 0 1 2.1-1.6M8 5.1A14 14 0 0 1 21.5 8.5" />
      <circle cx="12" cy="19" r="0.8" />
    </>
  ),
  copy: (
    <>
      <rect x="9" y="9" width="11" height="11" rx="2" />
      <path d="M5 15H4.5a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 4.5 3h9A1.5 1.5 0 0 1 15 4.5V5" />
    </>
  ),
  flag: (
    <>
      <path d="M5 21V4M5 4.5h12l-2.2 4 2.2 4H5" />
    </>
  ),
  vault: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="3" />
      <circle cx="11" cy="12" r="4.3" />
      <path d="M11 7.7v1.6M11 14.7v1.6M6.7 12h1.6M13.7 12h1.6M17.5 9.5v5" />
    </>
  ),
};

export interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'name'> {
  name: IconName;
  size?: number;
}

export function Icon({ name, size = 18, strokeWidth = 1.7, ...rest }: IconProps & { strokeWidth?: number }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {PATHS[name]}
    </svg>
  );
}

/** Brand mark: a vault door with emerald core. */
export function BrandMark({ size = 36 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      role="img"
      aria-label="PrivateVault CFO"
      className="brand-mark"
    >
      <defs>
        <linearGradient id="pv-gold" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#f2d58a" />
          <stop offset="1" stopColor="#b8871f" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="44" height="44" rx="13" fill="#0d1915" stroke="url(#pv-gold)" strokeWidth="1.6" />
      <circle cx="24" cy="24" r="12.5" fill="none" stroke="rgba(61,220,151,0.35)" strokeWidth="1.2" />
      <circle cx="24" cy="24" r="8" fill="none" stroke="#3ddc97" strokeWidth="1.8" />
      <circle cx="24" cy="24" r="2.7" fill="url(#pv-gold)" />
      <path d="M24 14.5v3M24 30.5v3M14.5 24h3M30.5 24h3" stroke="#e2bb5b" strokeWidth="1.7" strokeLinecap="round" />
    </svg>
  );
}
