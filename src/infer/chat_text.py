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
        "Welcome to LedgerFlow. Reply START to set up your business.",
        "LedgerFlow mein swagat. Apna business set up karne ke liye START bhejo.",
        "LedgerFlow में स्वागत है। अपना व्यवसाय सेट करने के लिए START भेजें।",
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
    "ask_bookkeeping": (
        "How do you keep your books?\n1. TallyPrime\n2. Zoho Books\n3. None\nReply with a number or name.",
        "Aap hisaab-kitaab kaise rakhte hain?\n1. TallyPrime\n2. Zoho Books\n3. None\nNumber ya naam bhejo.",
        "आप हिसाब-किताब कैसे रखते हैं?\n1. TallyPrime\n2. Zoho Books\n3. None\nनंबर या नाम भेजें।",
    ),
    "invalid_bookkeeping": (
        "Please reply 1 for TallyPrime, 2 for Zoho Books, or 3 for None.",
        "1 TallyPrime, 2 Zoho Books, ya 3 None ke liye bhejo.",
        "कृपया TallyPrime के लिए 1, Zoho Books के लिए 2, या None के लिए 3 भेजें।",
    ),
    "onboarded_none": (
        "You're all set, {name}. No bookkeeping software connected. Send an invoice or type HELP.",
        "Sab set hai, {name}. Koi bookkeeping software connect nahi hua. Invoice bhejo ya HELP likho.",
        "सब तैयार है, {name}। कोई बुककीपिंग सॉफ़्टवेयर कनेक्ट नहीं हुआ। इनवॉइस भेजें या HELP लिखें।",
    ),
    "onboarding_tally_start": (
        "Great — let's finish TallyPrime setup. Your business name and GSTIN are already filled in.",
        "Badhiya — chaliye TallyPrime setup poora karte hain. Aapke business ka naam aur GSTIN pehle se bhare hain.",
        "बढ़िया — आइए TallyPrime सेटअप पूरा करें। आपके व्यवसाय का नाम और GSTIN पहले से भरे हैं।",
    ),
    "tally_setup_cancelled_choose": (
        "TallyPrime setup cancelled. How do you keep your books?\n1. TallyPrime\n2. Zoho Books\n3. None",
        "TallyPrime setup cancel ho gaya. Aap hisaab-kitaab kaise rakhte hain?\n1. TallyPrime\n2. Zoho Books\n3. None",
        "TallyPrime सेटअप रद्द हो गया। आप हिसाब-किताब कैसे रखते हैं?\n1. TallyPrime\n2. Zoho Books\n3. None",
    ),
    "onboarding_complete_tally": (
        "You're all set, {name}. Bookkeeping: TallyPrime. Send an invoice or type HELP.",
        "Sab set hai, {name}. Bookkeeping: TallyPrime. Invoice bhejo ya HELP likho.",
        "सब तैयार है, {name}। बुककीपिंग: TallyPrime। इनवॉइस भेजें या HELP लिखें।",
    ),
    "onboarding_complete_zoho": (
        "You're all set, {name}. Bookkeeping: Zoho Books ({organization}). Send an invoice or type HELP.",
        "Sab set hai, {name}. Bookkeeping: Zoho Books ({organization}). Invoice bhejo ya HELP likho.",
        "सब तैयार है, {name}। बुककीपिंग: Zoho Books ({organization})। इनवॉइस भेजें या HELP लिखें।",
    ),
    "onboarding_owner_only": (
        "This business is already onboarded. Only the business owner's WhatsApp number can restart onboarding or change bookkeeping setup.",
        "Ye business pehle se onboarded hai. Onboarding restart ya bookkeeping setup sirf business owner ke WhatsApp number se badla ja sakta hai.",
        "यह व्यवसाय पहले से ऑनबोर्ड है। ऑनबोर्डिंग रीस्टार्ट या बुककीपिंग सेटअप केवल व्यवसाय के मालिक के WhatsApp नंबर से बदला जा सकता है।",
    ),
    "zoho_unavailable": (
        "Zoho Books is not available on this server yet. Reply 1 for TallyPrime or 3 for None.",
        "Zoho Books abhi is server par available nahi hai. TallyPrime ke liye 1 ya None ke liye 3 bhejo.",
        "Zoho Books अभी इस सर्वर पर उपलब्ध नहीं है। TallyPrime के लिए 1 या None के लिए 3 भेजें।",
    ),
    "zoho_connect_instructions": (
        "To connect Zoho Books, open this link, approve access, then come back here and reply DONE:\n{url}\nReply RESEND for a new link or CANCEL to choose another option.",
        "Zoho Books connect karne ke liye ye link kholo, access approve karo, phir yahan wapas aa kar DONE bhejo:\n{url}\nNaya link chahiye to RESEND, ya doosra option chunne ke liye CANCEL bhejo.",
        "Zoho Books कनेक्ट करने के लिए यह लिंक खोलें, एक्सेस स्वीकृत करें, फिर यहाँ वापस आकर DONE भेजें:\n{url}\nनया लिंक चाहिए तो RESEND, या दूसरा विकल्प चुनने के लिए CANCEL भेजें।",
    ),
    "zoho_waiting": (
        "I don't see a Zoho Books connection yet. Open the link, approve access, then reply DONE. Reply RESEND for a new link.",
        "Abhi Zoho Books connection nahi dikh raha. Link kholo, access approve karo, phir DONE bhejo. Naya link ke liye RESEND bhejo.",
        "अभी Zoho Books कनेक्शन नहीं दिख रहा। लिंक खोलें, एक्सेस स्वीकृत करें, फिर DONE भेजें। नया लिंक के लिए RESEND भेजें।",
    ),
    "zoho_no_organizations": (
        "No Zoho Books organization was found in that account. Reply RESEND to reconnect with a different account.",
        "Us account mein koi Zoho Books organization nahi mila. Doosre account se reconnect karne ke liye RESEND bhejo.",
        "उस खाते में कोई Zoho Books संगठन नहीं मिला। दूसरे खाते से फिर जोड़ने के लिए RESEND भेजें।",
    ),
    "zoho_choose_org": (
        "Which Zoho Books organization should I use?\n{options}\nReply with a number or organization name.",
        "Kaunsa Zoho Books organization use karna hai?\n{options}\nNumber ya organization ka naam bhejo.",
        "कौन सा Zoho Books संगठन इस्तेमाल करना है?\n{options}\nनंबर या संगठन का नाम भेजें।",
    ),
    "zoho_invalid_org": (
        "Reply with a number from the list or the organization name, or CANCEL.",
        "List se number ya organization ka naam bhejo, ya CANCEL likho.",
        "सूची से नंबर या संगठन का नाम भेजें, या CANCEL लिखें।",
    ),
    "zoho_choose_purchase": (
        "Which Zoho Books account should purchases be posted to?\n{suggestion}{options}\nReply with a number, account name, SKIP to accept the suggestion, or CANCEL.",
        "Zoho Books mein purchases kis account mein post honge?\n{suggestion}{options}\nNumber, account ka naam, suggestion maanne ke liye SKIP, ya CANCEL bhejo.",
        "Zoho Books में खरीद किस खाते में दर्ज होगी?\n{suggestion}{options}\nनंबर, खाते का नाम, सुझाव स्वीकारने के लिए SKIP, या CANCEL भेजें।",
    ),
    "zoho_purchase_suggestion": (
        "Suggested: {name}\n",
        "Suggestion: {name}\n",
        "सुझाव: {name}\n",
    ),
    "zoho_invalid_account": (
        "Reply with a number from the list, an account name, SKIP, or CANCEL.",
        "List se number, account ka naam, SKIP, ya CANCEL bhejo.",
        "सूची से नंबर, खाते का नाम, SKIP, या CANCEL भेजें।",
    ),
    "zoho_account_required": (
        "A purchase account is required before Zoho Books setup can be saved.",
        "Zoho Books setup save karne ke liye purchase account zaroori hai.",
        "Zoho Books सेटअप सेव करने के लिए खरीद खाता ज़रूरी है।",
    ),
    "zoho_choose_tax": (
        "Which Zoho Books tax should GST {rate}% use?\n{options}\nReply with a number or tax name, or SKIP to leave it unmapped.",
        "GST {rate}% ke liye kaunsa Zoho Books tax use karna hai?\n{options}\nNumber ya tax ka naam bhejo, ya unmapped chhodne ke liye SKIP bhejo.",
        "GST {rate}% के लिए कौन सा Zoho Books टैक्स इस्तेमाल करना है?\n{options}\nनंबर या टैक्स का नाम भेजें, या अनमैप्ड छोड़ने के लिए SKIP भेजें।",
    ),
    "zoho_invalid_tax": (
        "Reply with a number from the list, a tax name, SKIP, or CANCEL.",
        "List se number, tax ka naam, SKIP, ya CANCEL bhejo.",
        "सूची से नंबर, टैक्स का नाम, SKIP, या CANCEL भेजें।",
    ),
    "zoho_setup_review": (
        "Please check your Zoho Books setup:\n• Organization: {org}\n• Company GSTIN: {gstin}\n• Purchase account: {purchase}\n• Freight account: {freight}\n• Other charges account: {other}\n• CESS account: {cess}\n• GST rates: {taxes}\n• Unmapped rates: {unmapped}\n\nReply SAVE to save, 1 to change the purchase account, 2 to change GST mapping, or CANCEL to choose a different option.",
        "Apni Zoho Books setup check kijiye:\n• Organization: {org}\n• Company GSTIN: {gstin}\n• Purchase account: {purchase}\n• Freight account: {freight}\n• Other charges account: {other}\n• CESS account: {cess}\n• GST rates: {taxes}\n• Unmapped rates: {unmapped}\n\nSave karne ke liye SAVE, purchase account badalne ke liye 1, GST mapping badalne ke liye 2, ya doosra option chunne ke liye CANCEL bhejo.",
        "कृपया अपना Zoho Books सेटअप जाँचें:\n• संगठन: {org}\n• कंपनी GSTIN: {gstin}\n• खरीद खाता: {purchase}\n• फ्रेट खाता: {freight}\n• अन्य शुल्क खाता: {other}\n• CESS खाता: {cess}\n• GST दरें: {taxes}\n• अनमैप्ड दरें: {unmapped}\n\nसेव करने के लिए SAVE, खरीद खाता बदलने के लिए 1, GST मैपिंग बदलने के लिए 2, या दूसरा विकल्प चुनने के लिए CANCEL भेजें।",
    ),
    "zoho_setup_failed": (
        "Could not save Zoho Books setup: {detail}",
        "Zoho Books setup save nahi ho paya: {detail}",
        "Zoho Books सेटअप सेव नहीं हो सका: {detail}",
    ),
    "zoho_masters_failed": (
        "Could not load Zoho Books accounts and taxes: {detail}. Send any message to retry, or CANCEL.",
        "Zoho Books accounts aur taxes load nahi ho paye: {detail}. Retry ke liye koi bhi message bhejo, ya CANCEL likho.",
        "Zoho Books खाते और टैक्स लोड नहीं हो सके: {detail}। फिर कोशिश करने के लिए कोई संदेश भेजें, या CANCEL लिखें।",
    ),
    "zoho_not_set": (
        "not set",
        "set nahi hai",
        "सेट नहीं है",
    ),
    "zoho_setup_cancelled": (
        "Zoho Books setup cancelled. How do you keep your books?\n1. TallyPrime\n2. Zoho Books\n3. None",
        "Zoho Books setup cancel ho gaya. Aap hisaab-kitaab kaise rakhte hain?\n1. TallyPrime\n2. Zoho Books\n3. None",
        "Zoho Books सेटअप रद्द हो गया। आप हिसाब-किताब कैसे रखते हैं?\n1. TallyPrime\n2. Zoho Books\n3. None",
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
    "media_reading_progress": (
        "⏳ Reading the invoice…\n[████░░░░░░] 40%\nExtracting fields from the document.",
        "⏳ Invoice padh raha hoon…\n[████░░░░░░] 40%\nDocument se details nikaal raha hoon.",
        "⏳ इनवॉइस पढ़ रहा हूँ…\n[████░░░░░░] 40%\nदस्तावेज़ से विवरण निकाले जा रहे हैं।",
    ),
    "media_checking_progress": (
        "🔍 Checking the invoice…\n[███████░░░] 70%\nValidating totals, GST, matches and duplicates.",
        "🔍 Invoice check kar raha hoon…\n[███████░░░] 70%\nTotals, GST, matches aur duplicate check kar raha hoon.",
        "🔍 इनवॉइस की जाँच कर रहा हूँ…\n[███████░░░] 70%\nकुल राशि, GST, मिलान और डुप्लिकेट जाँचे जा रहे हैं।",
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
    "approval_review_kept": (
        "I kept invoice {invoice} in the review queue. No ledger change was made. Reply APPROVE invoice-{run_id} or REJECT invoice-{run_id} when ready.",
        "Invoice {invoice} review queue mein hi rakha hai. Ledger mein koi change nahi hua. Ready ho to APPROVE invoice-{run_id} ya REJECT invoice-{run_id} bhejo.",
        "इनवॉइस {invoice} समीक्षा कतार में रखा है। लेजर में कोई बदलाव नहीं हुआ। तैयार होने पर APPROVE invoice-{run_id} या REJECT invoice-{run_id} भेजें।",
    ),
    "approval_poll_unknown": (
        "I couldn't match that choice to a pending approval. Please use the latest approval poll or reply with its approval ID.",
        "Ye choice kisi pending approval se match nahi hui. Latest approval poll use karo ya approval ID ke saath reply bhejo.",
        "यह विकल्प किसी लंबित मंज़ूरी से मेल नहीं खाता। नवीनतम approval poll इस्तेमाल करें या approval ID के साथ जवाब दें।",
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
    "payment_owner_only": (
        "Recording vendor payments is owner-only. Ask the account owner to verify this payment.",
        "Vendor payment record karna sirf account owner ka kaam hai. Account owner se verify karwao.",
        "वेंडर भुगतान दर्ज करना केवल खाते के मालिक का काम है। कृपया खाते के मालिक से सत्यापन कराएं।",
    ),
    "action_owner_only": (
        "This action is for the account owner. Send an invoice or type HELP.",
        "Yeh action sirf account owner ke liye hai. Invoice bhejo ya HELP likho.",
        "यह क्रिया केवल खाते के मालिक के लिए है। इनवॉइस भेजें या HELP लिखें।",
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
    "mark_paid_recorded": (
        "Recorded {amount} payment to {supplier} for {invoice} via {mode}. Outstanding balance: {balance}.",
        "{supplier} ko {invoice} ke liye {amount} ka payment {mode} se record ho gaya. Baaki balance: {balance}.",
        "{supplier} को {invoice} के लिए {amount} का भुगतान {mode} से दर्ज हो गया। बाकी शेष: {balance}।",
    ),
    "mark_paid_cancelled": (
        "Payment not recorded.",
        "Payment record nahi kiya gaya.",
        "भुगतान दर्ज नहीं किया गया।",
    ),
    "mark_paid_failed": (
        "I couldn't record that payment: {detail}",
        "Wo payment record nahi kar paya: {detail}",
        "वह भुगतान दर्ज नहीं कर सका: {detail}",
    ),
    "mark_paid_no_invoice": (
        "Which invoice did you pay? Tell me the invoice number and amount, e.g. “mark INV-1042 paid 5000 by UPI”.",
        "Kis invoice ka payment kiya? Invoice number aur amount bolo, jaise “mark INV-1042 paid 5000 by UPI”.",
        "किस इनवॉइस का भुगतान किया? इनवॉइस नंबर और राशि बताएं, जैसे “mark INV-1042 paid 5000 by UPI”।",
    ),
    "mark_paid_invoice_not_found": (
        "I couldn't find a posted invoice {invoice}.",
        "Posted invoice {invoice} nahi mila.",
        "पोस्टेड इनवॉइस {invoice} नहीं मिला।",
    ),
    "mark_paid_already_paid": (
        "Invoice {invoice} is already paid in full.",
        "Invoice {invoice} already full paid hai.",
        "इनवॉइस {invoice} पहले ही पूरा चुका है।",
    ),
    "mark_paid_confirm": (
        "Record payment of {amount} to {supplier} for {invoice} via {mode}? Reply YES to confirm or NO to cancel.",
        "{supplier} ko {invoice} ke liye {amount} ka payment {mode} se record karein? YES bhejo confirm karne ke liye ya NO cancel ke liye.",
        "{supplier} को {invoice} के लिए {amount} का भुगतान {mode} से दर्ज करें? पुष्टि के लिए YES या रद्द करने के लिए NO भेजें।",
    ),
    "mark_paid_recorded_on_account": (
        "Recorded {amount} payment to {supplier} on account via {mode}.",
        "{supplier} ko {amount} ka payment on account {mode} se record ho gaya.",
        "{supplier} को {amount} का भुगतान ऑन-अकाउंट {mode} से दर्ज हो गया।",
    ),
    "vendor_payment_ask_vendor": (
        "Which vendor do you want to pay? Reply with a number or vendor name.",
        "Kis vendor ko payment karna hai? Number ya vendor ka naam bhejo.",
        "आप किस वेंडर को भुगतान करना चाहते हैं? नंबर या वेंडर का नाम भेजें।",
    ),
    "vendor_payment_no_vendors": (
        "There are no open vendor bills to pay right now.",
        "Abhi koi open vendor bill nahi hai.",
        "अभी कोई खुला वेंडर बिल नहीं है।",
    ),
    "vendor_payment_vendor_line": (
        "{rank}. {name} — {amount} open",
        "{rank}. {name} — {amount} baki",
        "{rank}. {name} — {amount} बाकी",
    ),
    "vendor_payment_vendor_not_found": (
        "I couldn't find \"{query}\" among the vendors with open bills. Reply with a number or name from the list, or CANCEL.",
        "\"{query}\" open bills wale vendors mein nahi mila. List se number ya naam bhejo, ya CANCEL likho.",
        "\"{query}\" खुले बिल वाले वेंडर में नहीं मिला। सूची से नंबर या नाम भेजें, या CANCEL लिखें।",
    ),
    "vendor_payment_vendor_ambiguous": (
        "More than one vendor matches \"{query}\". Reply with a number or full vendor name.",
        "\"{query}\" se ek se zyada vendor match hue. Number ya poora vendor naam bhejo.",
        "\"{query}\" से एक से अधिक वेंडर मेल खाते हैं। नंबर या पूरा वेंडर नाम भेजें।",
    ),
    "vendor_payment_ask_bill": (
        "Which bill for {supplier}? Reply with a number or invoice number, or ACCOUNT for an advance.",
        "{supplier} ka kaunsa bill? Number ya invoice number bhejo, ya advance ke liye ACCOUNT likho.",
        "{supplier} का कौन सा बिल? नंबर या इनवॉइस नंबर भेजें, या एडवांस के लिए ACCOUNT लिखें।",
    ),
    "vendor_payment_bill_line": (
        "{rank}. {invoice} — {amount} · due {due_date}",
        "{rank}. {invoice} — {amount} · due {due_date}",
        "{rank}. {invoice} — {amount} · देय {due_date}",
    ),
    "vendor_payment_account_hint": (
        "Type ACCOUNT to record an on-account payment / advance.",
        "On-account payment / advance ke liye ACCOUNT likho.",
        "ऑन-अकाउंट भुगतान / एडवांस के लिए ACCOUNT लिखें।",
    ),
    "vendor_payment_bill_not_found": (
        "I couldn't find that open bill for {supplier}. Reply with a number or invoice number from the list, or CANCEL.",
        "{supplier} ka wo open bill nahi mila. List se number ya invoice number bhejo, ya CANCEL likho.",
        "{supplier} का वह खुला बिल नहीं मिला। सूची से नंबर या इनवॉइस नंबर भेजें, या CANCEL लिखें।",
    ),
    "vendor_payment_bill_ambiguous": (
        "More than one bill matches \"{query}\". Reply with a number or full invoice number.",
        "\"{query}\" se ek se zyada bill match hue. Number ya poora invoice number bhejo.",
        "\"{query}\" से एक से अधिक बिल मेल खाते हैं। नंबर या पूरा इनवॉइस नंबर भेजें।",
    ),
    "vendor_payment_no_bills": (
        "{supplier} has no open bills now. Pick another vendor or CANCEL.",
        "{supplier} ka koi open bill nahi bacha. Doosra vendor chuno ya CANCEL likho.",
        "{supplier} का कोई खुला बिल नहीं बचा। दूसरा वेंडर चुनें या CANCEL लिखें।",
    ),
    "vendor_payment_bill_paid": (
        "Invoice {invoice} is already paid in full. Pick another open bill.",
        "Invoice {invoice} already full paid hai. Doosra open bill chuno.",
        "इनवॉइस {invoice} पहले ही पूरा चुका है। दूसरा खुला बिल चुनें।",
    ),
    "vendor_payment_ask_details": (
        "How much did you pay to {supplier}? Enter amount, mode and optional reference, e.g. \"5000 UPI UTR123\".\n{focus}",
        "{supplier} ko kitna payment kiya? Amount, mode aur optional reference bhejo, jaise \"5000 UPI UTR123\".\n{focus}",
        "{supplier} को कितना भुगतान किया? राशि, मोड और वैकल्पिक संदर्भ भेजें, जैसे \"5000 UPI UTR123\"।\n{focus}",
    ),
    "vendor_payment_bill_focus": (
        "Bill: {invoice} · balance {balance}. Reply FULL to use the full balance.",
        "Bill: {invoice} · balance {balance}. Poora balance use karne ke liye FULL likho.",
        "बिल: {invoice} · शेष {balance}। पूरा शेष उपयोग करने के लिए FULL लिखें।",
    ),
    "vendor_payment_account_focus": (
        "No bill selected — this will be recorded on account.",
        "Koi bill select nahi hua — payment on account record hoga.",
        "कोई बिल चयनित नहीं — भुगतान ऑन-अकाउंट दर्ज होगा।",
    ),
    "vendor_payment_invalid_amount": (
        "Enter an amount greater than zero, e.g. \"500 UPI UTR123\" or FULL, or CANCEL.",
        "Zero se zyada amount bhejo, jaise \"500 UPI UTR123\" ya FULL, ya CANCEL.",
        "शून्य से अधिक राशि भेजें, जैसे \"500 UPI UTR123\" या FULL, या CANCEL।",
    ),
    "vendor_payment_on_account_label": (
        "On account",
        "On account",
        "ऑन-अकाउंट",
    ),
    "vendor_payment_allocation_bill": (
        "{amount} to {invoice}",
        "{amount} {invoice} ko",
        "{amount} {invoice} को",
    ),
    "vendor_payment_allocation_account": (
        "{amount} on account",
        "{amount} on account",
        "{amount} ऑन-अकाउंट",
    ),
    "vendor_payment_allocation_split": (
        "{amount} to {invoice} + {excess} on account",
        "{amount} {invoice} ko + {excess} on account",
        "{amount} {invoice} को + {excess} ऑन-अकाउंट",
    ),
    "vendor_payment_confirm": (
        "Confirm payment:\nVendor: {supplier}\nBill: {bill}\nAmount: {amount} ({mode}{reference})\nAllocation: {allocation}\nReply YES to record or NO to cancel.",
        "Payment confirm karein:\nVendor: {supplier}\nBill: {bill}\nAmount: {amount} ({mode}{reference})\nAllocation: {allocation}\nRecord karne ke liye YES bhejo ya cancel ke liye NO.",
        "भुगतान की पुष्टि करें:\nवेंडर: {supplier}\nबिल: {bill}\nराशि: {amount} ({mode}{reference})\nआवंटन: {allocation}\nदर्ज करने के लिए YES या रद्द करने के लिए NO भेजें।",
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
