"""EcoBot knowledge base: what EcoCollect really does, plus general e-waste know-how.

Everything about the website is written from the actual implementation (pages, statuses, reward rules). Reward numbers,
the reward catalog and a user's own points/pickups are read live from the database, so answers never go stale.
Features that do not exist are listed in UNSUPPORTED so the bot says so honestly instead of inventing them.
"""
import math
import re
from dataclasses import dataclass, field, replace

from core import db, rewards
from core.areas import AREAS
from core.pickups import SLOTS
from core.rewards import CATEGORIES, CONDITIONS


# ----------------------------------------------------------------------------- text helpers
def stem(w):
    w = w.lower().replace("’", "'")
    if w.endswith("'s"):
        w = w[:-2]
    w = w.strip("'")
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us")):
        w = w[:-1]
    for suf, n in (("ing", 5), ("ed", 4)):
        if len(w) > n and w.endswith(suf):
            w = w[:-len(suf)]
            break
    if len(w) > 3 and w.endswith("e"):
        w = w[:-1]
    return w


def raw_tokens(text):
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", (text or "").lower().replace("’", "'"))


def stems(text):
    return [stem(t) for t in raw_tokens(text)]


def pstr(phrase):
    return " " + " ".join(stems(phrase)) + " "


# ----------------------------------------------------------------------------- device subjects
@dataclass
class Subject:
    key: str
    label: str
    category: str
    words: list
    prepare: str
    hazard: str
    dispose: str


SUBJECTS = [
    Subject("phone", "mobile phone / tablet", "Mobiles",
            ["phone", "smartphone", "mobile", "iphone", "android", "tablet", "ipad", "smartwatch", "handset", "cellphone", "redmi", "samsung"],
            "• Back up photos and contacts, then sign out of your Google / Apple / Samsung account and turn off Find My Device / Activation Lock.\n"
            "• Remove the SIM and any memory card.\n• Do a factory reset (Settings → Reset / Erase all data).\n"
            "• Take off cases and screen guards. If the battery is swollen, don't charge it and tell the agent.",
            "Phones contain a lithium battery plus small amounts of lead, brominated flame retardants and other metals. A swollen or hot battery is a fire risk.",
            "Book a pickup under **Mobiles**. Don't throw phones in household trash or hand them to unauthorised scrap dealers."),
    Subject("laptop", "laptop", "Laptops",
            ["laptop", "notebook", "macbook", "chromebook", "ultrabook"],
            "• Back up your files, sign out of your accounts and deauthorise licences (Microsoft, Adobe, iCloud).\n• Turn off Find My / device tracking.\n"
            "• Encrypt the drive (BitLocker / FileVault), then reset the PC with 'remove everything' - or securely erase the drive.\n"
            "• Remove USB drives, SD cards and discs. Pack the charger separately (it fits **Charger & Cables**).",
            "Laptops have a lithium-ion battery, lead solder, flame-retardant plastics and a screen backlight; the battery is the main fire risk.",
            "Book a pickup under **Laptops** and mark the condition honestly (Working / Used / Damaged)."),
    Subject("desktop", "desktop computer / monitor / peripheral", "Electronics",
            ["desktop", "cpu", "monitor", "keyboard", "mouse", "computer", "pc", "harddisk", "hdd", "ssd", "router", "modem", "speaker"],
            "• Back up your data and securely erase or reset the drives (or tell the agent you removed them).\n• Remove discs and external media, unplug cables and bundle them.\n"
            "• Keep screens intact and pack them upright so they don't crack.",
            "Monitors and PCs contain lead solder, flame retardants and sometimes mercury backlights; broken glass is an injury risk too.",
            "The closest booking category is **Electronics** - put the details in the description."),
    Subject("battery", "battery / power bank", "Batteries",
            ["battery", "cell", "powerbank", "lithium", "lipo", "inverter", "button"],
            "• Cover the terminals with non-conductive tape (especially lithium and 9 V batteries).\n"
            "• Keep each battery separate in a plastic or cardboard container - never loose in a metal tin or a bag with keys.\n"
            "• Do not open, crush or puncture it. Swollen, leaking or hot batteries go in a non-flammable container, away from heat.\n"
            "• Mention swollen or leaking batteries in the description.",
            "Damaged lithium batteries can overheat and catch fire; leaking cells release corrosive and toxic chemicals (cadmium, lead, lithium salts).",
            "Book a pickup under **Batteries**. Never put batteries in the bin - they start fires in garbage trucks and landfills."),
    Subject("charger", "charger / cable / earphones", "Charger & Cables",
            ["charger", "cable", "adapter", "adaptor", "wire", "cord", "earphone", "headphone", "headset", "usb", "earbud"],
            "• Nothing to wipe - just unplug, bundle cables with a tie and keep chargers dry.\n• Don't burn cable insulation to get the copper out (it releases toxic fumes).",
            "Cables often have PVC insulation and chargers contain small circuit boards with lead solder; burning them releases toxic fumes.",
            "Book a pickup under **Charger & Cables**. Bundle them so they're quick to hand over."),
    Subject("tv", "TV / display", "Electronics",
            ["tv", "television", "crt", "led", "lcd", "projector"],
            "• Never open a TV - old CRT sets hold high voltage even when unplugged.\n• Keep the screen intact, wrap the glass, and get a second person to help carry it.\n"
            "• Unplug it and remove wall mounts and the remote's batteries.",
            "Old CRT televisions contain leaded glass; LCD/LED screens may have mercury-containing backlights or other hazardous parts. A broken screen is an injury risk.",
            "Book a pickup under **Electronics** and mention the size in the description."),
    Subject("appliance", "large appliance", "Electronics",
            ["fridge", "refrigerator", "freezer", "ac", "conditioner", "washing", "microwave", "oven", "cooler", "fan", "heater", "geyser", "iron", "mixer", "appliance", "dishwasher"],
            "• Empty and defrost fridges and freezers and clean them.\n• Never cut or puncture cooling pipes - the refrigerant gases are harmful to the ozone layer and the climate.\n"
            "• Unplug, tape cables and doors shut, and note the size/weight in the description.",
            "Fridges and air-conditioners hold refrigerant gases and oils that must be recovered by trained recyclers; motors and capacitors may contain heavy metals.",
            "Book a pickup under **Electronics** and describe the size so the team can plan the collection."),
    Subject("printer", "printer / scanner", "Electronics",
            ["printer", "scanner", "toner", "cartridge", "photocopier", "xerox"],
            "• Remove ink or toner cartridges and keep them in a sealed bag (don't shake them - toner dust is irritating).\n• Remove paper, unplug the printer and bundle the cables.",
            "Toner and ink contain chemicals and fine dust; printers also have circuit boards and rechargeable parts.",
            "Book a pickup under **Electronics**."),
    Subject("bulb", "CFL / tube light / bulb", "Others",
            ["bulb", "cfl", "tubelight", "fluorescent", "lamp"],
            "• Don't break fluorescent tubes or CFLs - they contain a little mercury. Keep them in their original box or wrapped in newspaper.\n"
            "• If one breaks: open the windows for 10-15 minutes, don't vacuum, pick up the pieces with stiff paper or tape and seal them in a jar.",
            "CFLs and fluorescent tubes contain mercury vapour, which is toxic if the glass breaks.",
            "The closest booking category is **Others** - describe the item in the description."),
]
SUBJ = {s.key: s for s in SUBJECTS}
SUBJ_WORDS = [(stem(w), s.key) for s in SUBJECTS for w in s.words]


def find_subject(toks):
    """toks are stemmed tokens. Returns the device subject key mentioned, or None."""
    present = set(toks)
    hits = [k for w, k in SUBJ_WORDS if w in present]
    if "battery" in hits:                       # 'laptop battery' / 'phone battery' is about the battery
        return "battery"
    if "charger" in hits and ("laptop" in hits or "phone" in hits):
        return "charger"
    return hits[0] if hits else None


# ----------------------------------------------------------------------------- question object
@dataclass
class Q:
    text: str
    toks: list
    subject: str = None
    user_id: int = None
    pid: int = None
    more: bool = False
    followup: bool = False


# ----------------------------------------------------------------------------- live helpers
def _fmt(x):
    return f"{x:g}"


def _example_line(r):
    pts, parts = rewards.compute_points("Laptops", 1, "Working", True, True, r)
    base = parts["Base × quantity × condition"]
    extras = [str(v) for k, v in parts.items() if k != "Base × quantity × condition" and v]
    eq = f"{r['cats']['Laptops']['base']} × 1 × {_fmt(r['cond']['Working'])} = {base}"
    return f"1 Working laptop, AI-checked and QR-verified: {eq}" + (f" + {' + '.join(extras)}" if extras else "") + f" → **{pts} points**."


def _catalog_lines(limit=12):
    lines = []
    for i in rewards.catalog(active_only=True)[:limit]:
        stock = "" if i["stock"] is None else (" - out of stock" if i["stock"] <= 0 else f" - {i['stock']} left")
        lines.append(f"• {i['icon']} {i['name']} - **{i['cost']} pts**{stock}")
    return "\n".join(lines) if lines else "• (The reward catalog is empty right now.)"


# ----------------------------------------------------------------------------- small talk
def a_greeting(q):
    return "Hi there! 👋 I'm **EcoBot**, the EcoCollect assistant. Ask me about booking a pickup, your QR code, reward points, or anything about recycling e-waste safely."


def a_how_are_you(q):
    return "I'm doing great, thanks for asking! 🌱 I'm ready to help with pickups, rewards or recycling questions - what would you like to know?"


def a_thanks(q):
    return "You're welcome! 😊 Anything else you'd like to know about recycling or EcoCollect?"


def a_bye(q):
    return "Goodbye! Thanks for recycling responsibly. ♻️ Come back any time."


def a_ack(q):
    return "Great! 👍 Let me know if you'd like to explore anything else - the quick questions below are a good start."


def a_identity(q):
    return ("I'm **EcoBot**, EcoCollect's built-in recycling assistant. I know how this website works - booking, QR codes, pickup statuses, "
            "rewards, and the user, agent and admin dashboards - and I can answer general e-waste questions about safety, preparation and responsible disposal. "
            "I'm a program, not a person, so for account-specific problems please contact the EcoCollect administrator.")


def a_capabilities(q):
    return ("Here's what I can help with:\n"
            "• **Using EcoCollect** - booking a pickup, QR codes, statuses, cancelling, rewards and redemption, what each dashboard does\n"
            "• **Your account** - your points balance and the status of your pickups\n"
            "• **E-waste know-how** - preparing phones, laptops and batteries, wiping data, hazards, battery safety, laws and responsible disposal\n\n"
            "Just ask in your own words, e.g. *\"How do I book a pickup?\"* or *\"Is a swollen battery dangerous?\"*")


# ----------------------------------------------------------------------------- about the website
def a_about_app(q):
    return ("**EcoCollect - Smart E-Waste Pickup with Instant Rewards** lets you book a doorstep pickup for old electronics. "
            "An agent collects the items, scans your pickup QR code, and your **reward points are credited instantly**. "
            "You can redeem points in the Rewards store.\n\nThere are three kinds of accounts: **users** (book pickups, earn and redeem points), "
            "**pickup agents** (collect and verify pickups) and **admins** (manage pickups, agents, rewards and analytics).")


def a_features(q):
    return ("**What EcoCollect offers**\n"
            "• 📦 Book a pickup (optional photo with an AI category check, address, date and time slot)\n"
            "• 🔳 A unique, single-use **QR code** for every booking\n"
            "• 🕘 History with live status, details and cancellation\n"
            "• ⭐ Reward points with a Rewards store and redemption codes\n"
            "• 🤖 This AI Assistant\n"
            "• For agents: an assigned-pickups list and QR verification\n"
            "• For admins: pickup management, agent management, analytics and rewards management")


def a_roles(q):
    return ("**Accounts in EcoCollect**\n"
            "• **User** - registers on the *Create account* tab, books pickups, earns and redeems points.\n"
            "• **Pickup Agent** - accounts are created by the admin (unique login ID + password). Agents see only pickups assigned to them and verify them by QR.\n"
            "• **Admin** - manages pickups, agents (create, edit, activate/deactivate, reset password), rewards and analytics.\n\n"
            "On the login page pick the tab that matches your role.")


def a_user_dashboard(q):
    return ("**User pages** (left sidebar):\n"
            "• 🏠 **Dashboard** - your points, active requests, completed pickups and recent requests\n"
            "• 📦 **Book Pickup** - the booking form\n"
            "• 🕘 **History** - all your pickups with status, details, QR code and *Cancel request*\n"
            "• ⭐ **Rewards** - points balance, reward store, redemption history and points history\n"
            "• 🤖 **AI Assistant** - that's me!")


def a_agent_dashboard(q):
    return ("**Agent pages**\n"
            "• 🚚 **My Pickups** - only pickups assigned to *your* account, with pickup ID, customer name and phone, address, date/slot, category, brand, quantity, condition, description and status. "
            "You can view details, start a pickup, or go to QR verification.\n"
            "• ✅ **Verify (QR)** - scan, upload or type the customer's QR code, confirm quantity, condition and actual weight, and the points are credited.\n"
            "• 👤 **My Account** - your details and password change.")


def a_admin_dashboard(q):
    return ("**Admin pages**\n"
            "• 📋 **Pickups** - search/filter all pickups, approve, assign an active agent, cancel (with a reason), or use *Manual Pickup Completion* when a QR can't be scanned\n"
            "• 📊 **Analytics** - requests, completions, points issued/redeemed, kg collected, charts and top contributors\n"
            "• 🎁 **Rewards** - point rules, bonus/deduct points, reward catalog, redemptions\n"
            "• 👥 **Agents** - create any number of agents, edit them, activate/deactivate, reset passwords")


def a_account(q):
    return ("**Accounts & login**\n"
            "• New users: open the **Create account** tab, enter name, email, phone and a password (at least 6 characters), then log in on the **User** tab.\n"
            "• Agents log in on the **Pickup Agent** tab with the login ID and password the admin created. A deactivated agent cannot log in.\n"
            "• Forgot your password? There's no self-service reset for customers in this version - please ask the EcoCollect administrator. "
            "Agents can ask the admin to reset theirs, and can change it themselves under **My Account**.")


def a_book_steps(q):
    return ("**How to book a pickup**\n"
            "1. Log in on the **User** tab and open **📦 Book Pickup**.\n"
            "2. *(Optional)* Upload a photo and click **Identify with AI** - it suggests a category.\n"
            "3. Fill in **Category, Brand, Condition, Quantity** and an optional description.\n"
            "4. Choose your **Area** and type the full **pickup address** (house no., street, landmark).\n"
            "5. Pick a **pickup date** (today or later) and a **time slot**. You'll see an estimate of the points you'll earn.\n"
            "6. Press **Schedule Pickup**. You get a confirmation with your **QR code** (it's also saved in History).\n\n"
            "Then an admin approves the request and assigns an agent, the agent collects your items and scans your QR, and your points arrive instantly.")


def a_booking_details(q):
    return ("**Booking details**\n"
            f"• Categories: {', '.join(CATEGORIES)}\n• Conditions: {', '.join(CONDITIONS)}\n• Quantity: 1-50 items per request\n"
            f"• Time slots: {', '.join(SLOTS)}\n• The full pickup address is required; the date can't be in the past.\n"
            "• The photo is optional (JPG or PNG up to 5 MB).\n• Each request gets its own QR code and starts as **Pending** until an admin approves it.")


def a_coverage(q):
    return (f"The booking form's **Area** list includes: {', '.join(AREAS)} - plus an **Other (type full address)** option. "
            "Whether a particular address can be served is decided by the EcoCollect team when they approve and assign the pickup, so I can't promise coverage for places outside the list.")


def a_ai_identify(q):
    return ("On **Book Pickup** you can upload a photo and press **Identify with AI**. It suggests the e-waste category, brand and condition and warns if the item looks hazardous. "
            "You can always change the category yourself. If the AI's category matches the one you book (with at least 50% confidence) you earn the **AI-match bonus** points. "
            "The photo is optional.")


def a_qr_info(q):
    return ("**Your pickup QR code**\n"
            "• Every booking gets a unique QR code, shown right after you book and again under **History → Details & QR code**.\n"
            "• Show it to the pickup agent (or read out the code printed below it). You can also download it as an image.\n"
            "• It works **only once** - after the agent verifies it the pickup is Completed and the code is used. A cancelled pickup's code stops working.\n"
            "• Verification only works after an admin has assigned an agent to your pickup.")


def a_qr_more(q):
    return ("Where to find it: **History** → open the pickup → **Details & QR code** (there's a download button, plus a text code in case scanning fails). "
            "Each code is digitally signed, so a copied or edited code is rejected, and only the agent assigned to your pickup can verify it.")


def a_qr_agent(q):
    return ("**How QR verification works (agent)**\n"
            "1. Open **✅ Verify (QR)** (or press *Verify QR & complete* on a pickup in My Pickups).\n"
            "2. Scan the customer's QR with the camera, upload a QR image/screenshot, or type the code printed under the QR.\n"
            "3. The system checks that the code is genuine, belongs to a pickup assigned to **you**, and hasn't been used or cancelled.\n"
            "4. Confirm the **actual quantity, condition and weight (kg)**, then press **Verify & credit points**.\n"
            "5. The pickup becomes **Completed** and the customer's points are credited instantly - only once, so duplicates are impossible.")


def a_status_flow(q):
    return ("**Pickup statuses**\n"
            "• **Pending** - booked, waiting for admin approval\n• **Approved** - the admin approved it\n"
            "• **Assigned** - an agent has been assigned\n• **In progress** - the agent started the pickup\n"
            "• **Completed** - items collected, QR verified, points credited\n• **Cancelled** - cancelled by you (while Pending/Approved) or by the admin with a reason")


def a_track_pickup(q):
    return ("Open **🕘 History** to see every booking with its current status and an activity log (booked → approved → assigned → completed), or check **Recent requests** on your Dashboard. "
            "You can also ask me *\"status of my pickups\"* or *\"status of pickup #12\"* and I'll look it up.")


def a_cancel_pickup(q):
    return ("You can cancel your own pickup from **History** while it is **Pending** or **Approved**: press **Cancel request** and confirm. Its QR code then stops working. "
            "Once an agent is assigned you can't cancel it yourself - ask the administrator, who can cancel active pickups with a reason.")


def a_pickup_time(q):
    return ("You choose a **date** and one of four **time slots** when booking. After that an admin approves the request and assigns an agent - the app doesn't promise an exact arrival time, "
            "so watch your status in **History**. Slots: " + ", ".join(SLOTS) + ".")


def a_pricing(q):
    return ("There is **no payment or fee step** in the EcoCollect booking flow, and the app doesn't pay cash for e-waste - instead you earn **reward points** that you can redeem in the Rewards store. "
            "For any commercial terms beyond the app, please contact the EcoCollect team.")


def a_contact(q):
    return "The app has no built-in support chat or ticket system. For help with an account or a pickup, please contact the EcoCollect administrator through the contact details your organisation gave you."


def a_points_how(q):
    r = rewards.get_rules()
    base = ", ".join(f"{c} {v['base']}" for c, v in r["cats"].items())
    cond = ", ".join(f"{c} ×{_fmt(v)}" for c, v in r["cond"].items())
    bonus = []
    if r["bulk_threshold"] > 0 and r["bulk_bonus"]:
        bonus.append(f"• **Bulk bonus** +{r['bulk_bonus']} when you hand over {r['bulk_threshold']} or more items")
    if r["ai_bonus"]:
        bonus.append(f"• **AI-match bonus** +{r['ai_bonus']} when the AI photo check matched the category you booked")
    if r["verified_bonus"]:
        bonus.append(f"• **Verified-pickup bonus** +{r['verified_bonus']} when the agent verifies your QR code")
    return (f"**How points are calculated**\n`points = base points × quantity × condition multiplier + bonuses`\n"
            f"• Base points per item: {base}\n• Condition multipliers: {cond}\n" + "\n".join(bonus) + "\n\n"
            f"Example: {_example_line(r)}\n_(These are the current values set by the admin and may change.)_")


def a_points_rates(q):
    r = rewards.get_rules()
    if q.subject and SUBJ[q.subject].category in r["cats"]:
        cat = SUBJ[q.subject].category
        pts = {c: rewards.compute_points(cat, 1, c, False, True, r)[0] for c in CONDITIONS}
        return (f"**{cat}** is worth **{r['cats'][cat]['base']} base points per item**. For one item, QR-verified and with no other bonus: "
                + ", ".join(f"{c} {p}" for c, p in pts.items()) + ". The AI-match and bulk bonuses are added where they apply.")
    return ("**Base points per item**\n" + "\n".join(f"• {c}: {v['base']} pts" for c, v in r["cats"].items()) +
            "\n\nThe final amount also depends on condition, quantity and bonuses - ask *\"how are points calculated?\"* for the formula.")


def a_points_bonus(q):
    r = rewards.get_rules()
    return ("**Bonus points**\n"
            f"• Bulk: +{r['bulk_bonus']} for {r['bulk_threshold']}+ items" + (" (currently switched off)" if r["bulk_threshold"] == 0 else "") + "\n"
            f"• AI-match: +{r['ai_bonus']} when the AI-identified category equals the category you chose\n"
            f"• Verified pickup: +{r['verified_bonus']} when the agent scans your QR code (not given for admin manual completion)\n"
            "• The admin can also award or deduct points manually, always with a recorded reason.")


def a_points_when(q):
    return ("Points are credited **instantly** when the agent verifies your QR code at handover (or when an admin completes the pickup manually). "
            "The final amount uses the **actual quantity, condition and weight** the agent confirms, so it can differ slightly from the estimate shown while booking. "
            "Points are credited only once per pickup. See **Rewards → Points history** for every credit and debit.")


def a_redeem_how(q):
    return ("**Redeeming points**\n1. Open **⭐ Rewards**.\n2. Pick a reward you have enough points for (the progress bar shows how close you are) and press **Redeem**.\n"
            "3. Review the cost and your new balance, then **Confirm redeem**.\n4. You get a redemption code like `ECO-XXXXXXXX`, listed under **Redemption history**.\n\n"
            "Redemptions start as *Issued*; an admin marks them *Fulfilled*, or cancels them (your points are then refunded).")


def a_rewards_catalog(q):
    return "**Rewards you can redeem right now**\n" + _catalog_lines() + "\n\nOpen **⭐ Rewards** to redeem - the admin can change this list at any time."


def a_redeem_status(q):
    return ("A redemption has one of three statuses: **Issued** (code created, waiting for the admin), **Fulfilled** (the admin delivered it) or **Cancelled** (the admin cancelled it; your points are refunded and the stock restored). "
            "You can see them under **Rewards → Redemption history**.")


def a_points_history(q):
    return "Open **⭐ Rewards → Points history** for every credit (pickups, bonuses, refunds) and debit (redemptions, deductions) with date and reason. Your current balance is on that page and on your Dashboard."


def a_my_points(q):
    if not q.user_id:
        return "Log in to your user account and I can tell you your balance."
    u = db.one("SELECT name,points FROM users WHERE id=?", (q.user_id,))
    if not u:
        return "I couldn't find your account."
    items = [i for i in rewards.catalog() if i["stock"] is None or i["stock"] > 0]
    nxt = sorted(i["cost"] for i in items if i["cost"] > u["points"])
    can = [i for i in items if i["cost"] <= u["points"]]
    msg = f"You currently have **{u['points']} points**."
    if can:
        msg += f" That's enough to redeem {len(can)} reward(s) in the store."
    if nxt:
        msg += f" Your next reward unlocks in **{nxt[0] - u['points']} more points**."
    return msg


def a_my_pickups(q):
    if not q.user_id:
        return "Log in to your user account and I can show your pickups."
    if q.pid:
        p = db.one("SELECT * FROM pickups WHERE id=? AND user_id=?", (q.pid, q.user_id))
        if not p:
            return f"I couldn't find pickup #{q.pid} among your bookings."
        extra = {"PENDING": "It is waiting for admin approval.", "APPROVED": "It is approved; an agent will be assigned soon.",
                 "ASSIGNED": "An agent is assigned - show them your QR code at handover.", "IN_PROGRESS": "The agent has started this pickup.",
                 "COMPLETED": f"It was collected and verified, and {p['points_awarded']} points were credited.", "CANCELLED": "It was cancelled."}.get(p["status"], "")
        return f"Pickup **#{p['id']}** ({p['category']} ×{p['quantity']}, {p['pickup_date']} · {p['slot']}) is **{p['status'].replace('_', ' ').title()}**. {extra}"
    rows = db.query("SELECT id,category,quantity,pickup_date,status FROM pickups WHERE user_id=? ORDER BY id DESC LIMIT 5", (q.user_id,))
    if not rows:
        return "You haven't booked any pickups yet. Open **📦 Book Pickup** to schedule your first one."
    lines = "\n".join(f"• **#{r['id']}** {r['category']} ×{r['quantity']} - {r['pickup_date']} - **{r['status'].replace('_', ' ').title()}**" for r in rows)
    return f"Your latest pickups:\n{lines}\n\nOpen **History** for details and QR codes."


def a_admin_manual(q):
    return ("**Manual Pickup Completion (QR unavailable)** is an admin fallback for when the customer's QR can't be scanned. "
            "On **Pickups**, select an Approved / Assigned / In-progress pickup and open that section. The admin enters the quantity, condition, the **actual collected weight** and a **completion note**, and ticks the confirmation. "
            "The pickup becomes Completed and points are awarded **once** (without the QR-verified bonus). A completed pickup can't be completed again, so rewards can never be duplicated. "
            "Normal QR verification by the agent stays the primary workflow.")


def a_admin_agents(q):
    return ("**Agent management (admin → 👥 Agents)**\n"
            "• Create any number of agents with name, login ID (email or username), phone, service area, vehicle number and a password.\n"
            "• Each agent has their own account and passwords are stored hashed.\n• Edit details, **activate/deactivate** accounts, and **reset passwords**.\n"
            "• Pickups can be assigned only to **active** agents, and each agent sees only their own pickups. Deactivated agents can't log in.")


def a_admin_analytics(q):
    return ("**Analytics** shows total requests, completed pickups and completion rate, points issued and redeemed, kg of e-waste collected, registered users, "
            "requests by category and status, pickup trends over time, top contributors and agent performance - all calculated from the database for the period you choose.")


def a_admin_rewards(q):
    return ("**Rewards management (admin)** has tabs for: reward rules (base points, default weights, condition multipliers, bonuses), awarding or deducting points with a mandatory reason, "
            "reward history with CSV download, the reward catalog (add/edit/hide items, set stock), and redemptions with an integrity check of all balances.")


UNSUPPORTED = [
    (["reschedule", "edit my booking", "change my booking", "modify my booking", "update my booking", "edit my pickup", "change the date", "change the time", "change date", "change time", "edit booking", "modify booking", "edit pickup", "change my pickup", "change slot", "postpone"],
     "EcoCollect has no edit or reschedule option for a booking. While it's Pending or Approved you can cancel it under **History → Cancel request** and book a new one with the date and slot you prefer. If an agent is already assigned, ask the administrator."),
    (["live location", "gps", "track the agent", "track my agent", "agent live", "live on a map", "on a map", "agent on the map", "where is my agent", "track agent", "real time", "realtime", "agent location", "live track"],
     "There's no live GPS tracking of agents in EcoCollect. You can follow your pickup's status (Pending → Approved → Assigned → In progress → Completed) in **History**."),
    (["sms", "whatsapp", "email notification", "notification", "push notification", "get notified", "reminder"],
     "EcoCollect doesn't send SMS, email, WhatsApp or push notifications. Check **History** or your Dashboard to see status changes."),
    (["cash", "pay me", "payment", "money", "buyback", "buy back", "how much will i get", "worth in rupees"],
     "The app doesn't pay cash for e-waste or take payments. You earn **reward points** that you can redeem in the Rewards store."),
    (["referral", "refer a friend", "leaderboard", "badge", "streak", "coupon code"],
     "EcoCollect doesn't have referrals, badges or a public leaderboard. Points come from verified pickups (and admin bonuses) and are redeemed in the Rewards store."),
    (["expire", "expiry", "transfer my points", "give my points", "send my points", "share my points", "transfer points", "gift points", "share points", "send points"],
     "The app has no points-expiry rule and no way to transfer points to another person. Points stay in your wallet until you redeem them."),
    (["play store", "app store", "mobile app", "android app", "ios app", "download the app"],
     "EcoCollect is a web app that you open in a browser (it works in a phone browser too); there's no separate mobile app."),
    (["delete account", "delete my account", "edit profile", "change email", "change phone", "change my name", "profile photo", "update profile"],
     "There's no profile editing or self-service account deletion in this version. Please ask the EcoCollect administrator if your details need to change."),
    (["call agent", "chat with agent", "message agent", "agent phone", "contact agent", "talk to agent"],
     "There's no in-app chat or calling with the agent. Agents can see the phone number on your account for the pickup. For issues, contact the administrator."),
    (["recurring", "repeat pickup", "subscription", "weekly pickup", "monthly pickup", "schedule regularly"],
     "Recurring pickups aren't available - each pickup is booked separately."),
    (["certificate", "carbon footprint", "co2 saved", "invoice", "receipt"],
     "EcoCollect doesn't generate certificates, receipts or CO₂ statistics for users. Your pickup record, weight and points are in **History** and **Rewards**."),
]


def a_unsupported(q):
    t = " " + " ".join(q.toks) + " "
    for keys, msg in UNSUPPORTED:
        if any(pstr(k) in t for k in keys):
            return msg
    return "That feature isn't part of EcoCollect at the moment, and I don't want to guess. Ask me *\"what features does EcoCollect have?\"* to see what's available."


# ----------------------------------------------------------------------------- general e-waste knowledge
def a_what_is_ewaste(q):
    return ("**E-waste** (electronic waste) is any discarded electrical or electronic equipment - phones, laptops, chargers and cables, batteries, TVs, printers, fridges and other appliances.\n"
            "It's valuable (copper, gold, silver, aluminium and other recoverable materials) but hazardous if mishandled, because it can contain lead, mercury, cadmium, flame retardants and lithium batteries. "
            "That's why it should go to proper recyclers instead of the bin.")


def a_accepted_items(q):
    if q.subject:
        s = SUBJ[q.subject]
        return (f"A {s.label} fits the **{s.category}** category when you book. Every request is reviewed by the admin before it is approved, "
                "so describe unusual items (size, condition, anything hazardous) in the description.")
    return (f"You can book pickups for these categories: **{', '.join(CATEGORIES)}**.\n"
            "• Phones and tablets → Mobiles\n• Laptops → Laptops\n• Power banks and cells → Batteries\n• Chargers, cables, earphones → Charger & Cables\n"
            "• TVs, monitors, printers, appliances → Electronics\n• Anything else → Others\n"
            "Every request is reviewed by the admin before approval, so add details in the description for unusual items.")


def a_prepare(q):
    if q.subject:
        s = SUBJ[q.subject]
        return f"**Preparing a {s.label} for recycling**\n{s.prepare}\n\n_Category when booking:_ **{s.category}**."
    return ("**General preparation checklist**\n"
            "• Back up anything you want to keep, sign out of your accounts and **factory-reset** phones, tablets and laptops.\n"
            "• Remove SIM cards, memory cards and discs.\n• Tape battery terminals and never open or crush devices.\n"
            "• Keep swollen or leaking batteries separate and mention them in the description.\n• Bundle cables and pack fragile screens safely.\n\n"
            "Tell me which device (phone, laptop, TV, fridge...) and I'll give specific steps.")


def a_data_wipe(q):
    return ("**Protecting your data before handing over a device**\n"
            "1. Back up what you want to keep.\n2. Sign out of Google / Apple / Microsoft accounts and switch off *Find My* / activation lock.\n"
            "3. Encrypt the storage (laptops: BitLocker or FileVault), then run **Factory reset / Reset this PC → remove everything**.\n"
            "4. Remove SIM and memory cards; for old hard drives use a secure-erase tool or remove the drive.\n\n"
            "EcoCollect doesn't wipe devices for you, so do this *before* the pickup.")


def a_battery_safety(q):
    return ("**Battery safety**\n"
            "• Never throw batteries in the household trash or fire, and never open, crush or puncture them.\n"
            "• Tape the terminals and store each battery separately in a non-metal container, in a cool dry place.\n"
            "• **Swollen, hot, smoking or leaking?** Stop using and charging it, move it away from anything flammable (outdoors on bare ground or in a metal or ceramic container is best), and mention it when you book.\n"
            "• If it catches fire, get away and call the fire service (**101**) or the emergency number **112**.\n"
            "Book a pickup under **Batteries**.")


def a_hazards(q):
    if q.subject:
        s = SUBJ[q.subject]
        return f"**Hazards of a {s.label}:** {s.hazard}"
    return ("**Why e-waste is hazardous**\n"
            "• **Lead** (solder, CRT glass) harms the nervous system and kidneys.\n• **Mercury** (some lamps and backlights) is toxic to the brain.\n"
            "• **Cadmium** (some batteries) damages the lungs and kidneys.\n• **Brominated flame retardants** in plastics can release toxic fumes when burnt.\n"
            "• **Lithium batteries** can overheat and cause fires.\n\nThese are only a risk when devices are broken, burnt or dumped - proper recycling handles them safely.")


def a_environment(q):
    return ("**Environmental impact of e-waste**\n"
            "• Dumped or burnt e-waste can leak heavy metals into soil and groundwater and release toxic smoke.\n"
            "• Informal recycling (open burning, acid baths) harms workers' health and the environment.\n"
            "• Recycling recovers metals like copper, gold, silver and aluminium, which reduces mining and saves energy and emissions.\n"
            "• India is among the world's largest e-waste generators, so collecting devices through authorised channels matters.\n"
            "Every verified EcoCollect pickup keeps devices out of the bin.")


def a_disposal(q):
    s = SUBJ.get(q.subject) if q.subject else None
    head = f"**Responsible disposal of a {s.label}**\n{s.dispose}\n\n" if s else "**Responsible disposal - the basics**\n"
    return (head + "• Don't put e-waste in household trash, burn it, or give it to unauthorised scrap dealers.\n• If it still works, reuse, donate or sell it first.\n"
            "• Otherwise hand it to an authorised collector or recycler - **book an EcoCollect pickup** and earn points.\n• Prepare the item first (back up, reset, tape battery terminals).")


def a_laws(q):
    return ("In India e-waste is governed by the **E-Waste (Management) Rules, 2022**, built around **Extended Producer Responsibility (EPR)**: producers and manufacturers must make sure their end-of-life products are collected and recycled, "
            "and refurbishers and recyclers must be registered with the authorities. Always hand e-waste to authorised channels. I can't give legal advice, so please check the latest text on the CPCB / MoEFCC websites.")


def a_reuse(q):
    return ("**Reuse before recycling**\n• If it still works, consider repairing, donating, selling or trading it in - that's better for the environment than recycling.\n"
            "• Otherwise book an EcoCollect pickup and set the condition honestly: *Working* items earn a higher points multiplier than *Damaged / Not working* ones.\n"
            "• Keep chargers and accessories with the device so the next user can use it.")


def a_recycling_process(q):
    return ("**What happens in e-waste recycling**\n1. Collection and transport\n2. Sorting and testing for reuse\n3. Manual dismantling - batteries, lamps and other hazardous parts come out first\n"
            "4. Shredding, then separating metals, plastics and glass with magnets, eddy currents and density methods\n5. Refining the recovered metals and safely treating the residues\n\n"
            "In EcoCollect, an agent collects your items and records the quantity, condition and weight; the app doesn't track what the recycler does afterwards.")


def a_reduce(q):
    return ("**Producing less e-waste**\n• Repair instead of replacing, and keep software updated so devices last longer.\n• Buy refurbished or durable products, and only what you need.\n"
            "• Look after batteries: avoid heat and fully draining them.\n• Use manufacturer or retailer take-back programmes, and EcoCollect pickups at end of life.")


# "more" answers that are not simply the same text again
def _with(subject):
    return lambda fn: (lambda q: fn(replace(q, subject=subject)))


# ----------------------------------------------------------------------------- intent registry
@dataclass
class Intent:
    id: str
    ask: str                    # sample question (also used as a suggestion chip)
    answer: object
    phrases: list = field(default_factory=list)
    words: list = field(default_factory=list)
    more: object = None
    related: list = field(default_factory=list)
    offer: tuple = None         # (intent id, sentence) - closing offer; a later "yes" runs that intent
    subject_sensitive: bool = False
    p_stems: list = field(default_factory=list)
    w_stems: set = field(default_factory=set)


def I(id, ask, answer, phrases=(), words=(), more=None, related=(), offer=None, subject=False):
    return Intent(id, ask, answer, list(phrases), list(words), more, list(related), offer, subject)


INTENTS = [
    I("about_app", "What is EcoCollect?", a_about_app,
      ["what is ecocollect", "about ecocollect", "tell me about ecocollect", "about this website", "about this app", "what is this website", "what is this app", "what does ecocollect do", "explain ecocollect", "what is this platform", "about this platform", "what is eco collect", "what is this site"],
      ["ecocollect", "website", "platform"], more=a_features, related=["features", "book_steps", "roles"],
      offer=("features", "Would you like a quick tour of the features?")),
    I("features", "What features does EcoCollect have?", a_features,
      ["what features", "list of features", "main features", "what can i do on", "what can i do here", "what modules", "modules of", "all features", "what does the website offer", "what services", "features of ecocollect", "features of the website", "features of this"],
      ["feature", "module", "service", "functionality"], more=a_roles, related=["user_dashboard", "points_how", "qr_info"]),
    I("roles", "What are the different roles?", a_roles,
      ["different roles", "user roles", "who can use", "types of users", "types of accounts", "what roles", "user types", "login roles", "role of agent", "role of admin", "kinds of accounts", "kinds of users", "who are the users"],
      ["role", "stakeholder"], more=a_account, related=["user_dashboard", "agent_dashboard", "admin_dashboard"]),
    I("user_dashboard", "What does the user dashboard show?", a_user_dashboard,
      ["user dashboard", "customer dashboard", "my dashboard", "user pages", "user menu", "user panel", "user module", "user side", "pages for user", "sidebar menu", "what is on the dashboard", "home page"],
      ["dashboard", "sidebar", "menu"], related=["book_steps", "track_pickup", "redeem_how"]),
    I("agent_dashboard", "What does the agent dashboard do?", a_agent_dashboard,
      ["agent dashboard", "pickup agent dashboard", "agent pages", "agent panel", "agent module", "agent side", "agent menu", "what can an agent do", "agent features", "what does the agent see", "agent view", "agent portal", "what does an agent do", "role of an agent"],
      ["agent"], more=a_qr_agent, related=["qr_agent", "admin_agents", "status_flow"]),
    I("admin_dashboard", "What can the admin do?", a_admin_dashboard,
      ["admin dashboard", "admin panel", "admin pages", "admin module", "admin side", "admin features", "what can the admin do", "what can admin do", "admin menu", "admin portal", "what does the admin do", "role of the admin"],
      ["admin", "administrator"], more=a_admin_agents, related=["admin_agents", "admin_manual", "admin_analytics"]),
    I("account", "How do I create an account or log in?", a_account,
      ["create account", "create an account", "sign up", "signup", "register", "log in", "login", "log into", "how to login", "forgot password", "forgot my password", "reset password", "reset my password", "change password", "password reset", "cannot login", "cant login", "unable to login"],
      ["register", "password", "signin", "registration"], related=["roles", "book_steps"]),
    I("book_steps", "How do I book a pickup?", a_book_steps,
      ["how to book", "how do i book", "book a pickup", "book pickup", "schedule a pickup", "schedule pickup", "request a pickup", "request pickup", "arrange a pickup", "pickup steps", "booking steps", "booking process", "booking procedure", "steps to book", "how to schedule", "how can i book", "place a pickup", "new pickup", "create a pickup", "give my e-waste", "hand over my", "get my e-waste picked", "collect my e-waste", "pick up my", "book a collection", "make a booking"],
      ["book", "booking", "schedule"], more=a_booking_details, related=["booking_details", "qr_info", "points_how"],
      offer=("points_how", "Would you like to know how the points are calculated?")),
    I("booking_details", "What details do I need to give while booking?", a_booking_details,
      ["booking form", "booking details", "what details", "what information", "what do i need to book", "fields in the form", "time slot", "time slots", "available slots", "pickup slots", "max quantity", "how many items", "maximum items", "booking limits", "booking requirements", "what do i fill", "what to fill"],
      ["slot", "quantity", "form"], related=["book_steps", "accepted_items", "pickup_time"]),
    I("coverage", "Which areas do you serve?", a_coverage,
      ["which areas", "what areas", "service area", "service areas", "which locations", "which city", "which cities", "do you serve", "do you pick up from", "available in my area", "coverage area", "outside hyderabad", "other city", "my location", "my area", "areas covered", "pick up from my"],
      ["area", "city", "hyderabad", "coverage"], related=["book_steps", "pickup_time"]),
    I("ai_identify", "How does the AI photo identification work?", a_ai_identify,
      ["identify with ai", "ai identification", "photo identification", "upload a photo", "upload photo", "scan my item", "image recognition", "ai photo", "ai check", "ai category", "identify my item", "photo upload", "detect e-waste", "identify e-waste"],
      ["photo", "picture", "image"], related=["points_bonus", "book_steps"]),
    I("qr_info", "What is the pickup QR code?", a_qr_info,
      ["qr code", "my qr", "pickup qr", "where is my qr", "find my qr", "lost my qr", "show qr", "qr not working", "what is the qr", "what is qr", "how does qr work", "use qr", "download qr", "qr scan", "scan qr", "qr verification"],
      ["qr", "barcode"], more=a_qr_more, related=["qr_agent", "status_flow", "points_when"],
      offer=("qr_agent", "Want to know how the agent verifies the QR code?")),
    I("qr_agent", "How does an agent verify a pickup with the QR?", a_qr_agent,
      ["agent verify", "verify pickup", "verify a pickup", "verifying pickup", "agent scan", "verify qr", "qr verification agent", "how does the agent verify", "how agent verifies", "pickup verification", "verification process", "complete a pickup", "complete pickup", "how to complete", "verify and credit", "scan the qr"],
      ["verify", "verification", "verified"], more=a_admin_manual, related=["points_when", "admin_manual", "status_flow"]),
    I("status_flow", "What do the pickup statuses mean?", a_status_flow,
      ["pickup status", "pickup statuses", "what does pending mean", "what does approved mean", "what does assigned mean", "in progress mean", "pickup workflow", "pickup flow", "workflow", "life cycle", "lifecycle", "stages of pickup", "what happens after booking", "after i book", "what happens next", "pickup process", "how does the pickup work", "how does it work", "how it works", "process flow", "what happens after i book"],
      ["status", "pending", "approved", "assigned", "workflow", "stage"], more=a_track_pickup, related=["track_pickup", "cancel_pickup", "qr_info"]),
    I("track_pickup", "How can I track my pickup?", a_track_pickup,
      ["track my pickup", "track pickup", "track my request", "check pickup status", "where is my pickup", "see my pickups", "pickup history", "view history", "my history", "past pickups", "previous pickups", "see my requests"],
      ["track", "history"], more=a_status_flow, related=["status_flow", "cancel_pickup", "my_pickups"]),
    I("cancel_pickup", "Can I cancel a pickup?", a_cancel_pickup,
      ["cancel pickup", "cancel my pickup", "cancel a pickup", "cancel request", "cancel my request", "cancel booking", "cancel my booking", "delete my pickup", "delete pickup", "remove my booking", "undo booking", "withdraw request"],
      ["cancel", "cancellation"], more=a_status_flow, related=["status_flow", "book_steps"],
      offer=("book_steps", "Would you like the steps to book a new pickup?")),
    I("pickup_time", "When will the agent come?", a_pickup_time,
      ["when will the agent", "when will you come", "when will my pickup", "how long does it take", "how soon", "how long will it take", "arrival time", "when will it be collected", "when do you collect", "waiting time", "how quickly", "pickup time", "same day pickup", "when will someone", "when will they come"],
      ["eta", "arrive", "arrival"], more=a_status_flow, related=["status_flow", "booking_details"]),
    I("pricing", "Does the pickup cost anything?", a_pricing,
      ["pickup charge", "pickup charges", "pickup fee", "is it free", "is the pickup free", "any charges", "does it cost", "delivery charge", "service charge", "how much does it cost", "cost of pickup", "pickup cost", "is pickup free", "free of cost", "do i have to pay", "price of pickup"],
      ["free", "charge", "fee", "cost", "price"], related=["points_how", "redeem_how"]),
    I("contact", "How do I contact support?", a_contact,
      ["contact support", "customer care", "customer support", "helpline", "help desk", "contact admin", "contact the admin", "complaint", "report a problem", "raise a ticket", "talk to someone", "speak to a human", "human support", "need support", "technical support", "report an issue"],
      ["support", "helpdesk", "grievance"], related=["features", "status_flow"]),
    I("points_how", "How are reward points calculated?", a_points_how,
      ["how are points calculated", "how do points work", "points calculation", "calculate points", "how many points will i get", "how do i earn points", "earn points", "earn reward", "reward rules", "points formula", "point system", "points system", "reward system", "how to get points", "how are rewards calculated", "how many points do i get", "how are rewards given", "reward points", "ewaste points", "get reward", "how are points", "how is the reward"],
      ["points", "reward", "earn"], more=a_points_rates, related=["points_rates", "points_bonus", "redeem_how"],
      offer=("redeem_how", "Want to see how to redeem your points?")),
    I("points_rates", "How many points does each category give?", a_points_rates,
      ["points per item", "points for", "points per category", "base points", "how many points for", "how many points does", "points does a", "points for a", "points for my", "points value", "worth in points", "category points", "points per kg", "how much is a", "how many points per", "points are given for"],
      ["worth"], more=a_points_bonus, related=["points_how", "points_bonus"], subject=True),
    I("points_bonus", "Are there any bonus points?", a_points_bonus,
      ["bonus points", "extra points", "any bonus", "bulk bonus", "ai bonus", "verified bonus", "ai match bonus", "bonus for", "additional points", "more points", "get more points", "maximise points", "maximize points"],
      ["bonus", "extra"], more=a_points_when, related=["points_how", "points_when"]),
    I("points_when", "When do I receive my points?", a_points_when,
      ["when do i get my points", "when will i get points", "when do i receive", "when are points credited", "points credited", "points credit", "points not credited", "didnt get my points", "points not received", "instant reward", "instant points", "when are points added", "points added", "points delay", "reward not received", "missing points", "points missing"],
      ["credited", "instantly"], more=a_qr_agent, related=["qr_agent", "points_history", "redeem_how"]),
    I("redeem_how", "How do I redeem my points?", a_redeem_how,
      ["redeem points", "redeem my points", "redeem reward", "redeem a reward", "redeeming", "use my points", "spend my points", "spend points", "claim reward", "claim my reward", "rewards store", "reward store", "how to redeem", "how do i redeem", "redemption process", "redemption code", "reward code", "get my reward"],
      ["redeem", "redemption", "redeeming"], more=a_rewards_catalog, related=["rewards_catalog", "redeem_status", "points_history"],
      offer=("rewards_catalog", "Shall I show you which rewards are available?")),
    I("rewards_catalog", "What rewards can I get?", a_rewards_catalog,
      ["what rewards", "which rewards", "available rewards", "reward catalog", "reward list", "list of rewards", "what can i redeem", "what rewards can i", "rewards can i redeem", "which rewards can i", "what can i get", "what can i buy", "what gifts", "reward options", "rewards available", "show rewards", "reward items", "vouchers", "what can i claim"],
      ["catalog", "voucher", "gift", "recharge"], more=a_redeem_how, related=["redeem_how", "points_how"]),
    I("redeem_status", "What do the redemption statuses mean?", a_redeem_status,
      ["redemption status", "redemption statuses", "issued fulfilled", "reward status", "is my reward delivered", "redemption cancelled", "refund points", "points refund", "reward delivered", "when will i get my reward", "fulfilled"],
      ["fulfilled", "refund", "issued"], related=["redeem_how", "points_history"]),
    I("points_history", "Where can I see my points history?", a_points_history,
      ["points history", "reward history", "points transactions", "transaction history", "points activity", "see my points history", "ledger", "points statement", "points log", "where can i see my points"],
      ["transaction", "statement", "ledger"], related=["my_points", "redeem_how"]),
    I("my_points", "How many points do I have?", a_my_points,
      ["my points", "my balance", "my reward points", "how many points do i have", "points do i have", "my current points", "points balance", "check my points", "my wallet", "how many points i have", "what is my balance", "my total points", "current balance", "point balance", "how many points have i"],
      ["balance", "wallet"], related=["rewards_catalog", "redeem_how"]),
    I("my_pickups", "What is the status of my pickups?", a_my_pickups,
      ["my pickups", "my requests", "my bookings", "my orders", "status of my pickup", "status of my request", "status of my booking", "what is the status of my", "latest pickup", "recent pickups", "my latest booking", "my active pickups", "pickup number", "pickup id", "status of pickup", "show my pickups", "check my pickup", "where is my order"],
      [], related=["status_flow", "track_pickup"]),
    I("admin_manual", "What is Manual Pickup Completion?", a_admin_manual,
      ["manual completion", "manual pickup completion", "complete manually", "complete without qr", "qr unavailable", "qr could not be scanned", "qr not scanning", "qr cannot be scanned", "no qr", "without qr", "qr scan failed", "qr scanner not working", "manually complete"],
      ["manual", "manually", "fallback"], related=["qr_agent", "admin_dashboard"]),
    I("admin_agents", "How does the admin manage agents?", a_admin_agents,
      ["manage agents", "agent management", "create agent", "add agent", "add an agent", "new agent", "register agent", "create an agent", "deactivate agent", "activate agent", "inactive agent", "disable agent", "reset agent password", "assign agent", "assign a pickup", "assign pickups", "how many agents", "number of agents", "more agents", "edit agent", "agent account", "agent accounts", "agent login", "agent credentials", "unique login"],
      ["deactivate", "inactive"], more=a_admin_manual, related=["admin_dashboard", "agent_dashboard"]),
    I("admin_analytics", "What does the analytics page show?", a_admin_analytics,
      ["analytics", "analytics page", "reports", "statistics", "charts", "graphs", "admin analytics", "kg collected", "completion rate", "performance report", "dashboard charts", "insights"],
      ["analytic", "statistic", "chart", "report"], related=["admin_dashboard", "admin_rewards"]),
    I("admin_rewards", "How does the admin manage rewards?", a_admin_rewards,
      ["reward management", "manage rewards", "rewards management", "change reward rules", "edit reward rules", "edit rewards", "add a reward", "add reward", "award points", "deduct points", "reward settings", "change points", "update the catalog", "reward catalog admin", "adjust points"],
      [], related=["points_how", "admin_dashboard"]),
    I("unsupported", "Can I reschedule a pickup?", a_unsupported,
      [k for keys, _ in UNSUPPORTED for k in keys],
      ["reschedule", "gps", "sms", "whatsapp", "referral", "leaderboard", "subscription", "cash", "payment", "money", "expire", "expiry", "notification"], related=["features", "cancel_pickup"]),
    # ---- general e-waste knowledge
    I("what_is_ewaste", "What is e-waste?", a_what_is_ewaste,
      ["what is e-waste", "what is ewaste", "what is e waste", "what is electronic waste", "define e-waste", "meaning of e-waste", "e-waste meaning", "e waste meaning", "what counts as e-waste", "what is considered e-waste", "examples of e-waste", "types of e-waste", "ewaste definition", "what are electronic wastes", "what is meant by e-waste"],
      ["ewast", "e-waste", "electronic"], more=a_accepted_items, related=["accepted_items", "hazards", "environment"],
      offer=("accepted_items", "Would you like to know which items EcoCollect collects?")),
    I("accepted_items", "What items can I give for recycling?", a_accepted_items,
      ["what items", "which items", "what can i recycle", "what can i give", "can i give", "can i recycle", "can i hand over", "do you accept", "do you take", "do you collect", "items accepted", "accepted items", "what do you collect", "what e-waste do you", "categories", "which categories", "what categories", "can i submit", "is it accepted", "can i book a pickup for", "e-waste categories", "types of items", "accept my"],
      ["accept", "category", "eligible"], more=a_prepare, related=["book_steps", "prepare", "points_rates"], subject=True),
    I("prepare", "How do I prepare my device for recycling?", a_prepare,
      ["prepare my", "prepare a", "prepare the", "how to prepare", "how do i prepare", "before recycling", "before giving", "before handing over", "before the pickup", "before pickup", "get ready", "pack my", "how to pack", "pack for pickup", "what should i do before", "preparation", "ready for pickup", "ready for recycling", "device preparation", "tips for recycling", "recycling tips", "recycling guidelines", "recycling guideline"],
      ["prepare", "preparation", "pack", "guideline"], more=a_data_wipe, related=["data_wipe", "battery_safety", "book_steps"],
      offer=("data_wipe", "Would you like tips on wiping your personal data as well?"), subject=True),
    I("data_wipe", "How do I wipe my data before recycling?", a_data_wipe,
      ["wipe data", "wipe my data", "erase data", "erase my data", "delete my data", "delete data", "factory reset", "reset my phone", "reset my laptop", "personal data", "my data safe", "data safety", "data privacy", "data security", "protect my data", "privacy", "remove my data", "format my", "secure erase", "hard drive data", "data leak", "private information", "data on my"],
      ["wipe", "erase", "privacy", "reset", "backup"], more=a_prepare, related=["prepare", "hazards"]),
    I("battery_safety", "How do I handle a swollen or damaged battery?", a_battery_safety,
      ["swollen battery", "bulging battery", "leaking battery", "damaged battery", "battery safety", "battery fire", "battery caught fire", "battery overheating", "battery hot", "battery explode", "battery explosion", "dispose battery", "dispose of battery", "dispose a battery", "dispose of a battery", "throw battery", "old battery", "dead battery", "safe battery", "power bank safe", "puffed battery", "battery swelling", "battery risk", "battery danger"],
      ["swollen", "bulging", "leaking", "puffed", "swelling", "explode", "explosion", "overheat"], more=_with("battery")(a_hazards), related=["prepare", "hazards", "disposal"],
      offer=("disposal", "Want to know how to dispose of batteries through EcoCollect?")),
    I("hazards", "Why is e-waste hazardous?", a_hazards,
      ["why is e-waste hazardous", "e-waste hazards", "ewaste hazards", "hazardous materials", "toxic materials", "toxic chemicals", "harmful chemicals", "is e-waste harmful", "is it dangerous", "is it toxic", "is it hazardous", "dangerous chemicals", "health effects", "health risks", "health hazards", "heavy metals", "what is toxic", "what is dangerous", "harmful effects", "poisonous", "is e-waste dangerous", "hazard of", "hazards of", "danger of"],
      ["hazard", "hazardous", "toxic", "lead", "mercury", "cadmium", "harmful", "dangerous", "poison", "radiation"], more=a_environment, related=["environment", "battery_safety", "disposal"],
      offer=("environment", "Would you like to hear how e-waste affects the environment?"), subject=True),
    I("environment", "How does e-waste affect the environment?", a_environment,
      ["environmental impact", "impact on environment", "affect the environment", "effect on environment", "environment impact", "why recycle", "why should i recycle", "benefits of recycling", "recycling benefits", "importance of recycling", "why is recycling important", "pollution", "landfill", "soil and water", "climate", "global warming", "carbon", "how does e-waste affect", "green", "sustainable", "sustainability", "save the planet", "burning e-waste", "burn e-waste"],
      ["environment", "environmental", "pollution", "landfill", "nature", "planet", "ecosystem"], more=a_recycling_process, related=["hazards", "disposal", "recycling_process"]),
    I("disposal", "How do I dispose of e-waste responsibly?", a_disposal,
      ["how to dispose", "how do i dispose", "dispose of", "disposal of", "responsible disposal", "proper disposal", "safe disposal", "throw away", "throw out", "get rid of", "dump", "dispose e-waste", "dispose my", "where to dispose", "what to do with old", "what should i do with my old", "old electronics", "old phone", "old laptop", "old devices", "dispose safely", "dispose it", "recycle my", "how to recycle", "how do i recycle", "recycle e-waste", "recycle electronics", "responsible recycling"],
      ["dispose", "disposal", "recycle", "recycling", "discard"], more=a_reuse, related=["book_steps", "reuse", "laws"],
      offer=("book_steps", "Shall I walk you through booking an EcoCollect pickup?"), subject=True),
    I("laws", "What are the e-waste laws in India?", a_laws,
      ["e-waste rules", "ewaste rules", "e-waste law", "e-waste laws", "e-waste management rules", "extended producer responsibility", "legal requirement", "is it illegal", "government rules", "government regulations", "cpcb", "regulation", "e waste rules", "india rules", "rules in india", "laws in india", "legal to throw"],
      ["epr", "law", "legal", "legislation", "regulation", "illegal", "government", "cpcb"], more=a_disposal, related=["disposal", "environment"]),
    I("reuse", "Should I repair or donate instead of recycling?", a_reuse,
      ["repair or recycle", "should i repair", "can it be repaired", "repair my", "donate my", "donate old", "donate electronics", "sell old", "sell my old phone", "reuse", "refurbish", "refurbished", "second hand", "second-hand", "give away", "trade in", "trade-in", "still working", "still works", "extend life", "extend the life"],
      ["repair", "donate", "reuse", "refurbish", "resell"], more=a_reduce, related=["disposal", "reduce"]),
    I("recycling_process", "What happens to e-waste after it is collected?", a_recycling_process,
      ["recycling process", "what happens to e-waste", "what happens after collection", "what happens to my device", "what happens to the items", "how is e-waste recycled", "how does recycling work", "how is it recycled", "how are devices recycled", "where does it go", "where does e-waste go", "recycling steps", "what happens to my e-waste", "what happens to the e-waste", "what happens to my ewaste", "dismantling", "after collection", "materials recovered", "what do recyclers do", "recycling centre", "recycling center", "recovered"],
      ["dismantle", "shred", "recovery", "extract"], more=a_hazards, related=["environment", "hazards"]),
    I("reduce", "How can I reduce my e-waste?", a_reduce,
      ["reduce e-waste", "reduce my e-waste", "reduce waste", "produce less", "generate less", "make devices last longer", "extend battery life", "buy less", "reduce electronic waste", "avoid e-waste", "minimise e-waste", "minimize e-waste", "use devices longer", "less e-waste", "prevent e-waste", "take-back", "take back"],
      ["reduce", "minimise", "minimize", "avoid", "prevent", "longevity"], more=a_reuse, related=["reuse", "disposal"]),
    I("identity", "Who are you?", a_identity,
      ["who are you", "what are you", "your name", "what is your name", "are you a bot", "are you human", "are you a robot", "are you real", "who made you", "who created you", "are you ai", "tell me about yourself", "introduce yourself", "what should i call you", "ecobot"],
      ["ecobot", "chatbot", "yourself"], related=["capabilities", "about_app"]),
    I("capabilities", "What can you help me with?", a_capabilities,
      ["what can you do", "what can you help", "how can you help", "can you help me", "help me", "what do you know", "what can i ask", "what should i ask", "how can i use you", "your features", "your capabilities", "what are you able", "i need help", "need some help", "give me some ideas", "show me what you can do", "how do you work", "options"],
      ["help", "assist", "capability"], related=["about_app", "book_steps", "prepare"]),
]
# small-talk intents (recognised directly, not by keyword scoring)
for _id, _ask, _fn in (("greeting", "Hello", a_greeting), ("how_are_you", "How are you?", a_how_are_you), ("thanks", "Thanks", a_thanks),
                       ("bye", "Bye", a_bye), ("ack", "Okay", a_ack)):
    INTENTS.append(I(_id, _ask, _fn))
SMALL_TALK = {"greeting", "how_are_you", "thanks", "bye", "ack"}
BY_ID = {i.id: i for i in INTENTS}
SCORED = [i for i in INTENTS if i.id not in SMALL_TALK]

_DF = {}
for _i in SCORED:
    _i.p_stems = list(dict.fromkeys(pstr(p) for p in _i.phrases))
    _i.w_stems = {stem(w) for w in _i.words}
    for _w in {w for p in _i.p_stems for w in p.split()} | _i.w_stems:
        _DF[_w] = _DF.get(_w, 0) + 1
VOCAB = sorted(set(_DF) | {w for w, _ in SUBJ_WORDS})


def word_weight(w):
    return min(3.0, 0.8 + math.log(len(SCORED) / _DF.get(w, 1)))
