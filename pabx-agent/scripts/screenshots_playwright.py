import os, sys
from playwright.sync_api import sync_playwright

SA_PW, ADMIN_PW = os.environ["SA_PW"], os.environ["ADMIN_PW"]
OUT = "/shots"
errors = []

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])

    def page():
        pg = b.new_page(viewport={"width": 1440, "height": 950})
        pg.on("console", lambda m: errors.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))
        return pg

    def snap(pg, name, full=True):
        pg.wait_for_timeout(1800)
        pg.screenshot(path=f"{OUT}/{name}.png", full_page=full)
        print("shot", name, flush=True)

    # ---------------- central super admin
    pg = page()
    pg.goto("http://localhost:3100")
    snap(pg, "sa_00_login", False)
    pg.fill('input[placeholder="Username"]', "admin")
    pg.fill('input[placeholder="Password"]', SA_PW)
    pg.click('button[type=submit]')
    pg.wait_for_selector("text=Every company")
    snap(pg, "sa_01_overview")
    pg.click("text=Companies"); snap(pg, "sa_02_companies")
    pg.click("text=Add company"); snap(pg, "sa_03_add_form")
    pg.click("text=Cancel")
    pg.click("a:has-text('upay')"); pg.wait_for_selector("text=All companies"); snap(pg, "sa_04_company_days")
    pg.click("button:has-text('Calls')"); snap(pg, "sa_05_company_calls")
    pg.click("button:has-text('Pricing and settings')"); snap(pg, "sa_06_company_pricing")
    pg.click("button:has-text('Health')"); snap(pg, "sa_07_company_health")
    pg.click("text=Statements"); snap(pg, "sa_08_statements")
    pg.click("text=Alerts"); snap(pg, "sa_09_alerts")
    pg.click("text=Settings"); snap(pg, "sa_10_settings")

    # ---------------- company admin panel
    pg2 = page()
    pg2.goto("http://localhost:3006")
    pg2.fill('input[type=password]', ADMIN_PW)
    pg2.click('button[type=submit]')
    pg2.wait_for_selector("text=Dashboard")
    nav = pg2.inner_text(".sidebar")
    print("COMPANY SIDEBAR:", nav.replace("\n", " | "), flush=True)
    snap(pg2, "co_01_dashboard")
    pg2.click("text=Calls & Usage"); pg2.wait_for_selector("text=Talk time"); snap(pg2, "co_02_usage")
    first = pg2.locator("table").nth(1).locator("tbody tr").first
    first.click(); snap(pg2, "co_03_usage_detail")
    pg2.click("text=Make Calls"); snap(pg2, "co_04_make_calls")
    pg2.click("text=Settings"); snap(pg2, "co_05_settings")
    body_text = ""
    for tab in ("Dashboard", "Collected Leads", "Calls & Usage", "Make Calls", "Settings"):
        pg2.click(f".sidebar >> text={tab}")
        pg2.wait_for_timeout(1200)
        body_text += pg2.inner_text("main").lower() + "\n"
    bad = [w for w in ("cost", "usd", "price", "billing", "token", "gemini", "৳", "bdt") if w in body_text]
    print("COMPANY PAGES WORD SCAN, found:", bad or "none", flush=True)
    b.close()

print("CONSOLE/PAGE ERRORS:", errors or "none")
