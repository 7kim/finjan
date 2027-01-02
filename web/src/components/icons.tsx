// The icons of the approved design (docs/design), drawn for Finjan.

import type { ReactNode } from "react";

const icon = (shape: ReactNode) =>
  function Icon({ className }: { className?: string }) {
    return (
      <svg
        aria-hidden="true"
        className={className}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {shape}
      </svg>
    );
  };

export const CupIcon = icon(
  <path d="M5 6h14l-2 11a3 3 0 0 1-3 2.5h-4A3 3 0 0 1 7 17zM5.7 10.5h12.6" />,
);
export const ListIcon = icon(
  <path d="M8.5 6.5h11M8.5 12h11M8.5 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01" />,
);
export const ChatIcon = icon(
  <path d="M5 5h14a1.5 1.5 0 0 1 1.5 1.5V15a1.5 1.5 0 0 1-1.5 1.5h-7L7.5 20v-3.5H5A1.5 1.5 0 0 1 3.5 15V6.5A1.5 1.5 0 0 1 5 5zM8 9.5h8M8 12.5h5" />,
);
export const BarsIcon = icon(<path d="M5 19.5v-6M10 19.5v-11M15 19.5v-8M20 19.5v-14" />);
export const MachineIcon = icon(
  <path d="M5 4.5h14v6H5zM7 10.5v9M5 19.5h14M12 10.5V13M10 14.5h5l-.6 3h-3.8z" />,
);
export const SettingsIcon = icon(
  <>
    <path d="M4 7.5h8M17 7.5h3M4 16.5h3M12 16.5h8" />
    <circle cx="14.5" cy="7.5" r="2.5" />
    <circle cx="9.5" cy="16.5" r="2.5" />
  </>,
);
export const NextIcon = icon(<path d="M9.5 5.5L16 12l-6.5 6.5" />);
export const TickIcon = icon(<path d="M5 12.5l4.5 4.5L19 7.5" />);
export const BackIcon = icon(<path d="M14.5 5.5L8 12l6.5 6.5" />);
export const PlusIcon = icon(<path d="M12 5v14M5 12h14" />);
export const SunIcon = icon(
  <>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4" />
  </>,
);
export const SendIcon = icon(<path d="M5 12h14M13 6l6 6-6 6" />);
export const DropIcon = icon(
  <path d="M12 4c3.5 4.3 5.5 7 5.5 9.8a5.5 5.5 0 0 1-11 0C6.5 11 8.5 8.3 12 4z" />,
);
export const WarningIcon = icon(<path d="M12 4.5L21 19.5H3zM12 10v4.5M12 17v.01" />);

/** The small diamond that marks the open tab. */
export function Gem({ className }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} viewBox="0 0 18 18">
      <path d="M9 1l8 8-8 8-8-8z" fill="currentColor" />
    </svg>
  );
}
