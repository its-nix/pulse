import { useEffect, useState } from "react";

/** Jerusalem-time HH:MM:SS formatter shared by the desktop Header clock and the mobile drawer. */
export const clockFormatter = new Intl.DateTimeFormat("he-IL", {
  hour12: false,
  timeZone: "Asia/Jerusalem",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

/** Ticks once a second. Factored out of Header so Header (desktop) and MobileMenu (mobile) share
 * the same interval logic rather than duplicating it. */
export function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}
