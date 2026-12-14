"""User-facing chat strings.

Every live-chat message lives here in English, Hinglish, and Hindi. Other
supported languages reuse the English text through MADLAD translation, with the
same number-preservation check as reminders, so a reply can never show a
different amount from the ledger.
"""

from typing import Any

from infer.adapters.sie_translate import translate as translate_text

# key -> (english, hinglish, hindi)
TEXTS: dict[str, tuple[str, str, str]] = {
    "join_connected": (
        "You're connected, {name}! Send START, then send an invoice image or PDF.",
        "Aap connect ho gaye, {name}! START bhejo, phir invoice ka photo ya PDF bhejo.",
        "आप जुड़ गए हैं, {name}! START भेजें, फिर इनवॉइस की फोटो या PDF भेजें।",
    ),
    "greeting": (
        (
            "Hi {name} 👋\nI can process invoices, check pending approvals, and track payments.\n\n"
            "Try:\n• Send an invoice image or PDF\n• Type PENDING\n• Type HELP"
        ),
        (
            "Hi {name} 👋\nMain invoice process kar sakta hoon, pending approvals check kar sakta hoon, aur payments track kar sakta hoon.\n\n"
            "Try karo:\n• Invoice ka photo ya PDF bhejo\n• PENDING likho\n• HELP likho"
        ),
        (
            "नमस्ते {name} 👋\nमैं इनवॉइस प्रोसेस कर सकता हूँ, लंबित मंज़ूरियाँ जाँच सकता हूँ और भुगतान ट्रैक कर सकता हूँ।\n\n"
            "यह करें:\n• इनवॉइस की फोटो या PDF भेजें\n• PENDING लिखें\n• HELP लिखें"
        ),
    ),
    "help": (
        (
            "LedgerFlow can help with:\n• Invoice extraction — send an image or PDF\n"
            "• PENDING — list invoices waiting for approval\n• STATUS — show your review queue\n"
            "• RESET — restart vendor onboarding"
        ),
        (
            "LedgerFlow ye kar sakta hai:\n• Invoice extraction — photo ya PDF bhejo\n"
            "• PENDING — approval wait kar rahe invoices list karo\n• STATUS — apni review queue dekho\n"
            "• RESET — vendor onboarding restart karo"
        ),
        (
            "LedgerFlow यह कर सकता है:\n• इनवॉइस एक्सट्रैक्शन — फोटो या PDF भेजें\n"
            "• PENDING — मंज़ूरी के इंतज़ार वाले इनवॉइस देखें\n• STATUS — अपनी समीक्षा सूची देखें\n"
            "• RESET — वेंडर ऑनबोर्डिंग फिर शुरू करें"
        ),
    ),
    "help_tally": (
        "\n• SET UP TALLY — enter your TallyPrime company and ledger names",
        "\n• SET UP TALLY — apni TallyPrime company aur ledger names daalein",
        "\n• SET UP TALLY — अपनी TallyPrime कंपनी और लेजर नाम दर्ज करें",
    ),
    "queue_clear": (
        "Your review queue is clear. Send an invoice image or PDF when ready.",
        "Aapki review queue clear hai. Ready ho to invoice ka photo ya PDF bhejo.",
        "आपकी समीक्षा सूची खाली है। तैयार हों तो इनवॉइस की फोटो या PDF भेजें।",
    ),
    "queue_header": (
        "Here are the invoices in the review queue:",
        "Ye invoices aapke review ka wait kar rahe hain:",
        "ये इनवॉइस आपकी समीक्षा का इंतज़ार कर रहे हैं:",
    ),
    "queue_more": (
        "…and {count} more in the dashboard.",
        "…aur {count} dashboard mein hain.",
        "…और {count} डैशबोर्ड में हैं।",
    ),
    "reset": (
        "Your account is already connected. Send an invoice image or PDF, or type HELP.",
        "Aapka account already connected hai. Invoice ka photo ya PDF bhejo, ya HELP likho.",
        "आपका खाता पहले से जुड़ा है। इनवॉइस की फोटो या PDF भेजें या HELP लिखें।",
    ),
    "fallback": (
        "I can process an invoice image/PDF or answer PENDING, STATUS, and HELP. What would you like to do?",
        "Main invoice ka photo/PDF process kar sakta hoon, ya PENDING, STATUS, HELP ka jawab de sakta hoon. Kya karna hai?",
        "मैं इनवॉइस की फोटो/PDF प्रोसेस कर सकता हूँ, या PENDING, STATUS, HELP का जवाब दे सकता हूँ। आप क्या करना चाहेंगे?",
    ),
    "welcome_start": (
        "Welcome to LedgerFlow. Reply START to connect your vendor account.",
        "LedgerFlow mein swagat. Apna vendor account connect karne ke liye START bhejo.",
        "LedgerFlow में स्वागत है। अपना वेंडर खाता जोड़ने के लिए START भेजें।",
    ),
    "ask_name": (
        "What is your business name?",
        "Aapke business ka naam kya hai?",
        "आपके व्यवसाय का नाम क्या है?",
    ),
    "ask_gstin": (
        "Thanks. Now send your 15-character GSTIN.",
        "Dhanyavaad. Ab apna 15-character GSTIN bhejo.",
        "धन्यवाद। अब अपना 15-अंकों का GSTIN भेजें।",
    ),
    "invalid_gstin": (
        "That GSTIN does not look valid. Please send 15 letters and numbers.",
        "Ye GSTIN valid nahi lagta. 15 letters aur numbers bhejo.",
        "यह GSTIN मान्य नहीं लगता। 15 अक्षर और अंक भेजें।",
    ),
    "onboarded": (
        "Thanks, {name}. Your account is connected. You can now send invoices here.",
        "Dhanyavaad, {name}. Aapka account connect ho gaya. Ab aap yahan invoices bhej sakte hain.",
        "धन्यवाद, {name}। आपका खाता जुड़ गया। अब आप यहाँ इनवॉइस भेज सकते हैं।",
    ),
    "sandbox_connected": (
        "Twilio Sandbox connected. Reply START to connect your vendor account.",
        "Twilio Sandbox connected. Vendor account connect karne ke liye START bhejo.",
        "Twilio Sandbox जुड़ गया। वेंडर खाता जोड़ने के लिए START भेजें।",
    ),
    "media_received": (
        "Invoice received! I'm extracting the details and checking them against your existing records.",
        "Invoice mil gaya! Main details nikaal kar aapke existing records se check kar raha hoon.",
        "इनवॉइस मिल गया! मैं विवरण निकालकर आपके मौजूदा रिकॉर्ड से जाँच रहा हूँ।",
    ),
    "media_failed": (
        "I couldn't finish processing that invoice. It has been flagged for review.",
        "Main wo invoice process nahi kar paya. Use review ke liye flag kar diya hai.",
        "मैं वह इनवॉइस प्रोसेस नहीं कर सका। उसे समीक्षा के लिए चिह्नित कर दिया है।",
    ),
    "unknown_sender": (
        "This WhatsApp number is not connected yet. Reply START to register your vendor account.",
        "Ye WhatsApp number abhi connected nahi hai. Vendor account register karne ke liye START bhejo.",
        "यह WhatsApp नंबर अभी जुड़ा नहीं है। वेंडर खाता पंजीकृत करने के लिए START भेजें।",
    ),
    "text_failed": (
        "I couldn't process that message right now. Please try again or type HELP.",
        "Main abhi wo message process nahi kar paya. Dobara try karo ya HELP likho.",
        "मैं अभी वह संदेश प्रोसेस नहीं कर सका। फिर से कोशिश करें या HELP लिखें।",
    ),
    "language_switched": (
        "Got it — I'll reply in {language_label} from now on.",
        "Theek hai — ab main {language_label} mein reply karunga.",
        "ठीक है — अब मैं {language_label} में जवाब दूँगा।",
    ),
    "invalid_language_choice": (
        "Please reply with a number from the list or the language name.",
        "List se number ya language ka naam bhejo.",
        "सूची में से नंबर या भाषा का नाम भेजें।",
    ),
    "voice_unsafe": (
        "I heard your voice note, but I can't act on that request. Send an invoice or ask about a payment.",
        "Aapka voice note mila, lekin is request par main action nahi le sakta. Invoice bhejo ya payment ke baare mein poochho.",
        "आपका वॉइस नोट मिला, लेकिन इस अनुरोध पर मैं कार्रवाई नहीं कर सकता। इनवॉइस भेजें या भुगतान के बारे में पूछें।",
    ),
    "approval_ready": (
        "Invoice {number} from {supplier} for INR {total} is ready for approval.",
        "Invoice {number} ({supplier}) INR {total} ka approval ke liye ready hai.",
        "इनवॉइस {number} ({supplier}) INR {total} की मंज़ूरी के लिए तैयार है।",
    ),
    "approval_reminder_approved": (
        "Reminder approved for {invoice}. Status: {status}.",
        "Reminder {invoice} ke liye approve ho gaya. Status: {status}.",
        "रिमाइंडर {invoice} के लिए स्वीकृत हुआ। स्थिति: {status}।",
    ),
    "approval_reminder_rejected": (
        "Reminder for {invoice} rejected.",
        "Reminder {invoice} reject ho gaya.",
        "रिमाइंडर {invoice} अस्वीकृत हुआ।",
    ),
    "approval_invoice_approved": (
        "Invoice {invoice} approved and posted to the ledger.",
        "Invoice {invoice} approve ho gaya aur ledger mein post ho gaya.",
        "इनवॉइस {invoice} स्वीकृत हुआ और लेजर में दर्ज हो गया।",
    ),
    "approval_invoice_rejected": (
        "Invoice {invoice} rejected.",
        "Invoice {invoice} reject ho gaya.",
        "इनवॉइस {invoice} अस्वीकृत हुआ।",
    ),
    "approval_failed": (
        "I couldn't update that: {detail}",
        "Main wo update nahi kar paya: {detail}",
        "मैं वह अपडेट नहीं कर सका: {detail}",
    ),
    "approval_unsupported": (
        "That approval ID is not supported. Use the ID from the approval prompt.",
        "Ye approval ID support nahi hai. Approval prompt wala ID use karo.",
        "यह approval ID समर्थित नहीं है। approval prompt में दिया ID इस्तेमाल करें।",
    ),
    "reminder_invalid_id": (
        "That reminder ID looks invalid.",
        "Ye reminder ID sahi nahi lagta.",
        "यह रिमाइंडर ID मान्य नहीं लगता।",
    ),
    "help_reports": (
        "\n• WEEKLY / MONTHLY / YEARLY REPORT — purchases, GST, ageing, and outstanding",
        "\n• WEEKLY / MONTHLY / YEARLY REPORT — purchases, GST, ageing aur outstanding",
        "\n• WEEKLY / MONTHLY / YEARLY REPORT — खरीद, GST, एजिंग और बकाया",
    ),
    "report_owner_only": (
        "Vendor reports are for the account owner. Send an invoice or type HELP.",
        "Vendor reports sirf account owner ke liye hain. Invoice bhejo ya HELP likho.",
        "वेंडर रिपोर्ट केवल खाते के मालिक के लिए है। इनवॉइस भेजें या HELP लिखें।",
    ),
    "report_no_activity": (
        "No vendor activity in {period} ({start} – {end}).",
        "{period} ({start} – {end}) mein koi vendor activity nahi hai.",
        "{period} ({start} – {end}) में कोई वेंडर गतिविधि नहीं है।",
    ),
    "report_period_weekly": (
        "This week",
        "Is hafte",
        "इस हफ्ते",
    ),
    "report_period_monthly": (
        "This month",
        "Is mahine",
        "इस महीने",
    ),
    "report_period_yearly": (
        "FY {fy}",
        "FY {fy}",
        "वित्त वर्ष {fy}",
    ),
    "report_header": (
        "Vendor report — {period} ({start} – {end})",
        "Vendor report — {period} ({start} – {end})",
        "वेंडर रिपोर्ट — {period} ({start} – {end})",
    ),
    "report_totals": (
        (
            "Purchases: {purchases} across {invoices} invoices\n"
            "Payments received: {payments}\n"
            "Outstanding: {outstanding} ({overdue} overdue)"
        ),
        (
            "Purchases: {purchases}, {invoices} invoices mein\n"
            "Payments received: {payments}\n"
            "Outstanding: {outstanding} ({overdue} overdue)"
        ),
        (
            "खरीद: {invoices} इनवॉइस में {purchases}\n"
            "प्राप्त भुगतान: {payments}\n"
            "बकाया: {outstanding} ({overdue} अतिदेय)"
        ),
    ),
    "report_gst": (
        "GST: {gst}",
        "GST: {gst}",
        "GST: {gst}",
    ),
    "report_ageing": (
        "Ageing: 0–30 {current} · 31–60 {days31} · 61–90 {days61} · 90+ {days90}",
        "Ageing: 0–30 {current} · 31–60 {days31} · 61–90 {days61} · 90+ {days90}",
        "एजिंग: 0–30 {current} · 31–60 {days31} · 61–90 {days61} · 90+ {days90}",
    ),
    "report_top_vendors": (
        "Top vendors:\n{vendors}",
        "Top vendors:\n{vendors}",
        "प्रमुख वेंडर:\n{vendors}",
    ),
    "report_vendor_line": (
        "{rank}. {name} — {purchases} · {bills} bills · {due} due",
        "{rank}. {name} — {purchases} · {bills} bills · {due} due",
        "{rank}. {name} — {purchases} · {bills} बिल · {due} बकाया",
    ),
    "report_footer": (
        "Open the dashboard → Reports for the full vendor list.",
        "Poori vendor list ke liye dashboard → Reports kholo.",
        "पूरी वेंडर सूची के लिए डैशबोर्ड → Reports खोलें।",
    ),
}

_TRANSLATION_CACHE: dict[tuple[str, str], str] = {}


def translate_cached(text: str, language: str) -> str | None:
    """Translate English text, caching successes (failures retry next turn)."""
    key = (language.lower(), text)
    if key in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[key]
    translated = translate_text(text, language)
    if translated:
        _TRANSLATION_CACHE[key] = translated
    return translated


def say(language: str, key: str, **values: Any) -> str:
    english, hinglish, hindi = TEXTS[key]
    language = (language or "english").lower()
    template = hindi if language == "hindi" else hinglish if language == "hinglish" else english
    text = template.format(**values) if values else template
    if language not in {"english", "hinglish", "hindi"}:
        translated = translate_cached(
            (english.format(**values) if values else english), language
        )
        if translated:
            return translated
    return text
