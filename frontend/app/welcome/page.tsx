import type { Metadata } from "next";
import { Inter, Inter_Tight } from "next/font/google";
import Link from "next/link";
import type { ReactNode } from "react";
import styles from "./welcome.module.css";

const display = Inter_Tight({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--lp-display" });
const body = Inter({ subsets: ["latin"], variable: "--lp-body" });

export const metadata: Metadata = {
  title: { absolute: "LedgerFlow: your books, approved from WhatsApp" },
  description:
    "LedgerFlow reads your invoices, checks GST, matches UPI payments, and follows up on what's owed, inside WhatsApp. Nothing touches your books until you approve it.",
};

const SIMULATOR = "/inbox";
const DASHBOARD = "/";

// --------------------------------------------------------------- icons
const PATHS = {
  check: <path d="m5 12.5 4.2 4.2L19 7" />,
  plus: <path d="M12 5v14M5 12h14" />,
  clip: <path d="m20 11.5-8.2 8.2a5 5 0 0 1-7.1-7.1l8.6-8.6a3.4 3.4 0 0 1 4.8 4.8l-8.6 8.6a1.7 1.7 0 0 1-2.4-2.4l7.9-7.9" />,
  mic: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" />
    </>
  ),
  send: <path d="M4 12 20 4l-4.5 16-3.5-6.5L4 12Zm8 1.5L20 4" />,
  doc: (
    <>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" />
      <path d="M14 3v5h5M9 13h6M9 17h4" />
    </>
  ),
  rupee: <path d="M7 5h10M7 9h10M7 5c5 0 7 1.5 7 4s-2 4-7 4l7 6" />,
  bell: (
    <>
      <path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15L6 16Z" />
      <path d="M10 20.5a2 2 0 0 0 4 0" />
    </>
  ),
  layers: <path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5" />,
  arrow: <path d="M5 12h14m-5-5 5 5-5 5" />,
  chevron: <path d="m7 10 5 5 5-5" />,
};

function Glyph({ name, size = 16 }: { name: keyof typeof PATHS; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {PATHS[name]}
    </svg>
  );
}

function Mark() {
  return (
    <span className={styles.mark} aria-hidden="true">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round">
        <path d="m5 12.5 4.2 4.2L19 7" />
      </svg>
    </span>
  );
}

// --------------------------------------------------------------- hero visual
function Phone() {
  return (
    <div className={styles.phone} aria-hidden="true">
      <div className={styles.phoneBar}>
        <span className={styles.phoneAvatar}>LF</span>
        <span>
          <strong>LedgerFlow</strong>
          <small>online</small>
        </span>
      </div>
      <div className={styles.thread}>
        <div className={`${styles.bubble} ${styles.card}`}>
          <p className={styles.cardTitle}>
            <Glyph name="doc" size={14} /> Invoice read and checked
          </p>
          <dl className={styles.facts}>
            <div>
              <dt>Supplier</dt>
              <dd>Sharma Electronics</dd>
            </div>
            <div>
              <dt>Total</dt>
              <dd>₹11,800.00</dd>
            </div>
            <div>
              <dt>GST</dt>
              <dd>₹1,800.00</dd>
            </div>
            <div>
              <dt>Checks</dt>
              <dd className={styles.pass}>10/10 passed</dd>
            </div>
          </dl>
          <div className={styles.cardActions}>
            <span className={styles.approve}>
              <Glyph name="check" size={14} /> Approve
            </span>
            <span>Review</span>
          </div>
        </div>
        <div className={styles.systemPill}>
          <Glyph name="check" size={12} /> Posted to ledger
        </div>
      </div>
    </div>
  );
}

const TAGS = [
  { label: "INV-1042.pdf received", side: "left", top: "10%" },
  { label: "Totals match the PDF", side: "left", top: "38%" },
  { label: "GSTIN verified", side: "right", top: "16%" },
  { label: "TallyPrime voucher ready", side: "right", top: "44%" },
] as const;

const PROMPTS = ["Upload invoice", "Iska payment pending hai?", "Record payment", "Send payment reminder", "Export to Tally", "Push to Zoho Books"];

function Composer() {
  return (
    <form className={styles.composer} action={SIMULATOR} method="get">
      <label className="visually-hidden" htmlFor="lp-ask">
        Message LedgerFlow
      </label>
      <input id="lp-ask" className={styles.composerInput} placeholder="Forward a bill or ask about a payment…" autoComplete="off" />
      <div className={styles.chips}>
        {PROMPTS.map((prompt) => (
          <Link key={prompt} href={SIMULATOR} className={styles.chip}>
            {prompt}
          </Link>
        ))}
      </div>
      <div className={styles.composerRow}>
        <span className={styles.tools} aria-hidden="true">
          <span>
            <Glyph name="plus" size={14} />
          </span>
          <span>
            <Glyph name="clip" size={14} />
          </span>
          <span>
            <Glyph name="mic" size={14} />
          </span>
        </span>
        <span className={styles.lang}>
          English · हिंदी · Hinglish <Glyph name="chevron" size={12} />
        </span>
        <button type="submit" className={styles.send} aria-label="Open the WhatsApp Simulator">
          <Glyph name="send" size={16} />
        </button>
      </div>
    </form>
  );
}

// --------------------------------------------------------------- sections
const STEPS = [
  { number: "01", title: "Forward", body: "Send a bill photo, PDF, or voice note to LedgerFlow on WhatsApp, the way you already do." },
  { number: "02", title: "Check", body: "AI reads it. Ten rules check it against the document, GST records, and your past invoices." },
  { number: "03", title: "Approve", body: "One card, one tap. Approved bills post to your ledger and come back as TallyPrime vouchers." },
];

const FEATURES: { icon: keyof typeof PATHS; title: string; body: string }[] = [
  { icon: "doc", title: "Invoices", body: "Extracted, checked, and posted to your ledger after a single approval." },
  { icon: "rupee", title: "Payments", body: "UPI and bank credits matched to invoices. Part payments and overpayments flagged." },
  { icon: "bell", title: "Collections", body: "It works out what's still owed and drafts the reminder. You decide when it goes." },
  { icon: "layers", title: "TallyPrime", body: "Voucher files delivered in the chat. Ledger names set up by answering a few questions." },
];

const STATS = [
  { value: "11", label: "Superlinked AI models" },
  { value: "10", label: "checks on every bill" },
  { value: "0", label: "actions without your approval" },
  { value: "190", label: "automated tests" },
];

function Section({ id, eyebrow, title, children }: { id: string; eyebrow: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className={styles.section}>
      <p className={styles.eyebrow}>{eyebrow}</p>
      <h2 className={styles.h2}>{title}</h2>
      {children}
    </section>
  );
}

export default function WelcomePage() {
  return (
    <div className={`${styles.page} ${display.variable} ${body.variable}`}>
      <header className={styles.hero}>
        <nav className={styles.nav} aria-label="Main">
          <Link href="/welcome" className={styles.brand}>
            <Mark />
            LedgerFlow
          </Link>
          <div className={styles.links}>
            <a href="#how">How it works</a>
            <a href="#features">Features</a>
            <a href="#trust">Trust</a>
          </div>
          <div className={styles.navActions}>
            <Link href={DASHBOARD} className={styles.textLink}>
              Dashboard
            </Link>
            <Link href={SIMULATOR} className={styles.darkPill}>
              Try the demo
            </Link>
          </div>
        </nav>

        <div className={styles.heroCopy}>
          <p className={styles.badge}>
            <span>New</span> TallyPrime vouchers in the chat
          </p>
          <h1 className={styles.h1}>
            Forward the bill.
            <br />
            Tap approve.
          </h1>
          <p className={styles.lede}>
            LedgerFlow reads your invoices, checks GST, matches UPI payments, and follows up on what&apos;s owed, all inside WhatsApp.
            Nothing touches your books until you say yes.
          </p>
        </div>

        <div className={styles.stage}>
          <div className={styles.glow} aria-hidden="true" />
          {TAGS.map((tag, index) => (
            <span
              key={tag.label}
              className={`${styles.tag} ${tag.side === "left" ? styles.tagLeft : styles.tagRight}`}
              style={{ top: tag.top, animationDelay: `${index * 0.8}s` }}
              aria-hidden="true"
            >
              <span className={styles.tagDot}>
                <Glyph name="check" size={11} />
              </span>
              {tag.label}
            </span>
          ))}
          <Phone />
          <Composer />
        </div>
      </header>

      <main>
        <Section id="how" eyebrow="How it works" title="Three steps from WhatsApp to your ledger.">
          <ol className={styles.steps}>
            {STEPS.map((step) => (
              <li key={step.number}>
                <span className={styles.stepNumber}>{step.number}</span>
                <h3>{step.title}</h3>
                <p>{step.body}</p>
              </li>
            ))}
          </ol>
        </Section>

        <Section id="features" eyebrow="Features" title="Everything that happens after the bill arrives.">
          <div className={styles.features}>
            {FEATURES.map((feature) => (
              <article key={feature.title}>
                <span className={styles.featureIcon}>
                  <Glyph name={feature.icon} size={18} />
                </span>
                <h3>{feature.title}</h3>
                <p>{feature.body}</p>
              </article>
            ))}
          </div>
          <p className={styles.languages}>Works in English, Hindi, and Hinglish, by text or voice note.</p>
        </Section>

        <section id="trust" className={styles.trust}>
          <div className={styles.trustInner}>
            <p className={`${styles.eyebrow} ${styles.eyebrowLight}`}>Trust</p>
            <h2 className={`${styles.h2} ${styles.h2Light}`}>
              AI does the reading.
              <br />
              You make the calls.
            </h2>
            <p className={styles.trustLede}>
              Every model result is checked against something independent. A reply with a number that isn&apos;t in your records is
              thrown out. Every approval, rejection, and reminder is written to an audit trail you can show your accountant.
            </p>
            <dl className={styles.stats}>
              {STATS.map((stat) => (
                <div key={stat.label}>
                  <dt>{stat.label}</dt>
                  <dd>{stat.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section className={styles.cta}>
          <h2 className={styles.h2}>Your books, approved from WhatsApp.</h2>
          <p>Try the full flow in the WhatsApp Simulator. It runs on the real backend.</p>
          <div className={styles.ctaActions}>
            <Link href={SIMULATOR} className={styles.darkPill}>
              Open the simulator <Glyph name="arrow" size={15} />
            </Link>
            <Link href={DASHBOARD} className={styles.lightPill}>
              View the dashboard
            </Link>
          </div>
        </section>
      </main>

      <footer className={styles.footer}>
        <span className={styles.brand}>
          <Mark />
          LedgerFlow
        </span>
        <p>Built on the Superlinked Intelligence Engine · MIT License · Superlinked has permission to republish this project as an example.</p>
      </footer>
    </div>
  );
}
