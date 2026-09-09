# Israeli statutory frame for maintaining a large commercial building

Research date: 2026-09-07. Shared reference for the ICP persona research files in this directory, principally the facilities/maintenance operations champion. Scope: a 42-floor HQ tower plus a branch network, which is the Bank Hapoalim estate shape.

Method note: everything below is quoted from statutory text (Nevo statutory-text pages, `he.wikisource.org` transcriptions of רשומות, Knesset `fs.knesset.gov.il` gazette PDFs, or gov.il / official-body PDFs). No vendor blogs. Where no primary source was reachable the entry says NOT FOUND. gov.il HTML pages were Cloudflare-blocked to the researching agent; only its BlobFolder PDFs were reachable.

Why this matters commercially: every interval below is a recurring, legally compelled inspection with a named licence grade attached. A predictive-maintenance product either produces evidence that feeds these obligations or it is an extra system beside them.

## 1. חוק החשמל, התשי"ד-1954 (Electricity Law) and its regulations

### 1.1 The parent law

Gazette: https://fs.knesset.gov.il/2/law/2_lsr_208393.pdf · consolidated: https://he.wikisource.org/wiki/חוק_החשמל

Definitions (סעיף 1), verbatim:

- "מתקן חשמלי" — "מתקן המשמש לשם ייצור חשמל, הולכתו, הפצתו, צריכתו, צבירתו או שינויו (טרנספורמציה), לרבות מבנים, מכונות, מכשירים, מצברים, מוליכים, אביזרים וציוד חשמלי קבוע או מיטלטל, הקשורים במתקן".
- "עבודת חשמל" — "התקנה, **בדיקה**, שינוי, תיקון או פירוק של מתקן חשמלי, לרבות השגחה על ביצוע עבודה כאמור ועריכת תכניות טכניות לביצועה". Inspection is itself licensed work.

סעיף 6(א): "לא יעסוק אדם בביצוע עבודת חשמל, אלא אם יש בידו רשיון מאת המנהל למתן רישיונות לעבודות חשמל המתיר לו ביצוע עבודה מסוג זה ובהתאם לתנאי הרשיון".

Caveat for tender drafting: תיקון תשע"א/תשע"ו added a 12-grade תוספת to the Law, but it is marked "(החל מיום תחילתו של צו לפי סעיף 6(ד)(1))", i.e. not yet in force. The operative scope-of-work source remains the 1985 regulations.

### 1.2 תקנות החשמל (רשיונות), תשמ"ה-1985 — licence grades

https://www.nevo.co.il/law_html/law01/159_015.htm

תקנה 7 lists 12 licence types. Scope of work, current text (as amended תשנ"ד/תשנ"ה):

| תקנה | Grade | Permitted work | Gloss |
|---|---|---|---|
| 9 | חשמלאי-עוזר | "רשאי **לעזור** בביצוע עבודות חשמל במיתקן בעל מתח נמוך וזאת בפיקוחו של בעל רשיון…" | assist only, LV, supervised |
| 11(2) | חשמלאי-מעשי | "(א) כולל עריכת תכניות… כשהמיתקן בעל עצמת זרם **עד 40 X 1 אמפר**… (ב) למעט עריכת תכניות, כשהמיתקן בעל עצמת זרם העולה על 40 X 1 אמפר" | ≤1×40 A with drawings |
| 13(2) | חשמלאי-מוסמך | "(א) כל עבודות החשמל, לרבות עריכת תכניות, במיתקן בעל עצמת זרם **עד 80 X 3 אמפר**" | ≤3×80 A incl. design |
| 15(2) | חשמלאי-ראשי | "(א) לרבות עריכת תכניות – במיתקן חשמלי בעל עצמת זרם **עד 250 X 3 אמפר**" | ≤3×250 A incl. design |
| 17(2) | חשמלאי-טכנאי | "(א) כאשר עוצמת הזרם במיתקן **עד 400 X 3 אמפר** – לרבות עריכת תכניות" | ≤3×400 A incl. design |
| 19(2) | חשמלאי-הנדסאי | "(א) …כאשר המיתקן בעל עוצמת זרם **עד 630 x 3 אמפר**, לרבות עריכת תכניות" | ≤3×630 A incl. design |
| 21 | חשמלאי-מהנדס | "רשאי **לערוך כל תכנית חשמל ולבצע כל עבודת חשמל**" | unlimited |
| 23 | חשמלאי-בודק סוג 1 | "רשאי לעסוק בביצוע **בדיקות**… **עד 80 X 3 אמפר במתח נמוך**, למעט עבודות חשמל אשר תוכננו וגם בוצעו על ידו" | inspection ≤3×80 A LV |
| 25(2) | חשמלאי-בודק סוג 2 | "…**עד 250 X 3 אמפר במתח נמוך**, למעט עבודות חשמל אשר תוכננו וגם בוצעו על ידו" | inspection ≤3×250 A LV |
| 27 | חשמלאי-בודק סוג 3 | "רשאי לעסוק בביצוע בדיקות **בכל מיתקן חשמלי**" | any installation, incl. HV |

High-voltage sub-rules: grades מעשי/מוסמך/ראשי may work on HV only "בהשגחתו ובנוכחותו" of a טכנאי/הנדסאי/מהנדס and only holding "תעודת סיום של קורס בנושאי בטיחות מיתקני חשמל מתח גבוה ומתן עזרה ראשונה לנפגעי חשמל" (תקנות 11(3), 13(3), 15(3)). טכנאי and הנדסאי may work HV "למעט עריכת תכניות… ושהעבודות יבוצעו על פי תכנית שאישר בעל רשיון חשמלאי-מהנדס" (17(3), 19(3)).

Entry conditions: תקנה 22 — בודק סוג 1 requires "חמש שנים כחשמלאי-טכנאי"; תקנה 24 — סוג 2, five years as הנדסאי; תקנה 26 — סוג 3, "שנתיים כחשמלאי-מהנדס".

### 1.3 Periodic inspection

There is no single general "inspect every N years" clause in חוק החשמל. Periodicity is assembled from separate instruments.

**(a) תקנות החשמל (מיתקן חשמלי ציבורי בבנין רב קומות), תשס"ג-2003** — the key instrument for a 42-floor tower. https://www.nevo.co.il/law_html/law01/999_112.htm

- "בנין רב קומות" — "כהגדרתו בתקנות התכנון" (>29 m, see §4).
- תקנה 3(א): "מיתקן ציבורי בבנין רב קומות יתוכנן, יותקן, ייבדק ויתוחזק **בידי חשמלאי בלבד**".
- תקנה 18: "**חשמלאי בודק סוג 3**… יבדוק מיתקן ציבורי בבנין רב קומות וכל חלק שלו לאחר השלמתו ולפני הפעלתו הראשונה".
- תקנה 19, **annual**: "(א) מיתקן ציבורי בבנין רב קומות יתוחזק באופן שוטף, יישמר במצב תקין, ותבוצע בו **בדיקת תקינות אחת לשנה לפחות**." Scope per 19(ב): "(1) פעולת תאורת חירום, שלטי חירום מוארים ותאורת מכשולי טיסה; (2) **תפקוד הגנרטור לאספקה חלופית ופעולת מפסק מחלף**; (3) הימצאות מתח בכניסה למערכות אלה: (א) גילוי אש; (ב) כריזה; (ג) דלתות אוטומטיות; (ד) מעגלי תאורת חירום; (ה) תאורת מכשולי טיסה; (ו) הגברת לחץ מי כיבוי; (ז) אוורור של חדרי מדרגות; (ח) סילוק עשן וחום; (4) תקינות מערכת הארקה; (5) בדיקה חזותית של לוחות למתח נמוך; (6) בבנין רב קומות המקבל אספקה **במתח גבוה** – (א) בדיקה חזותית של לוחות למתח גבוה; (ב) **בדיקה ותחזוקה של שנאים**." Plus 19(ג) a written "דוח בדיקה" retained by the owner, and 19(ד) "ליקוי שהתגלה בזמן הבדיקה, **יתוקן בלא דיחוי**".

**(b) תקנות החשמל (התקנת גנרטורים למתח נמוך), תשמ"ז-1987** — generators, every 5 years. https://www.nevo.co.il/law_html/law01/159_016.htm

- תקנה 26(א): "כל גנרטור ייבדק בידי **חשמלאי-בודק**, בעל רשיון מתאים, לפני הפעלתו הראשונה, לאחר ביצוע שינויים בו, וכן **אחת לחמש שנים לפחות**."
- תקנה 24(א): every 3-phase generator >5 kVA must be registered with the מנהל within two weeks, naming "האחראי על הגנרטור". תקנה 25(א): "לא יפעיל אדם גנרטור קבוע… אלא אם כן נתן המנהל **היתר** להפעלתו." תקנה 29 places the duty on "מתכנן המיתקן, מתקינו, בודקו, **בעלו, מחזיקו או מפעילו**".

**(c) תקנות החשמל (הארקות ואמצעי הגנה בפני חישמול במתח עד 1000 וולט), התשנ"א-1991** — https://he.wikisource.org/wiki/תקנות_החשמל_(הארקות_ואמצעי_הגנה_בפני_חישמול_במתח_עד_1000_וולט)

- תקנה 77(א): earthing in a generation/distribution installation "ייבדקו… לפני הפעלת המיתקן ולאחר מכן **אחת לשש שנים לפחות**".
- תקנה 78: in consumer installations with elevated electrode-corrosion risk, electrode resistance and visible earthing-conductor integrity are checked "**אחת לחמש שנים לפחות**".
- תקנות 52 and 72: RCD periodic test "תיבדק **מזמן לזמן בפרקי זמן סבירים**" — no fixed interval in the text.

**(d) נציבות כבאות והצלה, מסמך דרישות כב.2010-3977, 20 September 2010** — the general commercial-building periodicity. https://www.osh.org.il/UploadFiles/06_2018/h1.pdf

| מבנה או עסק | תחזוקה ע"י חשמלאי מוסמך | בדיקה ע"י חשמלאי בודק |
|---|---|---|
| חנות או עסק במרכז קניות מקורה… לרבות קניונים | כל שנה | כל 5 שנים |
| מבנה או עסק בנוי/סגור עד 200 מ"ר | כל 5 שנים | — |
| מבנה או עסק מ-200 עד 500 מ"ר | כל שנתיים | — |
| **מבנה או עסק מעל 500 מ"ר** | **כל שנה** | **כל 5 שנים** |
| מבנה שמערכת החשמל בו בפיקוח שוטף של מהנדס חשמל | מהנדס חשמל לפחות אחת לשנה | כל 5 שנים |

Also: "בשנה שמבוצעת בדיקה על ידי חשמלאי בודק ולא נמצאו ליקויים, לא נדרשת תחזוקה על ידי חשמלאי מוסמך"; "הוראות אלו באות **להוסיף על דרישות כל דין**". The attached certificate form carries a mandatory field: "**נדרשת בדיקה תרמית/תרמוגרפית**: כן / לא… במידה ומחליט הבודק לא לדרוש בדיקה תרמית/תרמוגרפית יש לנמק מדוע!", plus a second page "הצהרת החשמלאי המתחזק את המתקן" with a "רשימת הליקויים לתיקון".

**(e) תקנות החשמל (התקנת מערכות אל-פסק סטטיות במתח נמוך), התשנ"ג-1993** — UPS. https://olaw.org.il/takanot/takanot-5512.pdf

- תקנה 13(ב): "**הארקת השיטה** של מערכת כאמור תיבדק **אחת לחמש שנים לפחות**."
- תקנה 14: "מערכת אל-פסק תתוחזק במצב תקין ויעיל; ליקויים במערכת כאמור יתוקנו **ללא דיחוי**."
- תקנה 10(א): "מערכת אל-פסק תיבנה ותמוקם כך שתתאפשר גישה נוחה לכל חלק מחלקיה למטרות תפעול ותחזוקה."

**(f) תקנות החשמל (התקנת לוחות במתח עד 1000 וולט), התשס"ג-2002** — https://he.wikisource.org/wiki/תקנות_החשמל_(התקנת_לוחות_במתח_עד_1000_וולט)

תקנה 31 inspects a panel only "לאחר השלמתו ולפני הפעלתו הראשונה". תקנה 32: "לוח יתוחזק במצב תקין ויעיל; ליקויים בלוח יתוקנו ללא דיחוי." תקנה 30(א): "לכל לוח יהיה תרשים חשמלי מעודכן" kept at the panel. **No statutory periodic panel-inspection interval — NOT FOUND.** LV thermography periodicity is contractual or insurer-driven.

### 1.4 מתח גבוה and the transformer room

**תקנות מיתקן חשמלי ציבורי בבנין רב קומות, תשס"ג-2003** (same URL as 1.3(a)):

- "מתח גבוה" — "מתח העולה על 1,000 וולט בזרם חילופין או על 1,500 וולט בזרם ישר בין שני מוליכים כלשהם באותו מעגל".
- תקנה 5 classifies electrical rooms including "(3) חדר שבו יותקן **שנאי**…; (4) חדר שבו תותקן **ערכת גנרטור** והלוח שלה; (5) חדר שבו יותקן **מצבר מרכזי** מסוג המחייב תחזוקה, ואשר קיבולת האנרגיה שלו עולה על 0.9 קוט"ש".
- תקנה 6: min height 2 m (service passage 1.80 m); adequate ventilation; "לא יותקנו בו מערכות… שאינן משמשות את חדר החשמל"; escape route ≤40 m; enclosure "מחומר לא דליק לפי ת"י 755 **ועמיד אש למשך 120 דקות לפחות**"; door "עמידת אש למשך **30 דקות** לפחות ותיסגר אוטומטית".
- תקנה 8 (transformer room): floor level between fire-truck access level and 4 m below; direct outside air; "תהיה אפשרות בטוחה לקליטת כל כמות נוזלי הבידוד והקירור שבשנאים"; "**לא יותקנו בו מעל 3 שנאים**"; access via corridors and airlocks (תא ביניים).

**תקנות החשמל (עבודה במיתקן חי או בקרבתו), התשע"ד-2014** — https://olaw.org.il/takanot/takanot-7349.pdf

HV defined as >1,000 VAC and ≤52 kV. Minimum crew "במיתקן חי במתח גבוה – **שלושה חשמלאים לפחות**"; person in charge "במתח גבוה – **חשמלאי מהנדס**". Insulating equipment re-test: "מוט מבודד למתח גבוה – **אחת לשנתיים לפחות**"; barriers, rods, sheets and covers "ייבדקו **בדיקה חשמלית במעבדה, אחת לשנתיים לפחות**". Thermography competence: "**בדיקה תרמוגרפית** במיתקן מתח גבוה תבוצע בידי חשמלאי בעל רישיון **חשמלאי טכנאי לפחות** או חשמלאי מסויג."

**תקנות החשמל (התקנת כבלי חשמל במתח גבוה), התשס"ב-2001** — https://olaw.org.il/takanot/takanot-6138.pdf · תקנה 5(ב): installation, connections, "**בדיקתו, ותחזוקו** יבוצעו **בידי חשמלאי בלבד**". Test results "יישמרו בידם למשך כל תקופת פעילותו של המיתקן החשמלי".

## 2. HVAC, cooling towers, Legionella

### 2.1 חוק הסדרת העיסוק בעבודה במערכת קירור או מיזוג אוויר, התשפ"ה-2025

Gazette: https://fs.knesset.gov.il/25/law/25_lsr_5482863.pdf · text: https://he.wikisource.org/wiki/חוק_הסדרת_העיסוק_בעבודה_במערכת_קירור_או_מיזוג_אוויר

A brand-new occupational-licensing regime for HVAC work, directly relevant to how chiller and AHU maintenance contracts must be specified.

- סעיף 3(א): "לא יבצע אדם עבודה במערכת קירור או מיזוג אוויר כמפורט בטור ב' בתוספת הראשונה **אלא אם כן בידו רישיון** מהסוג המתאים…"
- Grades (סעיף 2): דרגה 1 up to **18 kW** cooling output; דרגה 2 up to **70 kW**; דרגה 3 "רישיון לביצוע עבודה **בכל** מערכת קירור או מיזוג אוויר". A 42-floor tower's chiller plant needs דרגה 3.
- תוספת ראשונה חלק ב' (licensed maintenance acts) includes "(4) בדיקה או תיקון של **נזילות קרר**"; "(8) בדיקה, תיקון או טיפול במערכת קירור או מיזוג אוויר **מסוג צ'ילר**, לרבות בדיקה וטיפול במשאבת מים וביחידת מפוח נחשון"; "(12) בדיקה, החלפה, שינוי, פירוק, תיקון או טיפול **במעבה או במאייד**"; "(13) הגדרת הגנות לתפעול תקין של מערכת… מסוג צ'ילר". דרגה 3 adds "(3) הוספה או החלפה של **שמן**".
- Commencement (סעיף 63): flammable refrigerants 3 months from publication or entry into force of the סעיף 59 regulations, whichever is later, the consolidated text noting "תחילתן של התקנות לפי סעיף 59, היא ביום 16.7.2025"; all other refrigerants **18 months** from that date, roughly Jan 2027. Multi-year FM contracts should anticipate this.

### 2.2 Legionella and cooling towers

Status: NOT FOUND — no binding תקנות בריאות העם dedicated to Legionnaires' disease or cooling towers. The duty rides on Ministry of Health הנחיות/חוזרים issued under פקודת בריאות העם, 1940, plus business-licensing conditions. Be precise about this in any compliance memo.

**מדריך עזר לבקרה פנימית למניעת התרבות חיידקי לגיונלה באתרים, מוסדות ועסקים, משרד הבריאות, 20 March 2015** — https://www.gov.il/BlobFolder/policy/bsv-ligionella-bakara/he/files_publications_MISC_ligionella_bakara.doc

Duty allocation, verbatim: "**האחריות למניעת התרבות חיידקי לגיונלה מוטלת על מחזיק ומנהל אתר, מוסד או עסק.**" Cooling-tower frequencies from "רשימה 3: מגדלי קירור":

- item 24, **daily**: "בדיקה יומית המבטיחה הפעלה תקינה של המערכת על פי מדריך ההפעלה".
- item 25, **weekly**: "בדיקה שבועית של מצב המערכת, ניקיונה וניקיון המים… זרימת מים אחידה על חומר המילוי (fill pack); כל המשטחים הנראים נקיים מ: ביופילם או אצות / אבנית / קורוזיה".
- item 26: ongoing chemical monitoring (קשיות, מליחות).
- item 27, **annual minimum**: "בדיקות מיקרוביאליות לספירה כללית ולגיונלה — מתבצע אחת לשנה לפחות. הערה: במיקום רגיש נדרש תגבור הניטור לפעמיים בשנה או אחת לרבעון".
- item 33, **annual minimum**: "ניקוי וחיטוי סדירים מתבצע לפחות אחת לשנה, או בתדירות מוגברת בהתאם לתנאי המיקום".
- items 29-30: corrective actions on threshold exceedance, and documentation of results plus the corrective actions taken.
- item 1029: a procedure for safe restart "לאחר שלא היה בשימוש מעל 10 ימים"; note "מעל השבתה של **48 שעות** ינוקזו המים ויסוחררו יחד עם חומרי הטיפול לכל חלקי המערכת… מעל 10 ימים יש לסחרר מים עם חומרי החיטוי לכל חלקי המערכת".
- Domestic water elsewhere in the guide: visual inspection of water tanks "אחת לחודש"; thorough periodic cleaning and disinfection "אחת לשנה לפחות".

The parent 2011 guidance ("הנחיות למניעת התרבות חיידקי לגיונלה במערכות מים – פברואר 2011") is cited by the 2015 guide but its URL now returns an empty body — primary text NOT FOUND. חוזר משרד הבריאות 2/2016 (https://www.gov.il/BlobFolder/policy/bz02-2016/he/files_circulars_bz_bz02_2016.pdf) is watermarked "לא בתוקף"; treat as historical. A July 2025 MoH document exists but its תחולה is medical institutions, not commercial offices — do not mis-apply it to a bank.

### 2.3 Israeli standards on HVAC, cooling towers, UPS

NOT FOUND as a mandatory ת"י imposing maintenance periodicity on HVAC plant, cooling towers or UPS. The binding instruments are, respectively, the 2025 HVAC licensing law, the MoH Legionella guidance, and תקנות החשמל אל-פסק 1993. Note תקנות מקורות אנרגיה 2018 reference ISO 50001 by name (§6).

## 3. Fire-safety maintenance

### 3.1 חוק הרשות הארצית לכבאות והצלה, התשע"ב-2012

https://he.wikisource.org/wiki/חוק_הרשות_הארצית_לכבאות_והצלה

- סעיף 40(א): "**האחריות** לקיום הוראות בעניין בטיחות אש והצלה… חלה על **בעל נכס ועל מחזיק בנכס**…; לעניין זה, יראו **אדם העוסק בתחזוקת שטחים משותפים** בנכס כמחזיק לעניין השטחים המשותפים בלבד."
- סעיף 41: "האחראי חייב למלא אחר כל הוראה לפי כל דין בעניין בטיחות אש והצלה, **במועד שנקבע לכך**, **ולהחזיק אמצעי בטיחות אש והצלה במצב תקין**."
- סעיף 42(א)(1) empowers regulation of "סידורי בטיחות אש והצלה… קביעת איכותם, **תחזוקתם ובדיקת תקינותם**"; §42(a)(4) a duty to employ a "**ממונה בטיחות אש והצלה**" where scale justifies it.
- סעיף 79/76: corporate officer liability — "נעברה עבירה… בידי תאגיד או בידי עובד מעובדיו, **חזקה היא כי נושא משרה בתאגיד הפר את חובתו**… אלא אם כן הוכיח כי עשה כל שניתן כדי למלא את חובתו."
- סעיף 126ח(א): by **1 March 2028** the Minister must issue regulations based on NFPA 101 chapters 13, 37, **39 (תעסוקה ומשרדים)** and 40. The coming regime for office towers; flag in any multi-year FM contract.

### 3.2 תקנות שירותי הכבאות (ציוד כיבוי בבנין מסחרי), תשל"ב-1971

https://he.wikisource.org/wiki/תקנות_שירותי_הכבאות_(ציוד_כיבוי_בבנין_מסחרי) · תקנה 2 puts the duty on "הבעל או המחזיק" to obtain, install "ולהחזיקו במצב תקין"; תקנה 5: "ציוד כיבוי המותקן… יוחזק על ידי הבעל או המחזיק **במצב תקין בכל עת**". No numeric periodicity — NOT FOUND.

### 3.3 הוראת נציב כבאות והצלה 550, פרק 500 (in force Jan 2012, updated Feb 2022)

https://www.gov.il/BlobFolder/policy/directive_550/he/תיקון%20הוראת%20נציב%20550%20-%20נוסח%20סופי%20-%207.2.22.pdf

3.4.7.1(א): "התקנת מערכת גילוי אש **תאושר על ידי מעבדה מוכרת**", except ≤10 detectors, approved by "חברות בתו תקן לתחזוקת מערכות גילוי אש". 3.4.7.3(א): same for water-based suppression, except ≤10 sprinklers. 3.4.7.4: "כל המסמכים המתארים את מערכות גילוי וכיבוי אש **וההוראות לתחזוקה, לפיקוח, ולבקרה** יישמרו במקום מאושר **למשך כל אורך חיי המערכת**." The directive states no testing interval — NOT FOUND.

### 3.4 The maintenance standards

תקנות התכנון והבנייה (בקשה להיתר), פרק ד' names them: ת"י 1220 חלק 11 (מערכות גילוי אש: תחזוקה), ת"י 1928 (מערכות לכיבוי אש במים: בקרה, בדיקה ותחזוקה), ת"י 2206 חלק 2 (גלגילון), ת"י 129 חלק 2 (מטפים). תקנה 3.4.10.1 requires an approved laboratory to certify installed fire-safety systems; for ≤10 detectors a "תו תקן לעניין ת"י 1220 חלק 11" holder, for ≤10 sprinklers a ת"י 1928 holder.

Periodicity inside ת"י 1220 חלק 11 and ת"י 1928: **NOT FOUND in a primary source.** SII's page (https://www.sii.org.il/he/fire-6) says only that the standard "קובע את **דרישות המינימום לבחינות תקופתיות ולבדיקות ותחזוקה**" without publishing the interval. The commonly repeated "annual plus a report to the regional fire service" appears only on contractor marketing sites and is not treated as sourced here.

ת"י 1001: NOT FOUND as a currently operative maintenance obligation; it does not appear in the current תקנות התכנון והבנייה fire chapter.

## 4. תקנות התכנון והבניה (בקשה להיתר, תנאיו ואגרות), תש"ל-1970

https://www.nevo.co.il/law_html/law01/044_046.htm

Height classes: "בנין גבוה" — entrance-to-top-occupied-floor difference "עולה על 13 מטרים ואינו עולה על 29 מטרים"; "בנין רב קומות" — "עולה על 29 מטרים". A 42-floor tower is unambiguously רב-קומות. Also "חדר טכני" — "חדר המכיל מערכות לשירות הבניין כגון: חשמל, גנרטור, דוודים וכיוצא באלה".

What a רב-קומות must have:

- **Generator, פרט 3.7.4.1**: it must power "להארה, באמצעות תאורת חירום, של כל מוצא בטוח בניין, מרחבים מוגנים, והפרוזדורים…, **להפעלת משאבות מים לכיבוי אש**, **למפוחי יניקת עשן**, **למפוחים במערכת על-לחץ**, **להפעלת המעליות**… ולמערכת האיוור המכני של המקלטים והמעליות, וכן למיתקן תאורה לאזהרה מפני מכשולי טיסה" (the מערכות החירום). 3.7.4.1(ב): on mains failure "**יתחיל הגנרטור לפעול באופן אוטומטי**". Diesel sets: enclosure "עמידי אש למשך שעתיים לפחות", fresh-air ventilation, fire doors, fuel storage per תקנות רישוי עסקים (אחסנת נפט). 3.7.4.1(ז): supply to emergency systems via "**כבל מוגן אש לטמפרטורה של 800 מעלות צלזיוס למשך 90 דקות לפחות**".
- **Stair pressurisation, פרט 3.7.2.1(3)**: "בבנין רב-קומות, בחדר מדרגות מוגן, **תותקן מערכת על לחץ**", with automatic smoke-release openings at the top.
- **Lifts, פרטים 3.7.3.3/3.7.3.4/3.7.3.10/3.7.3.11**: at least two lifts accessible from every floor; at least one stretcher lift (min 2.10 × 1.10 m) per ת"י 2481; two lifts defined as מעליות חירום, at least one being the stretcher lift and water-resistant per ת"י 2481 חלק 72; and on mains failure "**יופעלו בבנין רב-קומות שתי המעליות לפחות**… **על ידי זרם חשמל שמספק הגנרטור**".
- **Fire brigade access, פרט 3.7.5.1**: access way ≥4 m wide, marshalling area ≥6 × 12 m, ≤6 m from the facade with a rescue window.
- **Sprinklers and detection for office use, טבלה 3.4.11.16** (תק' (מס' 2) תשפ"ד-2023): a building with any of floor area above/below entry level >500 m², total area >3,000 m², **or 3 floors or more** requires מערכת התרעת אש, מערכת גילוי אש, מתזים and מערכת כריזה. A 42-floor HQ triggers all four.
- **Firefighters' telephone, פרט 3.4.9.x**: required where "גובה הבניין עולה על 42 מטרים", with a socket on every floor, in the protected stairwell and in the floor lobby.

## 5. Lifts and pressure vessels — פקודת הבטיחות בעבודה [נוסח חדש], תש"ל-1970

https://www.nevo.co.il/law_html/law00/74793.htm

- Definitions: "בודק מוסמך" — "מי שהמפקח הראשי **הסמיכו בכתב** לעשות בדיקות וניסויים לפי האמור באותו סימן".
- סעיף 59א: a new lift may not enter service unless "נוסתה ונבדקה ביסודיות בידי בודק מוסמך ונתקבל **תסקיר**".
- **סעיף 60, six months**: "לא ישתמשו במעלית אלא אם נבדקה **בדיקה יסודית בידי בודק מוסמך תוך ששת החדשים שקדמו לשימוש** ונתקבל תסקיר על תוצאות הבדיקה."
- סעיף 60א: "נמצא על פי תסקיר… **פגם שבגללו אין המעלית ראויה לשימוש, לא תופעל המעלית עד לתיקונו**."
- סעיף 67 (מעלית מתמדת) and סעיף 68 (non-power-operated): read "שנים עשר חדשים" for "ששה חדשים".
- **סעיף 70ד, escalators, 12 months**; סעיף 70ו requires the inspector to affix a label recording the inspection and its date.
- **סעיף 119א(א), 14 days**: the inspector "ימסור, תוך 14 יום… **תסקיר**… **לתופש המפעל**, והעתקו **למפקח העבודה האזורי**".
- **סעיף 194** is why this binds a bank tower and not only a factory: "חצרים שאינם חלק ממפעל ומשתמשים בהם **במעלית, בדרגנוע או במיתקן לחץ**, יחולו עליהם ההוראות… **כאילו היו מפעל**… אולם… יהיה **בעל המעלית, הדרגנוע או מיתקן הלחץ**… **אחראי להפרתן**".
- סעיף 200(ב): such premises must keep a statutory "פנקס מפעל".
- סעיף 229: an inspector who inspects without due thoroughness, or knowingly files a false תסקיר, faces a fine or up to a year's imprisonment.

Pressure vessels in the same Ordinance: **דוד קיטור 14 months** (ס' 104(א)); **קולט קיטור 26 months** (ס' 110); **קולט אויר 26 months**, extendable to 4 years for a seamless receiver (ס' 115); **מכונת הרמה 14 months** (ס' 81); **חבלים, שרשראות ואבזרי הרמה 6 months** (ס' 75).

## 6. Energy survey — תקנות מקורות אנרגיה (ביצוע סקר לאיתור פוטנציאל לשימור אנרגיה), תשע"ט-2018

https://www.nevo.co.il/law_html/law00/158642.htm

- Who is caught, תקנה 1: "צרכן אנרגיה" — "צרכן אנרגיה שסך כל צריכת האנרגיה השנתית הכוללת **בכל חצריו** עולה על **1,250 טון שווה ערך נפט**… בחישוב צריכת החשמל לפי **210 גרם שווה ערך נפט לקילוואט שעה**". Aggregated across all premises, so a bank aggregates HQ plus the branch network. Roughly **5.95 GWh/yr** electricity as the practical trigger.
- תקנה 2(א): submit a survey plan for approval, "על בסיס **המפרט**", at the frequency in תקנה 4.
- תקנה 3(א): submit the survey itself "**בתוך שנה מיום מתן האישור** לתכנית הסקר".
- **תקנה 4, the cycle**: a new plan "**בתום 4.5 שנים** מיום אישור הסקר הקודם"; stretched to "**בתום שש שנים**" for a consumer holding a valid **ISO 50001** certificate "בכל אחת משלוש השנים שקדמו".
- תקנות 5-6 (mandatory implementation) bind state-audited or heavily state-funded bodies only, requiring implementation of economically viable recommendations within three years, "כדאיות כלכלית" defined as payback "אינה עולה על **שלוש שנים**". A commercial bank is generally outside תקנה 5, so its duty is to survey and report, not to implement.
- תקנה 8 repeals the 1993 regulations; cite the 2018 version.
- A draft "תקנות החשמל (התקנת והפעלת גנרטורים), תשפ"ד-2024" exists at https://www.tazkirim.gov.il but is not yet law.

## 7. Accessibility — relevant to the branch network

**תקנות שוויון זכויות לאנשים עם מוגבלות (התאמות נגישות לשירות), התשע"ג-2013** — https://he.wikisource.org/wiki/תקנות_שוויון_זכויות_לאנשים_עם_מוגבלות_(התאמות_נגישות_לשירות)

- תקנה 27(א): accessibility adjustments must be "זמינות ושמישות… **בכל שעות מתן השירות**, זולת אם מתקיימות הפסקות בשימוש עקב תקלות טבעיות או לצורך ביצוע פעולות תחזוקה". 27(ב): "החייב **יבצע פעולות תחזוקה שוטפות** להתאמות הנגישות…".
- **תקנה 28(א), five years, with a chain rule**: "בדיקה כאמור תיעשה **לפחות אחת ל-5 שנים**… (2) היה השירות חלק מרשת, **תבוצע בדיקה כאמור על ידי הרשת** ותאושר בידי מורשה לנגישות השירות; (3) תוצאות הבדיקה… **יהיו זמינים, בכל עת, לעיון הציבור**". 28(ב): remediation "**לא יאוחר מ-6 חודשים** ממועד ביצוע הבדיקה".

**תקנות… (התאמות נגישות למקום ציבורי שהוא בניין קיים), התשע"ב-2011** — https://he.wikisource.org/wiki/תקנות_שוויון_זכויות_לאנשים_עם_מוגבלות_(התאמות_נגישות_למקום_ציבורי_שהוא_בניין_קיים) · תקנה 11(א): adjustments must be "תקינות וזמינות בכל עת שהמקום פתוח לציבור". תקנה 12(א): records kept "**7 שנים לפחות**". ת"י 1918 חלקים 1, 2, 3.1, 3.2, 4 are incorporated by reference.

## 8. Consolidated periodicity table

| System | Interval | Who | Source |
|---|---|---|---|
| מיתקן חשמלי ציבורי, בניין רב-קומות (generator run, transfer switch, emergency lighting, earthing, LV panels, HV panels, transformers) | **1 year** | חשמלאי | תק' רב קומות 2003, תק' 19 |
| Same, pre-energisation | once, before first operation | חשמלאי בודק סוג 3 | ibid. תק' 18 |
| גנרטור | **5 years** (+ first operation, + after changes) | חשמלאי-בודק | תק' גנרטורים 1987, תק' 26(א) |
| הארקות, מיתקן ייצור/חלוקה | **6 years** | בודק | תק' הארקות 1991, תק' 77(א) |
| הארקות, מיתקן צריכה with corrosion risk | **5 years** | בודק | ibid. תק' 78 |
| אל-פסק (UPS), הארקת שיטה | **5 years** | — | תק' אל-פסק 1993, תק' 13(ב) |
| Commercial building >500 m², תחזוקה | **1 year** | חשמלאי מוסמך | נציבות כבאות כב.2010-3977 |
| Commercial building >500 m², בדיקה | **5 years** | חשמלאי בודק | ibid. |
| HV insulating rods, blankets, covers | **2 years**, lab electrical test | מעבדה | תק' עבודה במיתקן חי 2014 |
| **מעלית** | **6 months** | בודק מוסמך | פקודת הבטיחות ס' 60 |
| דרגנוע | **12 months** | בודק מוסמך | ibid. ס' 70ד |
| תסקיר delivery | **14 days** | בודק מוסמך → תופש + מפקח עבודה אזורי | ibid. ס' 119א |
| דוד קיטור | **14 months** | בודק דוודים מוסמך | ibid. ס' 104 |
| קולט קיטור | **26 months** | בודק דוודים מוסמך | ibid. ס' 110 |
| קולט אויר | **26 months** (to 4 yrs if seamless) | בודק דוודים מוסמך | ibid. ס' 115 |
| מכונת הרמה | **14 months** | בודק מוסמך | ibid. ס' 81 |
| חבלים, שרשראות, אבזרי הרמה | **6 months** | בודק מוסמך | ibid. ס' 75 |
| מגדל קירור, ניטור לגיונלה | **1 year** min (2×/yr or quarterly if sensitive) | — | מדריך משהב"ר 2015, פריט 27 |
| מגדל קירור, ניקוי וחיטוי | **1 year** min | — | ibid. פריט 33 |
| מגדל קירור, בדיקה תפעולית / חזותית | **daily** / **weekly** | — | ibid. פריטים 24-25 |
| מאגרי מים, בדיקה חזותית | **1 month** | — | ibid. |
| סקר אנרגיה | new plan at **4.5 years** (**6** with ISO 50001) | הממונה, משרד האנרגיה | תק' מקורות אנרגיה 2018, תק' 4 |
| נגישות שירות, בדיקה תקופתית | **5 years**, chain-level | מורשה נגישות השירות | תק' נגישות לשירות 2013, תק' 28 |
| מערכות גילוי אש (ת"י 1220-11), כיבוי במים (ת"י 1928) | **NOT FOUND** in primary source | חברה בעלת תו תקן | — |

## 9. Hebrew technical vocabulary as used in the statutes

**Electrical:** מיתקן חשמלי · מיתקן ציבורי · מיתקן חירום · מעגל חיוני · מעגל חירום · לוח חירום · לוח חלוקה · לוח ראשי · פס צבירה · מפסק מחלף (transfer switch) · מפסק מגן / זרם דלף (RCD) · מבטח · אבזר · מובל · תיול · מחסום אש · פיר · חדר חשמל · חדר טכני · תא ביניים (airlock) · מעבר שירות ותחזוקה · שנאי · טרנספורמציה · ערכת גנרטור · מצבר מרכזי · אספקה חלופית · אספקה מקבילה · אספקת אל-פסק · מעקף תפעולי · מעקף לתחזוקה · הארקת יסוד · הארקת הגנה · הארקת שיטה · אלקטרודת הארקה · פס השוואת פוטנציאלים · איפוס · מתח נמוך / מתח נמוך מאוד / מתח גבוה · עצמת זרם · בדיקה תרמית/תרמוגרפית · תעודת בדיקת מתקן חשמלי · דוח בדיקה · ליקוי · המנהל (מנהל עניני חשמל).

**Licence grades:** חשמלאי-עוזר · חשמלאי-מעשי · חשמלאי-מוסמך · חשמלאי-ראשי · חשמלאי-טכנאי · חשמלאי-הנדסאי · חשמלאי-מהנדס · חשמלאי-בודק סוג 1/2/3 · חשמלאי-מסויג · חשמלאי-שירות · בודק מוסמך · בודק דוודים מוסמך · מורשה לנגישות השירות / לנגישות מבנים, תשתיות וסביבה.

**Fire:** בטיחות אש והצלה · אמצעי בטיחות אש והצלה · האחראי (בעל נכס / מחזיק בנכס) · ממונה בטיחות אש והצלה · מערכת גילוי אש · מערכת התרעת אש · מערכת כריזה · מערכת כיבוי אש · מתזים · רגש זרימה · גלגילון · ברז כיבוי · הידרנט · מטף · מזנק · זרנוק · חיבור הסנקה / חיבור כבאים · רכזת התרעת אש · לוח פיקוד כבאים · טלפון כבאים · לחצן אזעקה · מוצא בטוח · דרך מילוט · חדר מדרגות מוגן · מבואה קומתית · מערכת על-לחץ · סילוק/שחרור עשן · מפוח יניקת עשן · מדף אש / מדף עשן / מדף ויסות · מפתח אש · מעלית חירום · מעלית אלונקה · רחבת היערכות · דרך גישה · עמידות אש · מחיצת אש · דלת אש · אגף אש · מעבדה מאושרת/מוכרת · תו תקן · מאגר מים · תיק שטח.

**HVAC and water:** מערכת קירור או מיזוג אוויר · קרר (refrigerant) · צ'ילר · מעבה · מאייד · סוללת עיבוי · מחליף חום · יחידת מפוח נחשון (FCU) · מערכת הולכת הקרר · ואקום · מילוי/ריקון/מיחזור/השבת קררים · מכל התפשטות · מגדל קירור · חומר מילוי (fill pack) · ביופילם · אבנית · קורוזיה · דיגום · ניטור · ערכי סף · חיטוי · מתקן תברואה · מים מסוחררים.

**Buildings and general:** בנין גבוה · בנין רב קומות · מפלס הכניסה הקובעת · קומה תחתית · עורך הבקשה · רשות הכבאות · תסקיר · פנקס המפעל · תופש המפעל · מפקח עבודה אזורי · בדיקה יסודית · בדיקה תקופתית · צרכן אנרגיה · שווה ערך נפט · סקר לאיתור פוטנציאל לשימור אנרגיה · כדאיות כלכלית · הממונה (על שימור אנרגיה) · גוף התעדה · התאמות נגישות · דרך נגישה · כבש · ניגוד חזותי/מישושי.

## 10. Gaps — NOT FOUND

1. Testing periodicity inside ת"י 1220 חלק 11 and ת"י 1928. SII does not publish the interval and the standards are paywalled. The "annual plus report to the regional fire service" figure circulates only on contractor marketing sites. Resolve by buying the standards or obtaining the fire chapter of the מפרט אחיד under חוק רישוי עסקים.
2. A binding תקנות בריאות העם on Legionnaires' disease or cooling towers. None located; the duty rides on MoH guidance plus business-licensing conditions. The Feb-2011 core guidance PDF is a dead link and חוזר 2/2016 is watermarked "לא בתוקף".
3. ת"י 1001 — no current binding maintenance obligation traceable.
4. A general statutory periodic-inspection interval for electrical installations under חוק החשמל. Intervals come from the separate instruments in §1.3 plus the 2010 Fire Commission requirements document, which is an administrative requirements letter, not a regulation, and says so.
5. The full list of הוראות נציב כבאות — the gov.il HTML index was Cloudflare-blocked; only directive 550's PDF was retrievable. Directive 503 ("הכנת תיק שטח") is referenced elsewhere and is likely relevant to a tower. Index: https://www.gov.il/he/pages/commissioner_directives_new
6. LV panel thermography periodicity — no statutory interval; the only statutory hooks are the justify-if-declined checkbox on the Fire Commission's certificate form and the HV competence rule in תקנות עבודה במיתקן חי.
