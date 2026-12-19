import os
import hashlib
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright

USER = os.environ["AURION_USER"]
PASS = os.environ["AURION_PASS"]

def format_ics_date(ms):
    dt = datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc)
    return dt.strftime("%Y%m%dT%H%M%SZ")

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(timezone_id="Europe/Paris", locale="fr-FR")
    page = context.new_page()
    page.goto("https://web.isen-ouest.fr/webAurion/", wait_until="domcontentloaded", timeout=60000)

    # Connexion
    page.fill("input[name='username'], input[type='text']", USER)
    page.fill("input[name='password'], input[type='password']", PASS)
    page.click("button[type='submit'], input[type='submit']")
    page.wait_for_load_state("networkidle")

    # Ouvre "Mon planning (apprenant)"
    page.locator("span.ui-menuitem-text", has_text="Mon planning").first.evaluate("el => el.closest('a').click()")
    page.wait_for_selector(".fc-view")
    page.wait_for_timeout(2500)

    # Recule d'une semaine pour garantir la récupération de la semaine en cours
    if page.locator(".fc-prev-button").is_visible():
        page.click(".fc-prev-button")
        page.wait_for_timeout(2000)

    # Récupère les événements sur 13 semaines (semaine précédente/actuelle + 12 suivantes)
    all_events = {}
    for _ in range(13):
        events = page.evaluate("""() => {
            let res = [];
            if (window.jQuery) {
                jQuery('.fc').each(function() {
                    let ev = jQuery(this).fullCalendar('clientEvents');
                    if (ev && ev.length) res = ev;
                });
            }
            return res.map(e => ({
                id: e.id || null,
                title: e.title || 'Cours ISEN',
                start: e.start ? e.start.valueOf() : null,
                end: e.end ? e.end.valueOf() : null
            }));
        }""")
        for ev in events:
            if ev["start"]:
                # Clé unique stable pour éviter les doublons entre semaines
                unique_key = str(ev["id"]) if ev["id"] else f"{ev['start']}_{ev['title']}"
                all_events[unique_key] = ev
        page.click(".fc-next-button")
        page.wait_for_timeout(2000)

    browser.close()

# Génération du fichier .ics
lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//WebAurion ISEN Sync//FR",
    "CALSCALE:GREGORIAN"
]

now_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

for key, ev in sorted(all_events.items(), key=lambda x: x[1]["start"]):
    start = ev["start"]
    end = ev["end"] or (start + 3600000)
    title = ev["title"].replace("\n", " - ").replace("\r", "")
    uid_hash = hashlib.md5(key.encode("utf-8")).hexdigest()
    lines.extend([
        "BEGIN:VEVENT",
        f"UID:aurion-{uid_hash}@isen-ouest.fr",
        f"DTSTAMP:{now_str}",
        f"DTSTART:{format_ics_date(start)}",
        f"DTEND:{format_ics_date(end)}",
        f"SUMMARY:{title}",
        "END:VEVENT"
    ])

lines.append("END:VCALENDAR")

with open("planning.ics", "w", encoding="utf-8") as f:
    f.write("\r\n".join(lines))
