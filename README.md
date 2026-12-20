# EcoCollect - Smart E-Waste Pickup with Instant Rewards (Streamlit)

Roles: **User** (book pickups, QR code, rewards store, AI recycling assistant), **Pickup Agent** (own assigned pickups, QR verification),
**Admin** (pickup management, **dynamic agent management**, analytics, rewards management).

## Run on Windows (Command Prompt)
1. Install **Python 3.10+** from https://www.python.org (tick *Add python.exe to PATH*).
2. Extract the ZIP, open **Command Prompt** in the extracted `ecocollect` folder (type `cmd` in the folder's address bar), then:
   ```
   setup_windows.bat
   run_windows.bat
   ```
   The app opens at http://localhost:8501. (`setup_windows.bat` creates `.venv`, installs the packages and copies `.streamlit\secrets.toml.example` to `secrets.toml`.)

Manual alternative in CMD:
```
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```
**No API key or Google Maps key is needed.** Everything, including the chatbot, works offline after installation.

**Demo logins** (change before real use): `admin@ecocollect.com / admin123`, `agent@ecocollect.com / agent123`, `agent2@ecocollect.com / agent123`.
Customers register on the *Create account* tab. Create more agents any time in **Admin → Agents**.
**Upgrading from v2:** keep your `data` folder - the database upgrades itself on first start (existing users, pickups, points, rewards and agents are kept).

## What's new in this version
1. **EcoBot - a real recycling chatbot (User → AI Assistant).** API-free, local knowledge base. Understands natural wording and typos, greetings and thanks,
   follow-ups ("what about laptops?", "tell me more", "yes"), knows the website (booking steps, QR, statuses, rewards, all three dashboards, FAQs), reads the
   *live* reward rules and catalog, can tell a user their own points and pickup status, answers general e-waste questions (preparation, data wiping, battery safety,
   hazards, disposal, environment, India's E-Waste Rules), and says honestly when a feature does not exist. Chat history is saved per user. No API-key warning anywhere.
   *Optional:* set `ANTHROPIC_API_KEY` **and** `ECOCOLLECT_AI_CHAT = "true"` in `.streamlit\secrets.toml` to let Claude phrase answers (falls back to the local engine on any error).
2. **Agent dashboard simplified.** Route optimisation, Google Maps configuration, coordinates, distance and ETA are gone. *My Pickups* shows only pickups assigned
   to the signed-in agent (ID, customer, phone, address, date/slot, category, brand, quantity, condition, description, status) with *View details*, *Start pickup* and
   *Verify QR & complete*. *Verify (QR)* keeps scan / upload / type-code, actual quantity-condition-weight, instant points. *My Account* lets agents change their password.
3. **Dynamic agents (Admin → Agents).** Create any number of agents (name, login ID = email or username, phone, service area, vehicle, password), edit them,
   activate/deactivate, reset passwords. Passwords are salted PBKDF2 hashes. New agents can log in immediately; inactive agents cannot log in (an open session ends on its next
   action) and cannot receive pickups. Pickup assignment lists only active agents from the database. If an agent is deactivated, their open pickups can be reassigned.
4. **Manual Pickup Completion (QR unavailable)** replaces the old wording, with an explanation. It requires quantity, condition, **actual weight**, a **note** and a
   confirmation tick; it completes the pickup and awards points **once** (a completed pickup can never be completed or rewarded again).
5. Everything else is unchanged: registration/login, booking, QR, history, rewards store and redemption, points ledger, analytics, reward rules and catalog.

## Folder structure
`app.py` · `core/` (db, auth, **agents**, pickups workflow, rewards, qr, ai, **assistant** + **knowledge**) · `views/` (user, **chat**, agent, admin, **admin_agents**, admin_rewards) ·
`tests/` · `data/` (auto-created database + photos; keep it when upgrading).

## Rewards (as implemented)
`points = base × quantity × condition multiplier + bulk bonus + AI-match bonus + verified-pickup (QR) bonus`. Defaults: base Mobiles 100, Laptops 150, Batteries 40,
Charger & Cables 20, Electronics 120, Others 30; Working ×1.2, Used ×1.0, Damaged ×0.8; AI +10, QR +10, bulk +25 from 5 items. Admins can change all of it.
Points are credited instantly and once, when the agent verifies the QR (or an admin completes manually, without the QR bonus).

## Optional settings (`.streamlit\secrets.toml` or environment variables)
`ANTHROPIC_API_KEY` (photo identification when booking; the user simply picks a category without it) · `ECOCOLLECT_AI_CHAT` (`true` = Claude phrases chatbot answers) ·
`QR_SECRET` (signs QR codes; otherwise generated once in `data/qr_secret.key`). Restart the app after editing.

## Notes
- The "Open address in Google Maps" link on pickup details is a plain web link to a map search; it needs no key and does no route calculation.
- Old columns (`lat`, `lon`, `geo_*`) remain in the database so no data is lost; they are no longer used.
- Time slots are informational; there is no live agent tracking, e-mail/SMS notification, booking edit/reschedule, or cash payment (the chatbot says so if asked).

## Tests
```
.venv\Scripts\activate
python tests\run_all.py
```
runs `test_core_flow.py` (workflow, QR, rewards, migration from an old database), `test_agents.py` (dynamic agents, inactive accounts, assignment, completion),
`test_chatbot.py` (understanding, context, live data, honesty), `ui_smoke.py` (every page of every role in real Streamlit) and `ui_apptest.py` (real forms and buttons end to end).
Not covered by automated tests (needs a real browser): camera QR scanning, the photo-upload widget and visual layout / appearance on different screens.
