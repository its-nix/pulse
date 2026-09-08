# ICP research: Security / IT gatekeeper — Bank Hapoalim

> Evidence file, not a persona. Compiled 2026-09-07. Every claim below carries a
> primary-source URL. Where no primary source was found, the item says **NOT FOUND**
> and nothing is asserted.
>
> **Reading note on dates.** Israeli banking cyber regulation changed structurally in
> this window. Directive 364 (published 18 Nov 2024) came into force **18 May 2026**
> and on that date **cancelled directives 357, 361 and 363**. As of the date of this
> file, 364 is the operative directive; 361/357/363 are historical but still shape the
> vocabulary and the contract templates in circulation.

---

## Identity and seat in the org (titles, division, reporting line)

### Where the gatekeeper actually sits at Bank Hapoalim (bank's own words)

- **Title in the bank's own Hebrew:** **מנהל הגנת הסייבר ואבטחת המידע (CISO)** — sometimes written
  **מנהל הגנת סייבר ואבטחת מידע ראשי (CISO)**.
- **Reporting line, from the bank's ESG Report 2025** (PDF created 30 Apr 2026):
  "**מערך הגנת הסייבר של הבנק מנוהל על ידי מנהל הגנת סייבר ואבטחת מידע ראשי (CISO) וכפוף למנהלת
  חטיבת הטכנולוגיה והמחשוב.**" — the bank's cyber-defence array is run by the CISO, who **reports
  to the head of the Technology and Computing Division** (a Deputy CEO).
  https://www.bankhapoalim.co.il/sites/default/files/media/PDFS/SocialBanking/ESG_poalim_2025_may.pdf
  (The Hebrew uses the feminine "מנהלת", stale copy from Eti Ben-Zeev's tenure; the division has
  been headed by Erez Rachmil since 19 March 2025 — see below. Reporting *line* is current.)
- The same passage lists the array's responsibilities: running the cyber-defence array; advising
  management; helping define and enforce cyber policy; developing and monitoring the bank's cyber
  risk programme; awareness; "**תכלול של ניהול אירועי סייבר ובקרה עליהם**" (integrating and
  controlling cyber-incident management). This is 364 §28 restated in the bank's voice.
- **Directors' and Management Report as at 31 Dec 2025** (published 5 Mar 2026) §3.5.3:
  "**סיכוני אבטחת מידע וסייבר בבנק מנוהלים על-ידי מערך אבטחת מערכות מידע וסייבר בחטיבת הטכנולוגיה
  והמחשוב.**"
  https://www.bankhapoalim.co.il/sites/default/files/media/DohotKaspiem/ANNUAL-25-Directorion.pdf

### The bank's own three lines of defence for cyber (ESG Report 2025)

"כדי להבטיח את אפקטיביות ניהול סיכוני הסייבר בבנק, נעשה שימוש בשלושה קווי הגנה:
◆ **קו הגנה ראשון** – חטיבת הטכנולוגיה והמחשוב ומערך אבטחת המידע והגנת הסייבר.
◆ **קו הגנה שני** – החטיבה לניהול סיכונים ויחידת ניהול סיכוני סייבר…
◆ **קו הגנה שלישי** – יחידה ארגונית ייעודית בביקורת הפנימית…"

The Directors' Report adds what the second line *does* to the first: "**היחידה לניהול סיכוני סייבר
בחטיבה לניהול סיכונים** עוסקת בקביעת מדדים ומתודולוגיות להערכת בשלות ההגנה, ניתוח משמעויות עסקיות
לתרחישי סייבר, **אתגור מערך ההגנה**…" — i.e. a dedicated Cyber Risk Management Unit inside the Risk
Management Division whose job includes **challenging** the cyber-defence array. A vendor review can
therefore be approved by the first line and then re-opened by the second.

The bank also describes a general three-circle control model (Directors' Report §3.1.1): business
units and in-division control units; the independent control units in the Risk Management Division
plus accounting and legal counsel; internal audit.

### Named executives (as at retrieval, 7 Sep 2026)

Bank management page https://www.bankhapoalim.co.il/he/about/bank-management and the 2025
Corporate Governance annex
https://www.bankhapoalim.co.il/sites/default/files/media/DohotKaspiem/ANNUAL-25-Taagidi.pdf :

| Person | Role |
|---|---|
| ידין ענתבי / Yadin Antebi | CEO since 15 Aug 2024 |
| **ארז רחמיל / Erez Rachmil** | **משנה למנכ"ל, ממונה על חטיבת הטכנולוגיה והמחשוב** — Deputy CEO, Technology & Computing Division (the CISO's boss). In post since 19 Mar 2025, replacing אתי בן זאב; previously CTO at Playtika |
| **מירב בן שושן כהן / Merav Ben Shushan Cohen** | **משנה למנכ"ל, מנהלת הסיכונים הראשית (CRO)**, Risk Management Division |
| רם גב / Ram Gev | Deputy CEO, CFO — **the Finance Division also owns אגף הלוגיסטיקה** (see facilities below) |
| מור פינגרר / Mor Fingerer | Deputy CEO, Chief Legal Counsel |
| ד"ר אמיר בכר / Dr. Amir Bachar | Chief Internal Auditor |

Directors' Report §3.1.1 names the risk owners explicitly: "**הסיכון הטכנולוגי, ובכללו סיכון
הסייבר, מנוהל על-ידי מר א. רחמיל, מנהל חטיבת הטכנולוגיה והמחשוב**"; "**מנהלת הסיכונים הראשית (CRO)
… הינה הגברת מ. בן שושן כהן**."
The 2025 Periodic Report (Reg. 26a) says of Rachmil: "בעל ניסיון, מומחיות ומיומנות באבטחת מידע
וסייבר מתוקף תפקידו כממונה על חטיבת טכנולוגיה ומחשוב בבנק, **הכוללת גם את תחום הסייבר**."
https://www.bankhapoalim.co.il/sites/default/files/media/DohotKaspiem/ANNUAL-25-Tkufati.pdf

**Last bank-published name for the CISO seat itself:** Oded Beltman / **עודד בלטמן**, appointed
9 Aug 2020 — "הנהלת בנק הפועלים אישרה את מינויו של עודד בלטמן למנהל הגנת הסייבר ואבטחת המידע של בנק
הפועלים (CISO). **בלטמן מצטרף לצוות הניהולי של חטיבת הטכנולוגיה והמחשוב**, ויחליף את **אליק עציון**
שסיים את תפקידו בסוף חודש יולי." Prior roles per the release: head of infosec and cyber at Israel
Aerospace Industries; CISO and CIO at ClickSoftware; BISO at Salesforce. The release quoted
**אתי בן זאב**, then Deputy CEO for Technology and Computing.
Original URL now dead; archived copy:
https://web.archive.org/web/20230921042626/https://www.bankhapoalim.co.il/he/about/press-releases/news-09-08-20
→ **NOT FOUND: the name of the current (2026) CISO.** The CISO is not listed among the bank's
senior officers ("נושאי משרה בכירה", Reg. 26a) in the 2025 periodic report, so no filing names them.
**Do not assume Beltman is still in post.**

### The supply-chain security seat specifically

A branded/sponsored TheMarker banking-sector feature of 27 Mar 2025 quotes two Bank Hapoalim staff
with exact Hebrew titles: **ירדן לוי — "מנהלת מדור שרשרת אספקה, אבטחת מידע"** (Head of Supply-Chain
Section, Information Security) and **דלית כספי-שכנר — "מובילת אסטרטגיית הגנת הסייבר"** (Cyber
Defence Strategy Lead).
https://www.themarker.com/labels/cyber25/2025-03-27/ty-article-labels/00000195-d6ab-d1f1-a7d5-f6efc9a90000
**This is branded content, not a bankhapoalim.co.il document — treat as second-tier.** But note the
implication: at Hapoalim, **vendor security vetting lives inside Information Security, not inside
Procurement**, and is staffed as its own section (מדור).

### Board committees that see this

From the 2025 Periodic Report (Reg. 26) and the ESG report:

- **הוועדה לטכנולוגיית מידע וחדשנות טכנולוגית** — IT and Technological Innovation Committee.
  Chaired by **נעם הנגבי** (also Board Chairman since 18 Feb 2025) until 1 Mar 2026, then
  **אודליה לבנון**. The ESG report calls it "**הוועדה לטכנולוגיה, חדשנות ואבטחת מידע של
  הדירקטוריון**" and says: "תחומי אבטחת המידע והסייבר נידונים במסגרת הוועדה… וכן בוועדה לניהול
  סיכונים. **הוועדות מפקחות על ניהול התחום והטמעתו בפעילות הבנק, ומקיימות אחת לחצי שנה בקרה על
  העמידה ביעדי תוכנית העבודה השנתית.**" (half-yearly review of work-plan targets).
- **הוועדה לניהול ובקרת סיכונים** — Risk Management and Control Committee, chaired by
  **דוד צביליחובסקי**.
- Directors with declared cyber/IT expertise (Reg. 26 verbatim): **נעם הנגבי** — ex-CIO of Bank
  Discount and of Maccabi Healthcare, with experience "בקביעת מדיניות, תכניות עבודה, **ברכש
  פתרונות**, בביצוע סקרים והטמעת הפתרונות לממצאים"; **אודליה לבנון** — "בעלת ניסיון בניהול מערך
  אבטחת מידע סייבר וענן", ex-CEO of מחב"א; **דוד צביליחובסקי** — "בעל מומחיות בתחומי אבטחת המידע
  והסייבר."
  → The board layer at this bank has personally *bought* security products before. That cuts both
  ways for a vendor: fewer naive questions, higher expectations.

### The role the bank hires for, in its own posting text

Bank Hapoalim's own branded job board, `poalim.hoop.co.il` (retrieved 7 Sep 2026), open req
**Cyber Security Architect**, Tel Aviv, full time:

> "**צוות ארכיטקט אבטחת מידע בבנק הפועלים** מורכב מאנשי מקצוע מומחי תוכן ובעלי חזון להשפיע על
> תהליכים ומחזור חיים של פרויקטים ומערכות בהיבטי אבטחת המידע. **הצוות פועל לתכנון ועיצוב אבטחת
> המידע במערכות בהתאם למדיניות הבנק, רגולציות ניהול בנקאי תקין, חוקים, ותפיסות אבטחת מידע שונות.**"
> Certifications: "**CISSP, C|CISO, CISM, CISA, CRISC** – יתרון"; "**קורס CISO ממוסד מוכר** – יתרון".

https://poalim.hoop.co.il/job-category/cyber/ · https://poalim.hoop.co.il/job-listings/

The bank's own role taxonomy on that board, **Cyber** category: CISO · Cyber Researcher ·
**Cyber Security Architect** · Cyber Security Engineer · Cyber Security Implementation ·
**Cyber Security Lead** · Cyber Security Support Technician · Ethical Hacker · Fraud Analyst ·
Penetration Testing · **SOC Analyst**. **Compliance & Risk Management** category:
**Compliance & IT Risk Management Professional** · Compliance Officer.

→ The person who will actually read a Pulse architecture document is most likely a **Cyber Security
Architect** or **Cyber Security Lead** in the CISO's array, working to "מדיניות הבנק, **רגולציות
ניהול בנקאי תקין**, חוקים".

**NOT FOUND:** posting text for `ראש תחום אבטחת מידע`, `מנהל סיכוני סייבר`, `בקר אבטחת מידע`, a
third-party/supplier-security req, or a GRC req. The bank's own careers pages render client-side
and returned no job text; LinkedIn and AllJobs are auth-walled.

### Titles the regulator forces a bank to have

The Supervisor of Banks does not merely permit these roles — it requires them by name,
requires their reporting line, and requires 30 days' advance notice of appointment or
departure. This is the single strongest evidence of who the gatekeeper is.

| Hebrew title (binding text) | English (BoI translation) | Source |
|---|---|---|
| מנהל הגנת הסייבר ואבטחת המידע | Chief Cyber Defense and Information Security Officer (CISO) | Directive 364 §28 |
| מנהל טכנולוגיית המידע | Chief Technology Officer (CTO) | Directive 364, Ch. B |
| הפונקציה לניהול סיכונים / מנהל הסיכונים הראשי | Risk management function / CRO | Directive 364 §35, §30 |
| הביקורת הפנימית | Internal audit | Directive 364 §38 |
| אחראי דיווחי אירועי כשל טכנולוגי / אחראי דיווח אירועי סייבר | Named officers for reporting technology-failure and cyber events to the Supervisor | Directive 366 §8 |

- **364 §28 (CISO):** "A banking corporation shall appoint a senior employee as the CISO,
  who will be **subordinate to a member of the banking corporation's management** and
  responsible for monitoring and ensuring that the banking corporation complies with the
  IS management framework… the CISO's area of operations will encompass **all the banking
  corporation's business lines**."
  https://www.boi.org.il/media/knuhlyi4/364_en.pdf (Hebrew binding text:
  https://www.boi.org.il/media/zsznzgay/364.pdf)
- **364 §28.10:** the CISO's duties expressly include "**performing due diligence of third
  parties** with respect to IS and cyber defense aspects, and **monitoring the activities of
  existing third parties** in these areas." Same source.
- **364 §29–§33:** "The CISO will be granted appropriate status and authority"; the CISO
  "will not bear any additional responsibility that might interfere with their functioning,
  and their duties and responsibilities will not create a conflict of interest for them,
  specifically with respect to their executive duties in the field of IT." (i.e. the CISO is
  deliberately *not* under the CTO's delivery pressure.)
- **364 §34:** "The banking corporation must notify the Supervisor of Banks **30 days in
  advance** of the appointment and anticipated departure of the CISO."
- **364 §30:** the CISO must establish interfaces with "technology units, business units,
  **Chief Risk Officer**, compliance function, Director of Business Continuity, legal counsel,
  training, HR, and **security**" — note *physical* security is a named interface.
- **Predecessor 361 §17 (until 18 May 2026)** used the title **מנהל הגנת הסייבר** /
  "Chief Cyber Defense Officer", required it report to "a senior executive" and be
  "officially given the authority to influence any decisions that affect the banking
  corporation's exposure to cyber risks."
  https://www.boi.org.il/media/422h2aed/361_et.pdf (HE: https://www.boi.org.il/media/sopi0wsc/361.pdf)
- **361 §22** lists the coordinating bodies a cyber officer must run interfaces with:
  "information security, **physical security**, information technology (IT) governance, IT
  operations, risk management, fraud detection, human resource, business continuity,
  customer relations management, spokesmen and legal department."

### The counterpart at the regulator (who the bank reports to)

From the Supervisor of Banks' own letter of 7 Jan 2025, distribution list and signature block:

- **Daniel Hahiashvili — Supervisor of Banks** (המפקח על הבנקים)
- **Tal Harel Matityahu — Deputy Supervisor of Banks, Head of Technology, Innovation and
  Cyber Division** (אגף טכנולוגיה וחדשנות)
- **Aya Gal-Ed — Head of the Supervisory Cyber Unit** (יחידת הסייבר הפיקוחית)
- **Liora Navon — Head of Technology in Banking Unit**
- cc'd at each bank: **Chief Technology Officer, Chief Risk Manager, Head of Cyber Defense**

https://boi.org.il/media/sm4f1ssu/202501en.pdf (EN) / https://www.boi.org.il/media/sfbbtjvt/202501.pdf (HE)

Directive 366 §10.3 tells a bank to phone incident reports to "the manager of the
Regulation and Audit Unit for Information Technology and/or the manager of the
Supervisory Cyber Unit in the Technology and Innovation Division of the Banking
Supervision Department." https://www.boi.org.il/media/vmyn15rk/366.pdf

---

## Regulatory frame

Each entry: number, Hebrew name, English name, version/date, status, what it does to a
vendor system like Pulse, URL.

### 364 — ניהול סיכוני טכנולוגיית המידע, אבטחת המידע והגנת הסייבר / "Management of IT, Information Security, and Cyber Protection Risks"

- **Version [1], 11/24.** Circular **ח-06-2799**, 18 November 2024 (י"ז בחשוון תשפ"ה).
  Circular: https://www.boi.org.il/media/0vvpnqtw/h2799.pdf
- **Effective 18 months after publication** (circular §194: "תחילת האמור בהוראה זו הוא 18
  חודשים מיום פרסומה") → **18 May 2026**. A bank could adopt earlier with 30 days' notice
  to the Supervisor (§196–197).
- **On the effective date it cancels 357, 361 and 363** (§192), plus two older supervisory
  letters on IT asset management (09LM0643, 24.8.09) and IT core processes (09LM0650, 14.9.09).
- **Contracts signed before publication:** aligned at next renewal and no later than
  3.5 years after the effective date — 5 years in total (§195).
- Directive text: EN https://www.boi.org.il/media/knuhlyi4/364_en.pdf ·
  HE (binding) https://www.boi.org.il/media/zsznzgay/364.pdf
- Directive page: https://www.boi.org.il/roles/supervisionregulation/nbt/nbt364/

**What in 364 reaches a system like Pulse:**

1. **Scope is not gated on materiality.** §5: "this Directive makes no distinction between
   information assets managed by the banking corporation itself and those managed by a third
   party. This Directive **applies to all the information assets** of a banking corporation,
   including those managed by a third party… and its application **is not a function of the
   materiality of the third party** that manages an information asset or of the operations
   performed by a third party." And: "In any case where the third party is also a 'service
   provider' as defined in Directive 359A on Outsourcing, the provisions of **this** Directive
   shall apply **in addition to** 359A."
2. **"Third Party" is defined by access, not by contract size.** §11: "**Third Party** – a
   third party that has access to a banking corporation's information asset."
3. **"Technological Infrastructure" explicitly includes environmental and physical-access
   control gear.** §11: "hardware, ancillary equipment (including imaging, peripheral, input,
   output, and storage devices required for security and surveillance), **computer-controlled
   peripheral equipment (including environmental controls, see Section 122; and physical access
   controls)**, networks and telecommunications, software, databases, firmware…"
4. **"IT" explicitly includes building and electricity resources.** §11: IT means the bank's
   "technological infrastructure or technological architecture or services… **or related
   resources (resources that are not considered technological infrastructure and are required
   for the technological infrastructure, architecture, and services, such as buildings and
   electricity)**."
5. **§122 — physical access and environmental controls** is the section Pulse lands in:
   - §122.1 location and building; "diversification of access to sources that provide essential
     services to installations, such as **power and telecommunications**, as well as fall-back
     mechanisms… (e.g., **generators, Uninterrupted Power Supply [UPS] devices**)."
   - §122.3 "Maintaining environmental conditions such as **ventilation, air conditioning** and
     fire suppressant systems (environmental controls) within predefined parameters."
   - §122.4 "Installing **detection and alert systems** that detect IS incidents where physical
     and environmental controls have failed. Examples of controls are **sensors/alarms for
     volume, temperature, water, humidity, smoke, and service availability (e.g., power outages,
     telecommunication issues)**."
     (HE §122.4: "גלאים וחיישנים של נפח, טמפרטורה, מים, לחות, עשן, זמינות שירותים (כגון: הפסקת
     חשמל ובעיות בתקשורת)")
   → In 364's own words, HVAC/UPS/electrical/environment monitoring is an **information
   security control**, and it must be "defined, documented, and implemented… **including those
   managed by third parties**."
6. **§58.1.7** repeats that the technological-infrastructure policy — "whether managed by the
   banking corporation **or by a third party**" — must cover "physical access controls and
   environmental controls. See Section 122."
7. **§109–110 — third-party controls review.** "If the information assets are managed by a
   third party, the banking corporation **must review whether the IS controls in place, or
   planned for implementation by the third party**… are consistent with common industry
   controls, accepted IS controls within the banking corporation itself, and the nature of the
   involved information assets. Any gap that is identified should be addressed according to the
   risk assessment." §110 extends this to the third party's **own** sub-suppliers.
8. **§116–119 — identity and access.** §116.1: "**personal means of identification and
   authentication for each party that has access to an information asset as a precondition of
   granting access**"; §116.2 requires compensating controls where personal identification is
   technically impossible; §116.3 access only where "a clear business need exists and only for
   as long as such need exists." §117: access decisions must weigh "the user's business role,
   physical location, **remote access**, time and duration of access, patch and anti-malware
   status, software, operating system, device, **method of connectivity**, and criticality and
   sensitivity of the information asset." §119: **increased-strength authentication (e.g. MFA)**
   for (119.1) admin/elevated access to a critical or sensitive asset and (119.2) "**remote
   access to a critical or sensitive information asset through a public network**."
9. **§127 — encryption.** §127.3: "must encrypt the network traffic (**private or public
   networks or networks on which the banking corporation is unable to enforce its IS and cyber
   defense policy**) according to a risk assessment"; §127.4 cryptography from accepted
   international standards, reviewed periodically; §127.6 key-management lifecycle controls.
10. **§61.7 — audit trails.** §61.7.1 an audit trail "will contain information on access,
    actions, and queries of users… The information to be stored must include the **identity of
    the accessing entity, the source, the timestamp, and details about the access target**."
    §61.7.3 "Access to the audit trail **must be secured in order to prevent unauthorized
    modification or deletion**" and retained for an appropriate period. §61.7.5 on entering an
    agreement with a third party the bank must consider contracting for "a requirement to
    **transit log files** from its systems, at the banking corporation's request."
    → Pulse's tamper-evident audit log maps directly onto §61.7.1 + §61.7.3; log export maps
    onto §61.7.5.
11. **§61.8.3 — data deletion at the third party.** The contract must include "arrangements for
    deleting, after the termination of the agreement **or at the banking corporation's demand**,
    the banking corporation's data stored by the third party **or stored by parties that have
    entered into agreements with said third party**."
12. **§114.12** requires "**service provider management controls** — that ensure that these
    services meet the banking corporation's information security requirements."
13. **§128–129 — technology solutions**: firewalls, network access controls, IDS/IPS,
    anti-malware, content filtering, encryption, monitoring/log analysis; with lifecycle controls
    including "regular assessment of the technology solutions' configuration, to assess
    effectiveness and detect unauthorized modifications."
14. **§132 — emerging technologies.** Production use requires either "a generally agreed set of
    industry-accepted controls to manage the security of the technology" **or** "compensating
    controls… sufficient to reduce residual risk within the banking corporation's risk appetite
    (**e.g., segregation of networks**)." Otherwise a controlled/limited environment is required.
    → This is the clause a gatekeeper reaches for when the answer is "keep it off our network."
15. **§133 — telework**: remote access to information assets only from devices meeting the IS
    framework, including "encryption, access controls, and data leakage," and subject to training.
16. **§137–140 — testing.** §137.3 "controls related to information assets exposed to
    environments in which the banking corporation is unable to enforce its IS and cyber defense
    policy **must be tested throughout the year**." §138.1 test types: "gap analysis against
    accepted information security standards, compliance review, source code review, vulnerability
    assessments, **controlled penetration testing**, and '**red team**' tests." §139 testers must
    be "independent and not involved in the operations and the activation of the controls being
    tested." §140: where the bank relies on a third party's own control testing, it "shall assess
    whether the frequency and type of testing… are determined on the basis of the principles
    outlined in §137–138.1 and §139" and "shall assess the impact of each deficiency found on
    **its ability to continue to use the third party's services**."
17. **§146.10 — joint incident response with the third party**: periodic exercise by the third
    party of its response plans for the bank's assets; agreed roles and responsibilities in a
    multi-party incident; the third party's participation in the bank's exercises; coordination
    with the third party's BCP.
18. **§106 — what the IS/cyber policy must cover** (the checklist backbone): §106.9 "an
    overarching IS architecture… including **network segmentation**, end point controls, gateway
    design, authentication, identity management, interface controls"; §106.12 "**maintaining IS
    when entering into agreements with third parties**"; §106.13 "defining accepted use of
    information assets by employees, contractors, temporary employees, **and third parties**";
    §106.14 "IS aspects of **recruitment and vetting** of staff, contractors, and temporary
    employees"; §106.16 physical and environmental controls; §106.19 connectivity to public networks.
19. **§121 — severe but plausible scenarios** the bank must pre-empt, incl. "malicious acts by
    an attacker from within the banking corporation, with highly privileged access, who is
    **assisted by internal or external parties**."

### 361 — ניהול הגנת הסייבר / "Cyber Defense Management" — CANCELLED 18 May 2026

- Version [2], 9/21, circular **2669**, 30 September 2021. Original: circular 2457, 16 March 2015.
  EN https://www.boi.org.il/media/422h2aed/361_et.pdf · HE https://www.boi.org.il/media/sopi0wsc/361.pdf
- Applied to banking corporations and their controlled corporations under §11(a)(3a)/(3b)/(b)
  of the Banking (Licensing) Law 5741-1981 (§12).
- "**Cyber Incident**" was defined as "An event during which computer systems **and/or
  computer-embedded systems** are attacked by, or on behalf of, adversaries (external or internal
  to the banking corporation)… **this definition includes an attempt** to carry out such an attack
  even if no actual damage is caused." (§13) — "computer-embedded systems" is the phrase that
  historically pulled OT/embedded controllers into scope.
- §51–54 "Security of the Operational Environment": the bank "shall map the operational
  environment," "shall examine the entire scope of business and operational services, including:
  **suppliers**, related corporations, customers, counterparties, **technology suppliers,
  outsourcing**, other service providers… and overseas entities," and "shall define the required
  actions for ensuring, to the highest possible extent, that the relevant entities, **including
  external entities**, take the necessary measures for mitigating its exposure to cyber risks."
- §44 lists the activity segments a control assessment must cover: "**physical access**;
  administration and organization; information system lifecycle…; **remote access**; messaging and
  communication; identity and access management; **business partners and suppliers**."
- §60 names "**supply chain management and dependence on external entities**" as a
  corporate-wide cyber defense process.
- §24 named the external bodies a bank exchanges cyber information with: "regulatory entities,
  investigative and enforcement entities, **the National Cyber Bureau**, peer cyber risk management
  entities within the financial sector, risk management functions of **suppliers and
  counterparties**, and cyber-information-sharing bodies."

### 363 — ניהול סיכוני סייבר בשרשרת אספקה / "Supply Chain Cyber Risk Management" — CANCELLED 18 May 2026

- Version [2], 9/21, circular 2669, 30 Sept 2021; original circular 2560, 24 April 2018.
  HE https://www.boi.org.il/media/s0wgx0xe/363.pdf
- This is the historical **vendor checklist** and it is still the shape of most Israeli bank
  supplier security annexes in force today (contracts get 5 years to migrate to 364 — see §195
  of circular 2799).
- Defined **ספקים מהותיים / material suppliers** (§3) as external parties in the supply chain
  that are "material to its activity **and/or expose it to high potential cyber and information
  security risks**, whose materialization allows the banking corporation to be attacked or its
  activity harmed."
- **§12 — clauses the contract with a material supplier must consider:**
  - (a) **הקשחת מערכות הספק** — hardening of the supplier's systems installed on the bank's
    network to the bank's own IS and risk-management procedures;
  - (b) **העברת קבצי Log** — transfer of log files from the supplier's systems on the bank's request;
  - (c) **סקר פגיעויות ומבדקי חדירה מבוקרים** — periodic vulnerability survey and controlled
    penetration tests at the bank's demand, including the bank dictating the test scenarios;
  - (d) remediation of findings within a reasonable time;
  - (e) **בדיקת מהימנות לעובדי הספק** — background/reliability vetting of supplier employees
    connected to the service;
  - (f) **מינוי נאמן אבטחת מידע וסייבר אצל הספק** — appointment of a named information-security
    and cyber trustee at the supplier, with defined authority;
  - (g) periodic disclosure of the **list of sub-suppliers** supporting the service;
  - (h) arrangements for **deletion of the bank's data** held at the supplier at end of contract
    or on demand;
  - (i) **separation of environments** (development, production, etc.) at the supplier's premises;
  - (j) **reporting cyber incidents** occurring at the supplier **or at its sub-suppliers**.
- **§13 — 2FA:** the bank shall define the activities for which the material supplier is required
  to use strong authentication (**2FA**), "such as: **remote access to the banking corporation's
  systems, maintenance activity in the banking corporation's systems**."
- **§14 — supplier remote access controls:** "no access unless approved by [the bank]; **secure
  access from an operating environment separate from the supplier's other working environments**;
  **session time-out**; **recording and monitoring of maintenance activity**… Access to the
  banking corporation's production environment shall not be permitted unless approved by it."
- **§10–11 — periodic re-review:** at least periodically the bank maps its material suppliers,
  reviews the contract and the supplier's compliance with it, and re-assesses risk; if a material
  supplier is found non-compliant "in a way that exposes the banking corporation to significant
  cyber risks," it must be reported to management and "**management will have to consider and
  decide on continuing the engagement with the supplier**."

### 359A — מיקור חוץ / "Outsourcing"

- Version [4], 09/21. **Effective date 30 September 2020** (§35).
  EN https://boi.org.il/media/2k2bskc1/359a_en.pdf · HE https://www.boi.org.il/media/xtsdoioc/359a.pdf
- **Definition (§8) — and its carve-out, which matters a lot for Pulse:**
  "'**Outsourcing**' — The use by a banking corporation of a third party to perform, **on an
  ongoing basis, material activities included on the list of banking-corporation activities in
  Section 10 of the Banking (Licensing) Law, 5741-1981**, in its name or on its behalf.
  **Notwithstanding the foregoing, the definition of 'outsourcing' shall not include contracting
  for activities such as installation of electrical, water, and communication infrastructure,
  catering services for staff, physical security services, and employment of staff via personnel
  companies.**"
- "**Service provider**" = an entity contracted for outsourcing services, in Israel or abroad.
  "**Secondary service provider**" = the service provider's own subcontractor.
- §17 lists activities that **may not** be outsourced at all (board/senior-management duties;
  discretionary decisions on opening/closing accounts, underwriting, taking deposits).
- §20 due diligence must establish the provider has "the requisite skill and resources… the
  financial ability… **operating ability, including the existence of adequate information systems,
  adequate internal auditing, maintenance of information security including protection of records
  and privacy, staff training, and a business-continuity plan**… **insurance coverage**
  commensurate with the activity."
- §21 for a provider abroad: political/legal/regulatory assessment; the bank's ability to audit
  or receive audit reports; preservation of the Supervisor's powers; "**potential implications of
  the removal of databases to a country or several countries abroad**," including privacy and
  exposure to foreign authorities.
- §22–23 contract terms: SLA; responsibility even when a secondary provider is used; IS and
  privacy; the bank's right to receive information and **forward it to the Supervisor of Banks on
  demand**; ongoing monitoring; **audit rights or third-party audit reports**; §23(g) define
  precisely "the information and the systems to which the service provider may receive access,
  including the operations that it is allowed to carry out," a confidentiality covenant surviving
  termination, and the manner of return/destruction of data; §23(h) exit terms including
  termination "on a **demand by the Supervisor of Banks**" and ownership of data accumulated
  during the contract; §23(k) indemnification for the provider's negligence; **§23(l), which is
  one of only two mandatory-in-contract clauses: "immediate reporting to the banking corporation
  of any damage to or invasion of data of customers or of the banking corporation, and of any
  change that has a material effect on the continued delivery of service."**
- §25 risk categories to assess: compliance, **concentration**, reputation, country, operating
  ("including information-security failure, infringement of customers' privacy, and the
  eventuation of cyber risks"), legal/conduct.
- §27 the 13 materiality considerations (a)–(m), incl. "(g) the service provider is abroad or the
  banking corporation's databases are sent or are stored abroad"; "(i) the level of difficulty,
  including the costs of switching to another service provider"; "(m) the existence of a new
  product or service in the outsourced activity."
- §12 "**The Board of Directors shall approve material outsourcing contracts** and shall discuss
  them periodically."
- §29 a per-contract **business-continuity plan** for every material outsourcing contract, tested
  periodically, coordinated with the provider's own BCP.
- §33 **material** outsourcing requires prior explanation to the Supervisor; the Supervisor has
  21 days to say whether it will examine the arrangement, and if it examines, up to 90 days to
  return results "**including conditions for the approval of the activity**."

### 362 — מחשוב ענן / "Cloud Computing"

- Version [4], 06/22. HE https://www.boi.org.il/media/y3thgmut/362.pdf
- §5: the directive **does not apply to a "private cloud"** — defined (§6) as cloud infrastructure
  allocated to the exclusive use of one banking corporation, which "can be owned, managed and
  operated by the banking corporation or a third party or any combination, and can reside on or
  off the banking corporation's premises."
- §7 (hard rule): "A banking corporation **shall not store, transmit or process information that
  it defines as 'sensitive' (e.g. customer data, confidential business information) in a cloud
  outside the borders of the State of Israel**, unless it has verified that the cloud service
  provider maintains the level of protection in accordance with the EU's GDPR."
- §8: **material cloud computing** is deemed a material outsourcing activity and is subject to
  359A (except the §33 notification duty) **as well as** 362.
- §6 materiality of cloud additionally weighs: type of cloud; type of cloud service; whether the
  service holds information the bank defines as sensitive; and — importantly — "**(d) the
  information is not defined by the banking corporation as sensitive, but as a result of its
  exposure, details can be inferred that would allow the banking corporation or its customers to
  be attacked or harmed**"; and "(e) the cloud service provides information-security/cyber-defence
  means as a single layer of defence, with no similar means on the bank's own premises."
- §11 and §21: **even non-material cloud** is subject to 359A Chapter B (corporate governance,
  minus §13(c) and §16) and to 359A §24–26 (risk assessment and outsourcing-risk management plan).
- §18–19: a named person under the head of the IT division must know each cloud provider's risks
  in depth, and a named person under the CRO must know the risks of the entire cloud activity.

### 366 — דיווח על אירועי כשל טכנולוגי ואירועי סייבר / "Reporting of Technological Failure Events and Cyber Events"

- Version [3], 11/21. HE https://www.boi.org.il/media/vmyn15rk/366.pdf
- Reportable (§6): a **material technological failure event**; "an event suspected of being a
  cyber event **which is being handled at the level of the bank's Head of Cyber Defense and whose
  handling has not ended within four hours** of initial identification, **or within two hours if
  any damage is already known**"; a cyber event affecting many customers or with novel attack
  characteristics; any material data-leak event; and such events at a non-bank subsidiary with
  material technological/reputational/financial effect on the parent, group or banking system.
- §10.1: **telephone report within 2 hours** of classifying the event as reportable, followed by a
  written initial report within 8 hours. §10.2: the phone call is made "**at any hour and on any
  day**, independent of normal working hours."
- §11: a material technological failure is reported **as suspected to be a cyber event** until
  proven otherwise.
- §7–9: the bank appoints a **management member** accountable for this directive and named
  reporting officers, whose details are filed with the Technology and Innovation Division.
- → Practical consequence for a vendor: an unexplained outage or anomaly in a vendor-run system
  that touches the bank starts a **2-hour clock** on the bank's side. The gatekeeper will want a
  contractual notification SLA tighter than that.

### 357 — ניהול טכנולוגיית המידע / "Information Technology Management" — CANCELLED 18 May 2026

- Superseded by 364 (circular 2799 §192). Historically it carried the IT-management framework and
  its Chapter F (§17–18) plus §30(a)(3) on outsourcing were themselves already repealed by 359A
  §40(b) on 30 Sept 2020. Directive index (v.39, 09/21):
  https://www.boi.org.il/media/020imygk/100a%D7%9E%D7%95%D7%A0%D7%92%D7%A9.pdf
- **Note for anyone reading old bank paperwork:** vendor security annexes drafted 2018–2025 cite
  357/361/363 by number. Those numbers are dead as of 18 May 2026 but the clauses live on until
  the contract is renewed (circular 2799 §195).

### Adjacent directives that 364 hangs off

Named in 364 §9 and 361 §8: **310** ניהול סיכונים / Risk Management; **350** ניהול סיכונים תפעוליים
/ Operational Risk Management; **355** ניהול המשכיות עסקית / Business Continuity Management; **367**
בנקאות בתקשורת / E-Banking; **307** internal audit; **312** business with related persons.
Full index: https://www.boi.org.il/media/020imygk/100a%D7%9E%D7%95%D7%A0%D7%92%D7%A9.pdf

### National-level: INCD supply-chain methodology and the 2025 banking-supplier certification

- **Government Resolution 2443**, "קידום אסדרה לאומית והובלה ממשלתית בהגנת הסייבר", 15 Feb 2015 —
  the normative basis for the INCD to build cross-sector cyber mechanisms.
  https://www.gov.il/BlobFolder/news/govdecisions/he/2443.pdf ·
  https://www.gov.il/he/departments/policies/2015_des2443
- **INCD supply-chain methodology** — "שרשרת אספקה בסייבר – תיאור המתודולוגיה של מערך הסייבר
  הלאומי", document dated 11 March 2024:
  https://www.gov.il/BlobFolder/news/querysupply/he/supply_chain_11_03_2024.pdf
  - Controls questionnaire **v1.4**, delivered through the INCD's **מערכת יוב"ל** GRC portal
    (https://grc.cyber.gov.il/) or as an Excel workbook.
  - **Three risk levels** chosen by the *customer* (or mandated by the customer's regulator):
    level 1 basic = **19 controls**; level 2 significant = **57 controls**; level 3 critical =
    **63 controls** (cross-cutting requirements).
    - Level 1: "a supplier that does not hold the organisation's information and has no access to
      the organisation's information or infrastructure, and a supplier that holds the
      organisation's information but whose publication or corruption would cause the organisation
      no damage."
    - Levels 2/3: "a supplier that holds the organisation's information **or has access to the
      organisation's information or infrastructure**, whose compromise could cause material damage
      to the organisation."
  - **Add-on modules by what the supplier does** — and the list is almost a description of Pulse:
    **אבטחת OT (OT security)**, אחסון אתרים (web hosting), **גישה מרחוק (remote access)**, פיתוח
    תוכנה (software development), **מערכת עננית (cloud system)**. The "אבטחת OT" module was
    **added in questionnaire v1.4** (change log, p. 9).
  - **Two certification tracks:** **A ("platinum")** = answer the methodology with an
    INCD-accredited supplier auditor (בודק ספקים מוסמך) **plus** third-party certification by an
    accredited body — currently **מכון התקנים הישראלי (SII/מת"י)** and **המכון לבקרה ואיכות
    (IQC)**; **B ("gold")** = **self-declaration signed by an authorised signatory (typically the
    CEO/VP)** that the supplier meets the methodology. Both tracks answer the *same* controls;
    they differ only in how compliance is evidenced.
  - Auditor training is run by three colleges accredited by the INCD: Technion (Sarona, Tel Aviv),
    the Standards Institution of Israel's college, and INT college.
  - Certified suppliers are published in a **public approved-supplier register** on the INCD site:
    https://www.gov.il/he/departments/guides/supply_chain_guide?chapterIndex=4
  - The document notes the INCD "recommends to regulators that they anchor the methodology as part
    of their cyber-defence requirements," and that the Ministry of Transport already requires it of
    critical suppliers.
  - Explicit accommodation for foreign suppliers: "regarding international suppliers, for whom it
    is not realistic at this stage to demand compliance with an Israeli third-party audit, one can
    aim for them to meet certification track B (self-declaration)."
- **2025 banking-supplier standard mark.** A certification mark for **suppliers of banks and
  credit-card companies**, led by the INCD with the Ministry of Finance and representatives of the
  banking system and credit-card companies, built on the INCD national supply-chain standard and
  adapted to the banking sector: suppliers meeting the requirements (a professional questionnaire
  plus checks by accredited bodies) receive a **national certificate valid for two years**.
  Announcement page: https://www.gov.il/he/departments/news/newstandard ; unit page:
  https://www.gov.il/he/departments/general/cyber_series_unit ("היחידה להסדרת סייבר ורציפות בשרשרת
  האספקה הפיננסית"). **Caveat:** both gov.il pages returned HTTP 403 to automated fetching from
  this session; content above is from search-engine extracts of those gov.il pages plus the
  primary INCD methodology PDF. **The exact publication date and formal name of the banking mark
  should be re-verified by opening those two gov.il URLs in a browser.**
- **Sectoral bodies a bank's cyber officer works with**, per the Bank of Israel's own press
  release on the 13 Nov 2025 system-wide exercise: **מערך הסייבר הלאומי** (INCD) and **המרכז
  לרציפות פיננסית במשרד האוצר** (the Financial Continuity Center at the Ministry of Finance).
  364 §28.14 names the same two: "the National Cyber Directorate, **the Cyber and Finance
  Continuity Center at the Ministry of Finance**, corresponding IS risk management functions in
  the financial sector, and third parties' risk management functions."
  https://boi.org.il/publications/pressreleases/16-11-25/

### What does NOT apply: the critical-infrastructure regime

**Commercial banks are not designated "guided bodies" under the Regulation of Security in Public
Bodies Law, 5758-1998** (חוק להסדרת הביטחון בגופים ציבוריים, תשנ"ח-1998). Reading the consolidated
text of the law's appendices: the Second Appendix lists Bank of **Israel**, IEC, Bezeq, Mekorot,
Israel Post, refineries, etc.; the Fourth Appendix (bodies guided on **critical computerised
systems**, מערכות ממוחשבות חיוניות) lists Bezeq, Med Nautilus, Pelephone, Cellcom, Partner, 012,
013, Bezeq International, HOT, Mirs, Net4PHI; the Fifth Appendix lists the Ministry of Finance,
the Population Authority, the Biometric Database Authority, the government ICT authority, **Bank
of Israel**, refineries, IEC, EAPC, MDA, Mekorot, INGL, Israel Railways, IAA, oil infrastructure,
**the Tel Aviv Stock Exchange**, Haifa Chemicals, ICL Fertilizers, gas licence holders. **No
commercial bank, and specifically not Bank Hapoalim, appears in any appendix** (searched the full
consolidated text for "הפועלים" / "תאגיד בנקאי" — no hits).
Consolidated text: https://m.knesset.gov.il/Activity/committees/ForeignAffairs/LegislationDocs/sedef7.pdf
· https://www.nevo.co.il/law_html/law00/71736.htm

→ Consequence: Hapoalim's gatekeeper is **not** answering to the Shin Bet or the INCD as a
regulator. His regulator is the **Supervisor of Banks**. INCD is an advisory/standard-setting and
information-sharing partner (361 §24; 364 §28.14), and the source of the supplier certification
mark, not the enforcement authority over him.

---

## Bank-internal policy signals (supplier requirements, codes, tenders)

### Procurement is a single, exclusive, ERP-enforced channel

From the bank's published code of values and ethics, **"קוד ערכים ואתיקה – הדרך בה אנו פועלים"**,
credited "תכנון ואסטרטגיה – אגף משאבי אנוש, **ינואר 2019**", supplier section (pp. 38–39):

> "**התקשרות – הרכש התאגידי הינו הגורם המוסמך והבלעדי בבנק לניהול הקשר עם הספק, לרבות ניהול מו"מ,
> סיכום תנאי ההתקשרות, הוצאת הזמנת עבודה וכיו"ב. עלינו לערב את מרכזי הרכש מבעוד מועד, טרם ההתקשרות
> עם הספק.**"

> "**אבטחת המידע ושמירה על סודיות** – אנחנו מחויבים להימנע משימוש במידע אליו נחשפנו במסגרת ההתקשרות
> ו/או העבודה מול הספק, לכל מטרה שאינה קשורה לקבלת השירות או המוצר…"

> "**מערכת ההתקשרות מול ספקים מתבססת על מחיר, איכות, זמינות, אמינות, תנאים ושירות.**"

https://www.bankhapoalim.co.il/sites/default/files/media/PDFS/%D7%A7%D7%95%D7%93%20%D7%90%D7%AA%D7%99.pdf

ESG Report 2025 on the machinery and scale:

> "**הרכש בבנק מנוהל על ידי אגף הרכש התאגידי**, המהווה גורם אינטגרטיבי שמתכלל את הממשקים המרכיבים
> את שרשרת האספקה של הבנק… **תהליך הרכש מבוצע באופן מוגדר, אחיד וסדור באמצעות שימוש במערכת (ERP)**…
> **הפרדת סמכויות בשלבים קריטיים בתהליך הרכש (כגון הגדרת הביקוש, תהליך המיקור, ניהול המו"מ ובחירת
> הספק, אישור ביצוע או קבלת הטובין ותשלום לספק, הגדרת הרשאות לאישורים ותיעוד המידע וההחלטות
> שהתקבלו בכל אחד מהשלבים)**."

> "בשנת 2025 ביצענו התקשרויות עם **כ-2,400 ספקים** מתוך המאגר."
> "**כ-95% מהיקף הרכש** של הבנק בשנת 2025 הוא מספקים הממוקמים ומעסיקים עובדים בישראל."

Named spend categories include "פרויקטים, רכש ותחזוקה של **טכנולוגיה, תשתיות ותקשורת**", "כוח אדם,
שירותים מקצועיים וייעוץ", and "**בינוי, נדל"ן ואחזקת מבנים ונכסים**" — a PdM/BMS engagement
straddles the first and the third, which means two different internal sponsors.
(The percentage split per category is present in the PDF but the multi-column layout garbles the
pairing on extraction — **treat the categories as reliable and the numbers as unverified**.)

### What a supplier is made to sign or answer

- **כתב התחייבות להתנהלות אחראית** (responsible-conduct undertaking) — ESG 2025: "כחלק מהסכם
  ההתקשרות, **אנו מחתימים ספקים על כתב התחייבות להתנהלות אחראית**", covering fair employment, equal
  opportunity, environment, health and safety, and anti-corruption/bribery.
- **שאלון הערכת ESG** — ESG 2025: "**בשנת 2022 גיבשנו שאלון שנועד לאפשר לנו להעריך את מידת היישום
  של היבטי ESG אצל הספקים**… **תשובות הספק משוקללות לכדי ציון הערכת ESG, המשולב בתהליך קבלת ההחלטות
  בבנק בעת התקשרות עם ספק חדש או בחידוש התקשרות עם ספק קיים, בכפוף לסף המהותיות של היקף ההתקשרות
  ולסוג ההתקשרות. בשנת 2025 התקיימו הערכות ESG לעשרות ספקים.**"
- **קוד אתי לספקים** — referenced as an existing artefact in the ESG stakeholder table ("תקשור ערכי
  ה-ESG של הבנק לספקי הבנק באמצעות ״קוד אתי לספקים״ ◆ **כנסי ספקים** ◆ שילוב שאלוני ESG בתהליכי
  התקשרות עם ספקים"). **NOT FOUND: the supplier code document itself is not published.**
- **נספח הבטיחות** for on-site contractors — ESG 2025: "**נהלים אלו חלים על קבלני חוץ בבנק, המבצעים
  מגוון עבודות, בהן בינוי, שיפוץ, ניקיון וכד', משלב ההתקשרות עמם ועד שלבי ביצוע העבודה. במהלך
  העבודה, הקבלן ימנה מטעמו אחראי אשר יפקח על ביצוע העבודה… נדרש הקבלן להתחייב לנספח הבטיחות המפרט
  את דרישות הבטיחות והגהות… הפרה של הוראות הבטיחות מצד הקבלן תגרור הליכי משמעת והטלת סנקציות.**"
  Plus "**גיבוש תוכנית בטיחות לביצוע העבודות על ידי מהנדס בטיחות, אישור הרשות לכבאות והצלה, פיקוח
  קב"ט אזורי, וכן אחת לשנה נערך יום עיון לספקים בנושא ביטחון ובטיחות בכתלי הבנק.**"

### The bank's own statement of what it does to third parties (the single most useful passage)

ESG Report 2025, cyber-defence controls list:

> "**◆ בקרות על שרשרת האספקה – מעת לעת ובהתאם לצורך, מבצע הבנק ביקורת אבטחת מידע בקרב צדדים
> שלישיים לרבות ספקים וקבלני משנה, בהתאם לדרישותיו בנושאי חובת שמירת סודיות ואבטחת מידע ותוך
> התייחסות גם לעמידה בחוק הגנת הפרטיות. ביקורת זו כוללת בקרות טכנולוגיות על התשתיות, מבדקי חוסן,
> סקר סיכונים, בקרות על תהליכים ארגוניים ועל קיום נוהלי עבודה, הדרכות והכשרות, בקרות אבטחה פיזית
> ומבדקי חדירה. בחלק מהמקרים הצד השלישי מחויב חוזית לבקרות אבטחת מידע מטעמו. היקף הבקרות נקבע עפ"י
> רמת הסיכון הפוטנציאלי של הצד השלישי.**"

EN: the bank runs information-security audits **on third parties including subcontractors** —
technical infrastructure controls, resilience tests, a risk survey, controls on organisational
processes and adherence to procedures, training checks, **physical security controls and
penetration tests**; sometimes the third party is contractually obliged to run its own controls;
**scope is set by the third party's potential risk level**.
Awareness programmes explicitly extend to suppliers ("ננקטים צעדים לקידום המודעות בקרב לקוחות
**וספקי הבנק**").

### The bank's own regulatory stack and its 364 migration

Directors' Report 2025 §3.5.3:

> "בתחום הסייבר מתנהלת פעילות כנדרש בהוראות בנק ישראל ובכללן **הוראת ניהול בנקאי תקין 361 בנושא
> ניהול הגנת הסייבר, הוראת ניהול בנקאי תקין 363 בנושא שרשרת אספקה**, חוק הגנת הפרטיות… **הבנק נערך
> ליישום הוראת ניהול בנקאי תקין 364 שצפויה להחליף ממאי 2026 את הוראות 363 ו-361 בהיבטי הסייבר.**"

And on the threat picture: "התקיפות מכוונות כנגד גורמי ממשל והסקטור הפיננסי בניסיון לפגיעה במוניטין
**וכן כנגד שרשרת האספקה (תקיפת ארגון באמצעות ספק/מוצר בשימושו)**."

§3.5.2 confirms the bank has dedicated policy documents on "**מיקור חוץ, מחשוב ענן, כללים למימוש
טכנולוגיות חדשות**" and dedicated units under the division including "**מערך אבטחת מידע והגנת
הסייבר**, ניהול תהליכי SM (Service Management) **ומחלקת ניהול סיכוני IT**."

Cloud (§3.5.4): "הבנק פועל בהתאם להוראת ניהול בנקאי תקין 362. הבנק ממשיך ליישם מחשוב ענן בתחומים
מסוימים ובוחן שימושים נוספים", and the risk assessment now scores "**בשלות סביבת הענן (Cloud
Landing Zone)** בהתאם לסטנדרטים בינלאומיים." The Corporate Governance annex lists a "**תכנית ענן
ציבורי**" as a main project.

Outsourcing today (Corporate Governance annex, "ספקים"): "הבנק ביצע התקשרות עם ספקים למתן שירותי
מיקור חוץ, **בשלב זה בעיקר בתחום הפיתוח, המבדקים ושירותי התמיכה.**" Disclosed vendor concentration:
dependence on **IBM Israel** for mainframe infrastructure and maintenance.

### Certifications the bank itself holds (and therefore recognises)

- **ISO 27001 and ISO 27032** — ESG 2025: "הבנק מוסמך בתקני אבטחת מידע ISO 27001 ו-ISO 27032 עבור
  כלל תשתיות טכנולוגיית המידע שברשותו, **ומתקף בכל שנה את עמידתו בתקנים אלה על ידי סוקר חיצוני
  מוסמך בלתי תלוי.**"
- **ISO 22301** business continuity — Directors' Report §3.5.5.
- **ISO 50001** energy management (since 2024) and **ISO 14001** environment (recertified end-2024,
  valid to 2028) — ESG 2025. Safety management is based on **OHSAS 18001**.

### The facilities gate — a second, separate approver for anything physically installed

ESG Report 2025:

> "**מחלקת בטיחות וביטחון באגף הלוגיסטיקה של בנק הפועלים, שבאחריות הממונה על החטיבה הפיננסית,
> מובילה מקצועית את תחום הבטיחות בבנק.**"

i.e. the **Safety and Security Department sits in the Logistics Division (אגף הלוגיסטיקה), under
the head of the Finance Division (the CFO)** — a different reporting chain from the CISO entirely.

> "**ועדת בטיחות בראשות מנהל אגף הלוגיסטיקה, מתכנסת אחת לרבעון**… בוועדה חברים, בין היתר, **מנהל
> מחלקת הבינוי, מנהל מחלקת ביטחון ובטיחות בבנק, נציגת החטיבה הקמעונאית, מהנדס הבטיחות של הבנק,
> מנהל יחידת התחבורה, נציג המשכיות עסקית**, לצד נציגים מטעם עובדי ועובדות הבנק, הביקורת הפנימית."

Also: "**מוקד הביטחון של הבנק מנטר בשוטף את מערכות הביטחון ובטיחות** ומפעיל בהתאם לצורך את הגורמים
הרלוונטיים… כגון משטרה, מכבי אש, מד"א, מערכי אבטחה" — a 24/7 security control centre already
watching security and safety systems.

Functions to name in a Pulse deal: **מנהל אגף הלוגיסטיקה**, **מנהל מחלקת הבינוי** (Construction
Dept), **מנהל מחלקת ביטחון ובטיחות**, **מהנדס הבטיחות של הבנק**, **קב"ט אזורי** (regional security
officer, who supervises contractor works on site).
**NOT FOUND:** named individuals for any of these; no published "מערך הנדסה ותחזוקה" unit.

### There is already a building-control estate and an incumbent doing energy monitoring

ESG Report 2025, environment chapter:

> "**הבנק מפעיל מערכות שליטה ובקרה ממוחשבות, המנהלות את צריכת האנרגיה בבנק, מסייעות לצמצום הפעלת
> מיזוג אוויר ותאורה ומתריעות על תקלות משמעותיות. מערכות אלו מותקנות בסניפים ובחלק ממבני הנהלה
> ראשית**… **התממשקות מלאה בין חדרי הבקרה המרכזיים לבין הסניפים והמבנים. מפעם לפעם, מתבצעת בדיקה
> יזומה למערכות הבקרה**… במקביל, **הבנק נעזר בחברה המבצעת בקרה חודשית על צריכות האנרגיה**. הבנק
> מגיש **סקר אנרגיה למשרד העבודה אחת ל-4.5 שנים** על פי חוק. סקר אחרון הוגש בשנת 2022…"

> "אנו מתקינים **צ'ילרים חדשים עם COP גבוה יותר ומערכות מיזוג עם ספיקת מדחס משתנה (VRF)**, החוסכים
> כ-20% מעלויות האנרגיה **והתחזוקה**… **בשנת 2025 הותקנו 3 מערכות מיזוג חדשות מסוג VRF. בנוסף,
> במרבית אתרי הבנק מותקנים COOL MASTER המבצעים בקרה אוטומטית של הטמפרטורה**… הבנק משתמש **בחמישה
> סוגים עיקריים של מערכות מיזוג: מזגנים מפוצלים, מערכות מרכזיות מפוצלות לתפוקות שונות, מערכות VRF,
> וצ'ילרים מקוררי מים ואוויר.** המערכות הישנות… עובדות על בסיס גז R410."

Also: "בשנת 2019 עדכנו את **מפרטי הרכש** של הבנק עבור שיפוץ מבנים קיימים והקמה של בנייני [הבנק]" —
there are existing **procurement specifications** for building works that a sensor system would be
measured against.

→ Direct consequence for the security gatekeeper's questions: there are **already central control
rooms fully interfaced to branches and buildings**, and **an external company already performing
monthly energy monitoring**. Pulse is not the first outside party looking at this data, which both
lowers the novelty objection and raises the "why do you need a second channel?" objection.

### Poalim Center / HQ

- Directors' Report 2025 targets: "**במהלך שנת 2027 הבנק עתיד לעבור לבניין 'פועלים סנטר' בתל-אביב
  בו ירוכזו כלל עובדי מטה הבנק**… הנחה ראשונית שהרווח לפני מס ממכירתם [של הנכסים שיתפנו] יהיה בטווח
  של 800-900 מיליון ש"ח."
- Corporate Governance annex §6.2: purchase agreement signed **21 June 2021** with **ויתניה בע"מ**
  and **נכסי ד.מ.ר. (1995) בע"מ** for a Tel Aviv tower "**ברמת מעטפת, לפני עבודות גמר והתאמה לצרכי
  הבנק**" of ~60,000 m² plus service/technical areas and 1,100+ parking spaces, for ~₪970M; an
  option on ~6,000 m² more exercised Oct 2022 for ~₪80M; and "**בשנים 2024-2025 התקשר הבנק עם מספר
  ספקים לביצוע עבודות הגמר בבניין המטה המרכזי… בעלות כוללת של כ-420 מיליון ש"ח**."
  Move "**מתוכנן במהלך שנת 2027**."
- Total floor space 246,000 m² at 31 Dec 2025 (168k owned / 78k leased); branch space 78,201 m².
  Registered HQ address in filings: **63 יהודה הלוי, תל אביב**.
- **NOT FOUND:** any published Poalim Center facilities, BMS or M&E specification.

→ For the persona: the HQ building is a **board-visible programme with ₪800–900M of asset-sale
profit attached**, bought shell-and-core and fitted out 2024–2025 by multiple contractors, with
occupancy in 2027. A sensor system proposed into it lands inside a live construction programme,
not a settled estate.

---

## Evaluation checklist this person applies to an external system

Every line below is a requirement or an explicit consideration in a cited primary source. No
item is inferred from vendor blogs or generic "security questionnaire" literature. Items are
grouped the way the directives group them, because that is the order a bank's own supplier
security annex tends to follow.

### A. Classification — before anything else

1. **Is this an "information asset" of the bank, and how critical / sensitive is it?**
   364 §43.2–43.3: the bank must maintain "updated mapping of **all its information assets
   including those managed by third parties**," including "identification and documentation of
   the interrelations among the information assets," and classify each by **criticality**
   (impact of loss of availability) and **sensitivity** (impact of loss of confidentiality or
   integrity). Everything downstream scales off this classification. §43.4: re-classification
   when things change. https://www.boi.org.il/media/knuhlyi4/364_en.pdf
2. **Does the third party have access to a bank information asset?** If yes it is a "**Third
   Party**" under 364 §11 and the whole directive applies — 364 §5, "**its application is not a
   function of the materiality of the third party**."
3. **Is it also "outsourcing" under 359A?** i.e. is the vendor performing, on an ongoing basis,
   a *material activity from the Banking (Licensing) Law s.10 list* in the bank's name? See the
   §8 carve-out quoted above. If yes, add: board approval of the contract (359A §12), a
   dedicated BCP (§29), the §33 prior notification to the Supervisor, and the §17 prohibited-
   activity check.
4. **Is it "cloud", and is it "material cloud"?** 362 §6/§8. If material → 359A applies as well
   (minus §33). If it holds bank-defined sensitive data outside Israel → 362 §7's GDPR-level
   verification. Note 362 §6(d): even non-sensitive data counts if "**as a result of its
   exposure, details can be inferred that would allow the banking corporation or its customers
   to be attacked or harmed**."

### B. Due diligence on the vendor as a company

5. **Pre-contract IS adequacy assessment** — 364 §102.1: "assess the adequacy of that party's
   IS, including… the sufficiency of its **resources, skills, and controls**… according to the
   potential consequences of an IS incident affecting the information assets to which the third
   party has access. **Any capability gaps identified should be addressed in a timely manner.**"
6. **Sub-suppliers (fourth parties)** — 364 §102.2 (inspect the sub-supplier's IS capability),
   §110 (the bank's right to review controls at entities the third party uses), 363 §12(g)
   (periodic disclosure of the sub-supplier list), 359A §23(b) (provider stays liable even when
   using a secondary provider).
7. **Certifications are not taken at face value** — 364 §102.3: a bank "that relies on
   certifications, attestations, and assurance of the third party's IS capability that is
   provided by it, **must ensure their scope, quality and independence**, and take steps to
   address any limitations identified."
   → In practice this is where the INCD supply-chain certification (track A vs B, risk level
   1/2/3, plus the **OT security** and **remote access** modules) enters, and where a track-B
   self-declaration is treated as weaker evidence than a track-A audited file.
   https://www.gov.il/BlobFolder/news/querysupply/he/supply_chain_11_03_2024.pdf
8. **Vendor's own controls benchmarked against the bank's** — 364 §109: review whether the third
   party's controls "are consistent with **common industry controls, accepted IS controls within
   the banking corporation itself**, and the nature of the involved information assets."
9. **Software supply chain and build quality** — 364 §76: "evaluate the robustness of the third
   party's **software development and its QA practices**"; §77: off-the-shelf/open-source
   components that don't meet the bank's IS framework require documented risk assessment and
   **compensating controls before deployment**; §78: assess the need for a **source-code escrow**
   agreement and define alternatives if escrow isn't possible.
10. **Financial capacity, insurance, BCP, staff training, internal audit** — 359A §20(b)–(d).
11. **Personnel vetting** — 363 §12(e) reliability/background checks (**בדיקת מהימנות**) for the
    supplier's employees connected to the service; 364 §106.14 "IS aspects of recruitment and
    vetting of staff, contractors, and temporary employees"; 364 §62 (2021 predecessor 361 §62)
    recruitment/clearance/mobility controls covering suppliers.
12. **A named security owner at the vendor** — 363 §12(f) "appointment of an information security
    and cyber trustee (**נאמן אבטחת מידע וסייבר**) at the material supplier and definition of his
    authority and duties."

### C. Architecture and access

13. **Network segmentation / segregation as the primary compensating control** — 364 §132.1.2
    names "segregation of networks" as the example of compensating controls that make an
    otherwise-immature technology acceptable; §106.9 requires the IS architecture to define
    "**network segmentation**, end point controls, gateway design, authentication, identity
    management, interface controls."
14. **Personal, non-shared identities as a precondition of access** — 364 §116.1. Shared or
    service accounts only where technically unavoidable, and then with compensating controls
    (§116.2).
15. **MFA** — 364 §119.1 for admin/elevated access; §119.2 for "**remote access to a critical or
    sensitive information asset through a public network**". Predecessor 363 §13 required the
    bank to define which supplier activities need **2FA**, naming "remote access to the banking
    corporation's systems" and "maintenance activity in the banking corporation's systems".
16. **Access decision inputs** — 364 §117: business role, **physical location**, remote access,
    time and duration of access, patch/anti-malware status, software, OS, device, **method of
    connectivity**, criticality and sensitivity.
17. **Joiner/mover/leaver** — 364 §116.3 access "only when a clear business need exists and only
    for as long as such need exists"; §118.1 credentials "issued, managed, authenticated,
    **revoked**, and audited"; §122.2 periodic review of physical access authorisations "to ensure
    rapid revocation of authorizations that are no longer needed."
18. **Vendor remote-access hygiene** — 363 §14 is the most concrete statement of what "letting a
    vendor in" means at an Israeli bank: no access unless the bank approves it; access **from an
    environment at the vendor that is separate from the vendor's other working environments**;
    session **time-out**; **recording and monitoring of maintenance sessions**; and "access to the
    banking corporation's **production** environment shall not be permitted unless approved by it."
19. **Hardening of vendor equipment placed on bank premises/network** — 363 §12(a) hardening
    "**in accordance with the banking corporation's information security and risk management
    procedures**".
20. **Encryption in transit including on private networks** — 364 §127.3 covers "private or public
    networks **or networks on which the banking corporation is unable to enforce its IS and cyber
    defense policy**"; §127.4 accepted international standards, periodically reviewed; §127.6 key
    lifecycle management. Note 364 §11 defines "**data in motion**" to include the bank's *own*
    private network — a private link is not an exemption.
21. **Physical and environmental controls at the vendor's facilities too** — 364 §122 applies "also
    [to] those managed by third parties."
22. **Least privilege / need to know, secure by design, privacy by design, zero trust, assumed
    breach, segregation of duties** — 364 §105.2, §105.4, §105.5, §105.8, §105.11, §105.9. These
    are the framing principles the reviewer will use as headings in a review memo.

### D. Logging, monitoring, evidence

23. **Attributable activity logging** — 364 §105.6 "Use of and access to information assets must
    be **attributed to an individual, hardware, or software**, and activity must be logged and
    monitored."
24. **Audit-trail content** — 364 §61.7.1: "the **identity of the accessing entity, the source,
    the timestamp, and details about the access target**."
25. **Audit-trail integrity and retention** — 364 §61.7.3: access to the audit trail "must be
    secured in order to prevent **unauthorized modification or deletion** or abuse," and retained
    for an appropriate period.
26. **Log export to the bank** — 364 §61.7.5 (contract clause to "transit log files… at the
    banking corporation's request") and 363 §12(b) (same, in the older wording).
27. **Anomaly detection on the traffic** — 364 §58.1.4 "security and monitoring processes for
    analyzing data traffic and detect anomalous activities."

### E. Testing and assurance

28. **Vulnerability scanning and controlled penetration testing on the vendor's system, on the
    bank's demand, with the bank able to dictate scenarios** — 363 §12(c); 364 §138.1 lists
    "vulnerability assessments, controlled penetration testing, and 'red team' tests" among
    accepted test types.
29. **Remediation SLA for findings** — 363 §12(d) "within a reasonable time after their discovery";
    364 §138.4 material findings that cannot be remediated in a reasonable time go to **the board
    or a board committee**.
30. **Independence of testers** — 364 §139: testers must be "independent and not involved in the
    operations and the activation of the controls being tested, in order to prevent conflicts of
    interest."
31. **Higher test cadence precisely because the system is outside the bank's control** — 364
    §137.3: "controls related to information assets exposed to environments in which the banking
    corporation is **unable to enforce its IS and cyber defense policy must be tested throughout
    the year**."
32. **If the bank leans on the vendor's own testing**, it must satisfy itself the vendor's testing
    frequency, type and tester independence match the bank's principles — and "shall assess the
    impact of each deficiency found on **its ability to continue to use the third party's
    services**" (364 §140).
33. **Internal audit will look at it** — 364 §36–38: the IT audit unit's plan includes "controls
    implemented by **third parties** over the banking corporation's information assets," and §38.3
    covers reliance on tests performed by a third party.

### F. Incident handling and exit

34. **Vendor must report its own incidents, and its sub-suppliers'** — 363 §12(j); 359A §23(l)
    (one of only two clauses 359A makes *mandatory* in the contract): "**immediate reporting to
    the banking corporation of any damage to or invasion of data** of customers or of the banking
    corporation, and of any change that has a material effect on the continued delivery of
    service."
    → Calibrate against 366: the bank has **2 hours** to phone the Supervisor once an event is
    classified reportable, and a suspected cyber event handled at the Head of Cyber Defense's
    level that isn't closed within **4 hours** (or **2 hours** if any damage is already known) is
    reportable. https://www.boi.org.il/media/vmyn15rk/366.pdf
35. **Joint incident playbooks and joint exercises** — 364 §146.10: periodic exercise by the third
    party of its response plans for the bank's assets; agreed roles and responsibilities; the
    third party's participation in the bank's exercises; alignment with the third party's BCP.
36. **Data deletion on termination or on demand, including at sub-processors** — 364 §61.8.3;
    363 §12(h); 359A §23(g)(3).
37. **Exit / portability / concentration** — 359A §23(h) (termination triggers, incl. "**a demand
    by the Supervisor of Banks**"; ownership of data accumulated during the contract; hand-over to
    another provider or back in-house); §27(i) switching cost and time; §25(b) concentration risk.
38. **Supervisor's reach through the vendor** — 359A §22 (contracts must not impair the
    Supervisor's ability to exercise powers), §23(d) (bank can obtain vendor-held information and
    forward it to the Supervisor on demand), §23(f) (audit rights or third-party audit reports).

### G. Governance paperwork the reviewer needs to produce

39. Risk assessment before contracting and updated during it — 359A §24–26, 362 §23(a).
40. A named owner responsible for monitoring this contract — 359A §26 ("including designating
    someone to be in charge"), §28 (staff with the expertise and status to supervise performance
    and set report frequency).
41. Periodic re-mapping of suppliers and re-testing of their compliance — 363 §10.
42. Escalation to management, with a **continue/terminate decision**, if the supplier is found
    non-compliant in a way exposing the bank to significant cyber risk — 363 §11.

---

## Veto power and approval path

**What this person can actually block.** The directives do not use the word "veto", but they
create the equivalent in three ways:

1. **Access is conditional, and the condition is his to certify.** 364 §116.1 makes personal
   identification and authentication "**a precondition of granting access**"; §116.3 permits
   access only where a clear business need exists. 363 §14 states plainly that supplier remote
   access happens only "**unless approved by [the bank]**" and that production access "shall not
   be permitted unless approved by it." The approving party in practice is the function the
   directive charges with third-party IS due diligence — the CISO (364 §28.10).
2. **He owns the gate that the business must pass.** 364 §27.5–27.6 puts due diligence on
   prospective third parties and monitoring of existing ones on **line-of-business managers**, but
   requires them to discuss the IS risks of new initiatives **with the CISO**; §28.10 puts the
   third-party IS/cyber due diligence itself on the CISO.
3. **Findings escalate over the business's head.** 364 §138.3–138.4: test results go to senior
   management, which must decide and formally track remediation; material findings, and any
   finding that cannot be remediated in a reasonable timeframe, "**shall be brought to the
   attention of the board of directors or the appropriate board committee**." 363 §11: a
   non-compliant material supplier is reported to management, which "**will have to consider and
   decide on continuing the engagement**." 364 §140: assess "the impact of each deficiency found
   on its ability to **continue to use** the third party's services."

**Escalation ladder implied by the sources (lowest to highest):**

| Level | Who | Trigger |
|---|---|---|
| 1 | Line-of-business manager + CISO dialogue | New initiative involving a third party — 364 §27.5–27.6 |
| 2 | CISO third-party due diligence and gap remediation | Any third party with access to an information asset — 364 §28.10, §102.1 |
| 3 | Risk management function (2nd line) | IT/IS risk oversight independent of IT operations — 364 §35, §41 (three lines of defence per Directive 310) |
| 4 | Senior management | Test findings and remediation timetable — 364 §138.3; continue/terminate on a non-compliant supplier — 363 §11; cloud policy approval characteristics — 362 §15 |
| 5 | Board of directors | Material findings that can't be fixed in reasonable time — 364 §138.4; **approval of material outsourcing contracts** — 359A §12; approval of the cloud policy and the multi-year cloud plan — 362 §12–13 |
| 6 | Supervisor of Banks | Prior notification and possible examination of **material** outsourcing, with "conditions for the approval of the activity" — 359A §33; can demand contract termination — 359A §23(h)(1) |
| 7 | Internal audit (3rd line) | Periodic examination of third-party controls over bank information assets — 364 §36–38 |

**Note on how a small non-material system escapes and re-enters.** A building-sensor system is
very unlikely to be *material outsourcing* (see the 359A §8 carve-out and the §27 materiality
factors), so levels 5–6 probably don't fire. But 364 §5 removes the materiality escape hatch for
the **information-security** requirements. The practical result: no board paper, but a full CISO
third-party review — which is a slower, more detailed gate than most vendors expect, without the
executive sponsor a board-level deal would bring.

---

## What they are measured on / accountable for

Derived from what the directives make him personally responsible for and what he has to report:

1. **Compliance of the bank with the IS management framework.** 364 §28: the CISO is "responsible
   for monitoring and ensuring that the banking corporation complies with the IS management
   framework, and within this responsibility will be responsible for **oversight and reporting**
   regarding IS risk management and mitigation."
2. **Third-party due diligence coverage and monitoring.** 364 §28.10.
3. **Third-party mapping being current.** 364 §43.2 (mapping all information assets including
   those managed by third parties, and their interdependencies); 363 §10(a) (periodic re-mapping
   of material suppliers).
4. **Test programme and its findings closing.** 364 §28.9 (initiating IS control effectiveness
   tests), §138.3 (formal tracking of remediation decisions), §137.3 (year-round testing of assets
   in environments the bank can't police).
5. **Metrics and reporting.** 364 §28.13 "development of relevant metrics, preparation of reports,
   and reporting, as required according to Directive No. 350." 364 §28.8 establishing the
   reporting framework.
6. **Incident detection, management, escalation, and regulatory reporting.** 364 §28.15
   (integration and control of IS incident management "including reporting on material IS
   incidents to the board of directors, management, and relevant authorities"); Directive 366's
   **2-hour phone / 8-hour written** clock and the 4h/2h suspected-cyber threshold; 366 §7 a named
   management member is accountable for the reporting duty.
7. **Exercises.** 364 §28.16 and §146.8 (at least one review/exercise per incident type per year);
   participation in the Supervisor's system-wide exercises — the 13 Nov 2025 TTX was attended by
   "**מנהלי הגנת הסייבר, מנהלי מערכות מידע ראשיים ומנהלי סיכונים ראשיים**" (heads of cyber
   defence, CIOs and CROs) alongside the INCD and the Ministry of Finance's Financial Continuity
   Center. https://boi.org.il/publications/pressreleases/16-11-25/
8. **Learning from external incidents.** 364 §28.18 "analysis of significant IS incidents in
   Israel and worldwide, learning lessons from those incidents, and implementing the relevant
   conclusions."
9. **Awareness and training programmes covering third parties.** 364 §28.7, §63 (predecessor 361).
10. **Being personally visible to the regulator.** 364 §34 — the Supervisor must be told 30 days
    before he is appointed or leaves. He is a named, notified officer.
11. **A specific, dated deliverable currently on his desk:** the post-quantum preparedness plan
    required by the Supervisor's letter of 7 Jan 2025 — board- and management-discussed, submitted
    to the Head of the Technology, Innovation and Cyber Division **within one year of the letter**,
    and including §6.3 "**Integrate quantum computing considerations into the cyber risk management
    process with the supply chain**… requiring relevant third parties to adopt resilient solutions
    when they become commercially available. Pay special attention to relationships with material
    software and hardware suppliers and **avoid reliance on suppliers and manufacturers that are
    not preparing for the quantum era**." https://boi.org.il/media/sm4f1ssu/202501en.pdf

---

## Vocabulary (Hebrew + English)

All Hebrew below is quoted from the binding Hebrew text of Directives 364 / 363 / 366 / 362 /
359A / 361 or the INCD methodology, not translated by hand.

### Roles and bodies

| Hebrew | English | Source |
|---|---|---|
| הפיקוח על הבנקים | Banking Supervision Department | BoI |
| המפקח על הבנקים | Supervisor of Banks | BoI |
| אגף טכנולוגיה וחדשנות | Technology and Innovation Division (at the Supervision Dept.) | 366 §9, §10.3 |
| יחידת הסייבר הפיקוחית | Supervisory Cyber Unit | 366 §10.3; letter 7.1.2025 |
| יחידת הסדרה וביקורת בתחום טכנולוגיית המידע | IT Regulation and Audit Unit | 366 §10.3 |
| נ.ב.ת. / הוראת ניהול בנקאי תקין | PCBBD — Proper Conduct of Banking Business Directive | all |
| תאגיד בנקאי | banking corporation | all |
| מנהל הגנת הסייבר ואבטחת המידע | Chief Cyber Defense and Information Security Officer (CISO) | 364 §28 |
| מנהל הגנת הסייבר | Chief Cyber Defense Officer (pre-2026 title) | 361 §17 |
| מנהל טכנולוגיית המידע | CTO / head of IT | 364 Ch. B |
| הפונקציה לניהול סיכונים / מנהל הסיכונים | risk management function / CRO | 364 §35 |
| הביקורת הפנימית | internal audit | 364 §36 |
| נאמן אבטחת מידע וסייבר (אצל הספק) | information-security and cyber trustee at the supplier | 363 §12(f) |
| מערך הסייבר הלאומי | Israel National Cyber Directorate (INCD) | 364 §28.14 |
| המרכז לרציפות פיננסית (במשרד האוצר) | Cyber and Finance Continuity Center, Ministry of Finance | 364 §28.14; BoI PR 16.11.2025 |
| בודק ספקים מוסמך | INCD-accredited supplier auditor | INCD methodology |
| מכון התעדה (מת"י / IQC) | certification body (SII / IQC) | INCD methodology |

### The nouns of the review

| Hebrew | English | Definition source |
|---|---|---|
| נכס מידע / נכסי מידע | information asset(s) — "information and technology infrastructure, including data (soft and hard copy)" | 364 §11 |
| תשתית טכנולוגית | technological infrastructure — incl. "ציוד היקפי הנשלט באמצעות מחשב (כולל בקרות סביבתיות … ובקרות גישה פיסית)" | 364 §11 |
| צד ג' | third party — "a third party that has **access to a banking corporation's information asset**" | 364 §11 |
| נותן שירות / נותן שירות משני | service provider / secondary service provider | 359A §8 |
| ספק מהותי | material supplier | 363 §3 |
| מיקור חוץ | outsourcing | 359A §8 |
| שרשרת אספקה | supply chain | 363; INCD |
| מהותיות | materiality | 359A §27 |
| קריטיות / רגישות | criticality (loss of availability) / sensitivity (loss of confidentiality or integrity) | 364 §11 |
| מידע רגיש | sensitive information — incl. "מידע בעל רגישות מיוחדת" per the Protection of Privacy Law | 364 §11 |
| סודיות, שלמות, זמינות (CIA) | confidentiality, integrity, availability | 364 §11 |
| אירוע אבטחת מידע | IS incident (incl. a "near miss" / potential compromise) | 364 §11 |
| אירוע כשל טכנולוגי / אירוע כשל טכנולוגי מהותי | technological failure event / material technological failure event | 366 §5 |
| אירוע סייבר / מתקפת סייבר | cyber event / cyber attack | 361 §13; 364 §11 |
| דלף מידע | data leakage | 364 §11 |
| נזק | damage — "שיבוש/הפרעה/השבתה של פעילות; גניבת נכס; **איסוף מודיעין**; פגיעה במוניטין/אמון הציבור" | 364 §11 |
| נתונים במנוחה / נתונים בתנועה | data at rest / data in motion (the latter includes the bank's **own private network**) | 364 §11 |
| חוסן תפעולי | operational resilience | 364 §11 |
| פגיעות | vulnerability | 364 §11 |
| איום הייחוס | the institution's reference threat (threat model) | circular 2799 §5; 364 §17.1 area list |

### The verbs of the review

| Hebrew | English | Source |
|---|---|---|
| בדיקת נאותות | due diligence | 359A §18; 364 §27.5, §28.10 |
| הערכת סיכונים / סקר סיכונים | risk assessment / risk survey | 362 §23; 359A §24 |
| הקשחה | hardening | 363 §12(a); 364 §105.2 |
| הפרדת רשתות / הפרדת סביבות | network segregation / environment separation | 364 §132.1.2; 363 §12(i) |
| בקרות פיצוי | compensating controls | 364 §116.2, §132.1.2 |
| אמצעי זיהוי ואימות אישיים | personal means of identification and authentication | 364 §116.1 |
| אימות רב-גורמי / אמצעי זיהוי חזקים (2FA) | multi-factor authentication / strong authentication | 364 §119; 363 §13 |
| גישה מרחוק | remote access | 363 §13–14; 364 §117, §119.2 |
| נתיב ביקורת מבוסס קבצי LOG | log-file-based audit trail | 364 §61.7 |
| מבדקי חדירה מבוקרים | controlled penetration tests | 363 §12(c); 364 §138.1 |
| סקר פגיעויות | vulnerability survey | 363 §12(c) |
| מבחני צוות אדום | red team tests | 364 §138.1 |
| בדיקת מהימנות | reliability / background vetting | 363 §12(e) |
| הפרדת תפקידים | segregation of duties | 364 §105.9 |
| הרשאות מינימליות / הצורך לדעת | least privilege / need to know | 364 §105.2 |
| הגנה לעומק | defence in depth | 364 §105.1 |
| אימות כל גורם בטרם הסתמכות עליו (Zero Trust) | never trust always verify / zero trust | 364 §105.8 |
| הנחת פריצה (Assumed Breach) | assumed breach | 364 §105.11 |
| Secure by Design / Privacy by Design | — (used in English in the Hebrew text) | 364 §105.4–105.5 |
| מלכודות דבש | honeypots | 364 §105.13.4 |
| תוכנית המשכיות עסקית (BCP) / DRP | business continuity plan / disaster recovery plan | 359A §29; 364 §165 |
| תחקיר / הפקת לקחים | post-incident investigation / lessons learned | 364 §105.13.6; 361 §13 |
| מודעות מצבית | situational awareness | 364 §11 |
| תרגיל שולחן עגול (TTX) | table-top exercise | BoI PR 16.11.2025 |
| ענן פרטי / מחשוב ענן מהותי | private cloud / material cloud computing | 362 §6 |
| מערכת יוב"ל | INCD's supply-chain GRC portal | INCD methodology |
| אבטחת OT | OT security (an INCD questionnaire module) | INCD methodology v1.4 |
| תיק ספק | "supplier file" — the evidence pack an accredited auditor assembles | INCD methodology |
| הצהרה עצמית (מסלול B) / התעדה מלאה (מסלול A) | self-declaration (track B) / full third-party certification (track A) | INCD methodology |

---

## Incidents and regulator actions shaping their caution

No Bank Hapoalim-specific cyber incident, and no Supervisor of Banks enforcement
action against Hapoalim for an IT or information-security failure, was located in
a primary source. **NOT FOUND** — and the dedicated sub-agent tasked with that
survey did not complete, so treat this section as structural evidence about the
regulator's posture rather than as an incident history.

What the primary sources do establish about why this person is cautious:

- **The clock is two hours, at any hour.** Directive 366 §10.1 requires a
  telephone report to the Supervisor within **2 hours** of classifying an event
  as reportable, with a written initial report inside 8 hours, and §10.2 says
  that call is made "at any hour and on any day, independent of normal working
  hours". §6 makes a suspected cyber event reportable once it is being handled
  at the level of the Head of Cyber Defense and is unresolved after four hours,
  **or two hours if any damage is already known**. §11 presumes a material
  technological failure *is* a cyber event until proven otherwise. An
  unexplained anomaly in a vendor system that touches the bank therefore starts
  a supervisory clock before anyone knows whether it was an attack.
- **A named management member carries it personally.** 366 §7-9 require the bank
  to appoint a **management-board member** accountable for the directive, plus
  named reporting officers whose details are filed with the Supervisor's
  Technology and Innovation Division.
- **The regulator restructured the whole regime rather than patching it.**
  Directive 364 (circular ח-06-2799, 18 November 2024) **cancels 357, 361 and
  363 outright** on 18 May 2026 and replaces them with a single instrument. A
  supervisor does not consolidate three live directives without having concluded
  the previous split was not working.
- **Supply chain is the named national concern.** The INCD published a dedicated
  supply-chain cyber methodology, and in 2025 a certification mark specifically
  for **suppliers of banks and financial institutions** was introduced. The
  existence of a bespoke national scheme for exactly this vendor category is
  itself the evidence: someone decided vendors like Pulse are the soft entry
  point.
- **Materiality does not rescue a small system.** 364 §5 removes the materiality
  escape hatch for the information-security requirements. A building-sensor
  system almost certainly escapes *material outsourcing* under the 359A §8
  carve-out, and therefore escapes board approval and Supervisor
  pre-notification — but it does not escape a full CISO third-party review.

Open follow-up, worth doing before any meeting: search Bank of Israel press
releases and enforcement notices, INCD financial-sector alerts, and Privacy
Protection Authority enforcement decisions for anything naming Hapoalim or a
peer Israeli bank. Anything found should be recorded here as **confirmed**;
until then this section stays inferred.

---

## Answers to the explicit questions

### Does an OT / building-management sensor system outside the bank network fall under 361, 357 or the outsourcing regime?

**Partly, and the answer changes on 18 May 2026.**

- **Not outsourcing, almost certainly.** 359A §8 defines outsourcing as a third
  party performing, on an ongoing basis, **material activities from the list of
  banking activities in §10 of the Banking (Licensing) Law**, and then carves
  out explicitly: "the definition of 'outsourcing' shall **not** include
  contracting for activities such as **installation of electrical, water, and
  communication infrastructure**, catering services for staff, physical security
  services…". Predictive maintenance of HVAC, panels and UPS sits inside that
  carve-out. Consequence: **no board approval under §12, no prior notification
  to the Supervisor under §33**, no 21/90-day examination window. This is the
  single most useful fact in this file for a vendor.
- **But squarely inside the information-security regime.** 364 §5 removes the
  materiality threshold for the IS requirements, and the trigger is not
  materiality but **access to a bank information asset**. Any account, any
  dashboard a bank employee logs into, any log the vendor holds about bank
  premises makes Pulse a "third party" for 364 purposes, which pulls in the
  whole §102 due-diligence chain, §116-119 identity and MFA rules, §61.7 audit
  trail rules and §138-140 testing and remediation.
- **361, 357 and 363 are being cancelled**, so quoting them is a dating error
  after 18 May 2026. Vendor security annexes drafted 2018-2025 still cite them;
  expect Hapoalim's own paperwork to be mid-migration and expect the questions
  to arrive in 364's vocabulary.
- **362 (cloud) is a live question, not a settled one.** A single VPS run by the
  vendor is not obviously "cloud computing" in 362's sense, but the gatekeeper
  will ask, because if it is *material* cloud then 359A re-attaches. The honest
  answer is that Pulse is vendor-hosted infrastructure holding no bank customer
  data — say it before being asked.

### What would they demand before letting bank staff open a vendor URL, even over a tailnet?

The tailnet does not answer the question; it changes which question is asked.
From the checklist section above, the concrete demands are:

1. **A named, personal identity per user.** 364 §116.1 makes personal
   identification "a precondition of granting access". Shared demo logins are
   an immediate fail. Pulse's per-user accounts pass; a shared "demo" account
   handed round a meeting does not.
2. **MFA on anything elevated or remote.** 364 §119.1 for admin access, §119.2
   for "remote access to a critical or sensitive information asset". Pulse's
   TOTP satisfies this; it should be demonstrated, not asserted.
3. **Attributable logging with a specified content set.** 364 §61.7.1 requires
   the audit trail to carry "the identity of the accessing entity, the source,
   …", §61.7.3 requires the trail itself to be access-restricted and retained,
   and §61.7.5 anticipates a **contract clause to transmit log files to the
   bank**. Pulse's tamper-evident audit log is the right shape — but note the
   open weakness recorded in the Pulse repo's own security follow-ups: the
   application connects as the audit table's owner, so a compromised credential
   can disable the triggers. Expect that exact question.
4. **A joiner/mover/leaver process.** 364 §116.3: access only while a clear
   business need exists. The OAuth allowlist is the mechanism to point at.
5. **Encryption in transit even on a private network.** 364 §127.3 covers
   "private or public" networks explicitly, so "it's on a tailnet" is not a
   substitute. Pulse terminates HTTPS via Caddy over the tailnet, which answers
   it.
6. **Vulnerability scanning and controlled penetration testing**, by testers
   who are "independent and not involved in the development" (364 §139), at a
   **higher cadence precisely because the system is outside the bank's control**,
   with a remediation SLA for findings.
7. **Named security owner at the vendor, and personnel vetting** (363 §12(e)-(f),
   carried forward in 364's third-party chapter): a בדיקת מהימנות for staff with
   access.
8. **Incident reporting obligations flowed down**, driven by the 2-hour clock in
   366 and by 359A §23(l): immediate notification of any damage to or invasion
   of data, and of any change materially affecting service.
9. **Exit and data-return terms** — 359A §23(g)-(h) style clauses: exactly what
   data exists, who owns it, and how it is returned or destroyed.

Practical read: the gate is the **CISO's third-party review** (364 §28.10), not
a board paper. That is a slower and more detailed process than most vendors
expect, and there is no executive sponsor attached to it. A vendor that arrives
with items 1-9 already evidenced shortens it dramatically.

### Is Google OAuth login on a vendor system a problem for a bank?

**It is a question, not a blocker, and the answer depends on which identity the
bank staff use.**

- Nothing in 364 prohibits federated authentication. §116.1 demands personal,
  non-shared identity and §119 demands MFA. A Google identity satisfies both if
  the account is a personal corporate identity with MFA enforced.
- The real objection is **whose directory**. If bank employees authenticate to a
  vendor system using **personal Gmail accounts**, the bank loses joiner/mover/
  leaver control (364 §116.3) and cannot revoke on termination — that is a
  genuine finding, and it is the one that will be raised.
- Pulse's design mitigates this: OAuth is **opt-in, disabled by default, and
  gated behind an approved-email allowlist**, with username plus TOTP as the
  primary path. The correct positioning is: local password plus TOTP is the
  supported path for bank staff, OAuth exists for convenience and can be left
  off entirely, and the allowlist is the revocation control.
- Anticipate one further question: whether the OAuth flow sends anything to
  Google that identifies the bank. Scopes are `openid email profile` only.

### What does "separate cellular network disconnected from the bank network" mean to them, and what would they ask?

To this persona the phrase reads as a claim of **network segmentation**, which
364 §132.1.2 treats as the primary compensating control for third-party
systems. So it is the right claim to make — and it invites precise questions:

1. **Disconnected in which direction?** A private APN with no route to the bank
   LAN is a strong statement; but bank staff still open the dashboard **from**
   bank-managed endpoints. The gatekeeper will separate the sensor path from the
   user path and will scrutinise the second one, which the badge says nothing
   about.
2. **Who operates the APN, and what is the contract?** A private APN is a
   carrier service. That carrier becomes a fourth party — 364 §102.2 requires
   inspecting the sub-supplier's capability, and §102.3 says certifications are
   not taken at face value.
3. **What is physically installed on bank premises, and who hardened it?**
   363 §12(a) requires hardening of vendor equipment placed on bank premises or
   network. Note that this triggers a **second, separate approver**: the
   facilities gate under אגף הלוגיסטיקה, whose safety committee includes the
   bank's safety engineer. Physical installation is not the CISO's decision
   alone.
4. **Can the sensor path reach the internet, and can it be reached from it?**
   Segmentation claims are tested, not accepted; expect §138-139 testing to
   probe exactly this.
5. **What happens when the link drops?** Directive 355 business continuity plus
   359A §29's per-contract BCP. A monitoring system that silently stops
   monitoring is a continuity question.
6. **Is the isolation claim contractually binding or a slide?** The gatekeeper's
   instinct is to convert an architectural claim into a contract clause with an
   audit right (359A §22-23).

One caution for the product team: the PRD makes this badge permanent and
always-visible on every screen. To a security reviewer, a permanently displayed
security claim is an invitation to test it. It should be exactly true, and there
should be a page behind it that says precisely what is and is not isolated.

---

## Not found / open questions

1. **Any Bank Hapoalim-specific cyber incident or Supervisor enforcement
   action.** The dedicated survey did not complete. See the Incidents section.
2. **Current confirmation of the CISO.** The only primary source naming Oded
   Blattman is a 2020 press release; no 2025 or 2026 source re-confirms it, and
   the 2025 annual report discusses cyber governance at length without naming a
   CISO. Do not use the name in a meeting.
3. **Bank Hapoalim's actual supplier information-security requirements
   document.** Its existence is inferable from the procurement chapter and the
   supplier code, but the annex itself is not public; no suppliers portal exists
   (all plausible subdomains are NXDOMAIN and none appears in the sitemap). The
   checklist in this file is reconstructed from the directives the bank says it
   applies, not from the bank's own annex.
4. **Whether Hapoalim treats a vendor-run VPS as "cloud" under Directive 362.**
   The directive's own boundary is not self-evident for single-tenant
   vendor-hosted infrastructure, and the bank publishes no interpretation.
5. **The internal approval sequence between the CISO and the facilities
   approver** for something both connected and physically installed. Both gates
   are evidenced; their ordering and whether either can override the other is
   not.
6. **Whether the incumbent doing energy monitoring on the estate has already
   passed this review**, and on what terms. If so, that vendor's precedent is
   the template the gatekeeper will apply — worth asking A-UNITE.
7. **The privacy dimension.** Pulse holds no bank customer data, but it does
   hold **bank employee** identities and access logs. Whether Hapoalim's privacy
   function treats that as a database requiring registration or a DPIA under the
   Privacy Protection Law was not researched.

---

## Sources

### Bank of Israel — Proper Conduct of Banking Business Directives

1. **364** — ניהול סיכוני טכנולוגיית המידע, אבטחת המידע והגנת הסייבר. Version [1],
   11/24; in force 18 May 2026; cancels 357, 361, 363.
   HE https://www.boi.org.il/media/zsznzgay/364.pdf ·
   EN https://www.boi.org.il/media/knuhlyi4/364_en.pdf ·
   landing page https://www.boi.org.il/roles/supervisionregulation/nbt/nbt364/
2. **Circular ח-06-2799**, 18 November 2024, promulgating 364 and setting the
   18-month commencement and the contract-alignment transition.
   https://www.boi.org.il/media/0vvpnqtw/h2799.pdf
3. **361** — ניהול הגנת הסייבר (cancelled 18 May 2026).
   HE https://www.boi.org.il/media/sopi0wsc/361.pdf ·
   EN https://www.boi.org.il/media/422h2aed/361_et.pdf
4. **363** — ניהול סיכוני סייבר בשרשרת אספקה (cancelled 18 May 2026).
   https://www.boi.org.il/media/s0wgx0xe/363.pdf
5. **359A** — מיקור חוץ / Outsourcing. Version [4], 09/21.
   HE https://www.boi.org.il/media/xtsdoioc/359a.pdf ·
   EN https://boi.org.il/media/2k2bskc1/359a_en.pdf
6. **362** — מחשוב ענן / Cloud Computing.
   https://www.boi.org.il/media/y3thgmut/362.pdf
7. **366** — דיווח על אירועי כשל טכנולוגי ואירועי סייבר. Version [3], 11/21.
   https://www.boi.org.il/media/vmyn15rk/366.pdf
8. **100A** — the directives index (accessible version), used to confirm
   numbering and status. https://www.boi.org.il/media/020imygk/100a%D7%9E%D7%95%D7%A0%D7%92%D7%A9.pdf
9. Supervisor of Banks, **circular 202501**.
   HE https://www.boi.org.il/media/sfbbtjvt/202501.pdf ·
   EN https://boi.org.il/media/sm4f1ssu/202501en.pdf
10. Bank of Israel **press release, 16 November 2025**, on sectoral cyber
    coordination. https://boi.org.il/publications/pressreleases/16-11-25/

### National cyber regulator (INCD / מערך הסייבר הלאומי)

11. **Government Resolution 2443**, "קידום אסדרה לאומית והובלה ממשלתית בהגנת
    הסייבר", 15 February 2015.
    https://www.gov.il/BlobFolder/news/govdecisions/he/2443.pdf ·
    page https://www.gov.il/he/departments/policies/2015_des2443
12. INCD **supply-chain cyber methodology**, 11 March 2024.
    https://www.gov.il/BlobFolder/news/querysupply/he/supply_chain_11_03_2024.pdf ·
    guide https://www.gov.il/he/departments/guides/supply_chain_guide?chapterIndex=4
13. INCD **2025 certification mark for suppliers of banks and financial
    institutions**. https://www.gov.il/he/departments/news/newstandard
14. INCD **cyber series unit** page.
    https://www.gov.il/he/departments/general/cyber_series_unit
15. INCD **GRC portal**. https://grc.cyber.gov.il/

### Bank Hapoalim's own publications

16. **Annual Report 2025 — Board of Directors' report** (He).
    https://www.bankhapoalim.co.il/sites/default/files/media/DohotKaspiem/ANNUAL-25-Directorion.pdf
17. **Annual Report 2025 — Corporate Governance chapter** (He).
    https://www.bankhapoalim.co.il/sites/default/files/media/DohotKaspiem/ANNUAL-25-Taagidi.pdf
18. **Periodic Report 2025** (He).
    https://www.bankhapoalim.co.il/sites/default/files/media/DohotKaspiem/ANNUAL-25-Tkufati.pdf
19. **ESG Report 2025** (He) — procurement channel, supplier undertakings,
    certifications held, building-control estate.
    https://www.bankhapoalim.co.il/sites/default/files/media/PDFS/SocialBanking/ESG_poalim_2025_may.pdf
20. **קוד אתי** / Code of Ethics (He).
    https://www.bankhapoalim.co.il/sites/default/files/media/PDFS/%D7%A7%D7%95%D7%93%20%D7%90%D7%AA%D7%99.pdf
21. **Management board** page (He).
    https://www.bankhapoalim.co.il/he/about/bank-management
22. **CISO appointment press release, 9 August 2020** (via Internet Archive; the
    live URL no longer resolves). https://web.archive.org/web/20230921042626/https://www.bankhapoalim.co.il/he/about/press-releases/news-09-08-20
23. Hapoalim careers — **cyber job category** and listings, used to read the
    security org's internal shape.
    https://poalim.hoop.co.il/job-category/cyber/ · https://poalim.hoop.co.il/job-listings/

### Statute

24. **חוק הבנקאות (רישוי), התשמ"א-1981** — §10 activity list, which 359A §8's
    definition of outsourcing turns on.
    https://www.nevo.co.il/law_html/law00/71736.htm
25. Knesset Foreign Affairs and Defense Committee legislation document, cited
    for the critical-infrastructure regime boundary.
    https://m.knesset.gov.il/Activity/committees/ForeignAffairs/LegislationDocs/sedef7.pdf

### Secondary — flagged, not relied on

26. **TheMarker**, Cyber 2025 label content, 27 March 2025. Used only for
    orientation; no claim in this file rests on it.
    https://www.themarker.com/labels/cyber25/2025-03-27/ty-article-labels/00000195-d6ab-d1f1-a7d5-f6efc9a90000

### Companion files in this directory

- `2026-09-07-bank-hapoalim-org-and-approval-map.md` — management board, the ten
  divisions, the eight board committees, and the absence of any published capex
  approval threshold.
- `2026-09-07-israeli-building-maintenance-statutory-frame.md` — the electrical,
  HVAC, fire, lift and energy-survey obligations that govern the physical estate
  this system would monitor.
