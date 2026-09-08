import { useEffect, useRef } from "react";

/**
 * What the isolation badge actually claims, and what it does not (ICP review 2026-09-08).
 *
 * All three buyer personas flagged the always-on header badge, from three different angles: a
 * security claim that cannot be verified from the badge itself; a promise the facilities buyer
 * would be repeating in rooms where they would be held to it; and a standing assertion the
 * economic sponsor would have to defend. The PRD mandates the badge on every screen permanently,
 * so the fix is not to remove it — it is to make a permanently displayed security claim lead
 * somewhere that states its own scope.
 *
 * The security reviewer's specific objection was that the badge describes the sensor path and
 * says nothing about the path that actually matters: a bank employee opening this dashboard from
 * a bank-managed endpoint. That distinction is the first thing this panel makes.
 *
 * Every line here is a statement about the deployed architecture (ADR 0001, `deploy/Caddyfile`,
 * `deploy/docker-compose.yml`) or about what the product does not hold. Nothing here should be
 * softened into marketing, and nothing should be added that the deployment cannot demonstrate.
 */

interface IsolationDetailProps {
  open: boolean;
  onClose: () => void;
}

const IS_ISOLATED: string[] = [
  "מסלול החיישנים: הנתונים מהסניפים מגיעים ברשת סלולרית ייעודית (APN פרטי) שאין לה נתיב לרשת הבנק.",
  "המערכת אינה מתחברת למערכות הליבה של הבנק ואינה קוראת מהן.",
  "המערכת אינה מחזיקה נתוני לקוחות של הבנק — רק מדידות ציוד, התראות ומשתמשי המערכת.",
];

const IS_NOT_ISOLATED: string[] = [
  "הגלישה שלך עכשיו: הדפדפן שבו נפתח המסך הזה הוא תחנת קצה שלך, ולא חלק מהבידוד שהתג מתאר.",
  "ספק הסלולר המפעיל את ה-APN הוא צד שלישי לכל דבר, ויש להתייחס אליו כך בבדיקת ספקים.",
  "ציוד שמותקן פיזית באתרי הבנק כפוף לאישור נפרד של גורמי הביטחון והבטיחות, בנוסף לאישור אבטחת המידע.",
];

const CONTROLS: string[] = [
  "כניסה עם משתמש אישי ואימות דו-שלבי (TOTP). אין חשבון משותף.",
  "כניסה עם Google היא אופציונלית, כבויה כברירת מחדל, ומוגבלת לרשימת כתובות מאושרות.",
  "התעבורה מוצפנת ב-HTTPS גם בתוך הרשת הפרטית.",
  "כל שינוי סף, השתקה וכניסה נרשמים ביומן ביקורת בלתי ניתן לשינוי, הניתן לייצוא.",
];

export default function IsolationDetail({ open, onClose }: IsolationDetailProps) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 pt-20"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="isolation-title"
        data-testid="isolation-detail"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl rounded-xl bg-white p-5 shadow-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <h2 id="isolation-title" className="text-lg font-bold text-slate-900">
            מה מבודד, ומה לא
          </h2>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            className="rounded-lg px-2 py-1 text-sm text-slate-500 hover:bg-slate-100"
          >
            סגירה
          </button>
        </div>

        <p className="mt-2 text-sm text-slate-600">
          התג בכותרת מתאר את מסלול החיישנים בלבד. להלן ההיקף המדויק.
        </p>

        <section className="mt-4">
          <h3 className="text-sm font-bold text-emerald-800">מבודד</h3>
          <ul className="mt-1.5 space-y-1.5">
            {IS_ISOLATED.map((line) => (
              <li key={line} className="text-sm text-slate-700">
                • {line}
              </li>
            ))}
          </ul>
        </section>

        <section className="mt-4">
          <h3 className="text-sm font-bold text-amber-700">לא מבודד — ויש להתייחס לכך</h3>
          <ul className="mt-1.5 space-y-1.5">
            {IS_NOT_ISOLATED.map((line) => (
              <li key={line} className="text-sm text-slate-700">
                • {line}
              </li>
            ))}
          </ul>
        </section>

        <section className="mt-4">
          <h3 className="text-sm font-bold text-slate-800">בקרות משלימות</h3>
          <ul className="mt-1.5 space-y-1.5">
            {CONTROLS.map((line) => (
              <li key={line} className="text-sm text-slate-700">
                • {line}
              </li>
            ))}
          </ul>
        </section>

        <p className="mt-4 border-t border-slate-200 pt-3 text-xs text-slate-500">
          סביבת ההדגמה פועלת על שרת ייעודי יחיד, נגיש דרך רשת פרטית בלבד ומאחורי הזדהות. הנתונים
          בהדגמה מסומלצים.
        </p>
      </div>
    </div>
  );
}
