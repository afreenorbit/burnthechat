"""Record the actual Halfspace interface for the product walkthrough.

Run the app at http://127.0.0.1:8000, then run this script from the repo root.
The configured server handles OpenUI generation; no key is stored here.
"""

import time
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
RAW.mkdir(exist_ok=True)

FILM_CSS = """
#film-card{position:fixed;inset:0;z-index:99999;display:flex;align-items:center;
  pointer-events:none;opacity:0;transition:opacity .55s ease;
  background:radial-gradient(circle at 78% 38%,#3d7746 0,transparent 25%),
  linear-gradient(115deg,#0d2119,#1b3828 68%,#183b28);color:white;
  font-family:Inter,'Segoe UI',Arial,sans-serif;overflow:hidden}
#film-card.visible{opacity:1}
#film-card:after{content:'';position:absolute;width:520px;height:520px;right:8%;top:12%;
  border:1px solid #c4f78b45;border-radius:50%;box-shadow:0 0 0 75px #c4f78b10,
  0 0 0 150px #c4f78b08}
#film-card .inner{position:relative;z-index:1;margin-left:8%;max-width:920px}
#film-card .mark{font-size:23px;letter-spacing:-1px;font-weight:800;margin-bottom:92px}
#film-card .mark em{font-style:normal;color:#c9f598}
#film-card .kicker{font-size:15px;letter-spacing:3px;text-transform:uppercase;color:#c9f598;
  font-weight:800;margin-bottom:22px}
#film-card h1{font-size:clamp(65px,6vw,104px);line-height:.99;letter-spacing:-5px;
  font-weight:800;margin:0 0 25px;text-transform:none}
#film-card p{font-size:23px;line-height:1.35;color:#d9eadc;max-width:720px;margin:0}
#film-card .rule{width:90px;height:6px;background:#c9f598;border-radius:6px;margin-top:40px}
#film-caption{position:fixed;z-index:99998;left:250px;bottom:25px;pointer-events:none;
  max-width:860px;padding:18px 25px 20px;background:#10251edc;color:#fff;
  border:1px solid #e4fce137;border-radius:14px;box-shadow:0 12px 34px #122e2340;
  font-family:Inter,'Segoe UI',Arial,sans-serif;opacity:0;transform:translateY(14px);
  transition:opacity .35s ease,transform .35s ease;backdrop-filter:blur(12px)}
#film-caption.visible{opacity:1;transform:translateY(0)}
#film-caption .kicker{font-size:11px;letter-spacing:2px;text-transform:uppercase;
  color:#c9f598;font-weight:800;margin-bottom:7px}
#film-caption .line{font-size:28px;letter-spacing:-.8px;font-weight:750;line-height:1.15}
"""


def hold(page, seconds):
    page.wait_for_timeout(round(seconds * 1000))


def card(page, kicker, headline, detail, seconds):
    page.evaluate(
        """([k,h,d]) => {const c=document.querySelector('#film-card');
        c.querySelector('.kicker').textContent=k;c.querySelector('h1').textContent=h;
        c.querySelector('p').textContent=d;c.classList.add('visible');
        document.querySelector('#film-caption').classList.remove('visible')}""",
        [kicker, headline, detail],
    )
    hold(page, seconds)


def reveal(page):
    page.evaluate("document.querySelector('#film-card').classList.remove('visible')")
    hold(page, 0.65)


def caption(page, kicker, headline):
    page.evaluate(
        """([k,h]) => {const c=document.querySelector('#film-caption');
        c.querySelector('.kicker').textContent=k;c.querySelector('.line').textContent=h;
        c.classList.add('visible')}""",
        [kicker, headline],
    )


started = time.monotonic()
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome", headless=True, args=["--no-proxy-server"])
    context = browser.new_context(
        viewport={"width": 1440, "height": 810},
        device_scale_factor=1,
        record_video_dir=str(RAW),
        record_video_size={"width": 1440, "height": 810},
        reduced_motion="no-preference",
    )
    page = context.new_page()
    page.goto("http://127.0.0.1:8000/", wait_until="domcontentloaded", timeout=15000)
    page.locator("[data-featured-demo]").first.wait_for(timeout=15000)
    page.add_style_tag(content=FILM_CSS)
    page.evaluate(
        """() => {document.body.insertAdjacentHTML('beforeend',
        '<div id="film-card"><div class="inner"><div class="mark">halfspace<em>.</em></div><div class="kicker"></div><h1></h1><p></p><div class="rule"></div></div></div><div id="film-caption"><div class="kicker"></div><div class="line"></div></div>')}"""
    )

    card(page, "Football intelligence, made usable", "Your question.\nA working screen.",
         "Halfspace turns football research into interactive tools you can come back to.", 3.8)
    reveal(page)
    caption(page, "The problem", "Research should lead to a decision, not another text wall.")
    hold(page, 2.8)

    page.locator("[data-featured-demo]").first.click()
    page.get_by_text("OPENUI / INTERACTIVE DEMO").wait_for(timeout=15000)
    caption(page, "OpenUI workspace", "One objective becomes a complete recruitment plan.")
    hold(page, 3.1)

    caption(page, "Direct manipulation", "Move a priority. The shortlist recalculates.")
    slider = page.locator(".recruit-weights input").first
    slider.fill("5")
    page.get_by_text("Mikel Merino").first.wait_for(timeout=10000)
    hold(page, 3.9)

    caption(page, "Explainable scouting", "Select a candidate to compare real player profiles.")
    page.locator(".recruit-list button").first.click()
    page.get_by_role("tab", name="02 / Compare").wait_for(timeout=5000)
    page.locator(".generated-compare").wait_for(state="visible", timeout=10000)
    hold(page, 4.4)

    caption(page, "Tactical fit", "A filled XI reveals weak spots and alternatives.")
    page.get_by_role("tab", name="03 / Squad fit").click()
    page.get_by_text("11/11 positions filled").wait_for(timeout=15000)
    page.locator(".pitch-row button").nth(4).click()
    hold(page, 4.5)

    caption(page, "OpenUI, live", "Ask a different question. Get a different interface.")
    page.get_by_role("button", name="Ask my own question").click()
    hold(page, 1.5)
    page.get_by_role("button", name="Explain the false nine role").click()
    page.locator(".generation-progress").wait_for(state="visible", timeout=5000)
    page.locator(".generation-progress").wait_for(state="hidden", timeout=45000)
    page.locator(".generated-meta").wait_for(timeout=10000)
    generation_mode = page.locator(".generated-meta").inner_text()
    print({"generation_mode": generation_mode, "generation_error": page.locator(".builder>.tip").all_inner_texts()}, flush=True)
    page.locator(".generated-panel").first.wait_for(state="visible", timeout=15000)
    hold(page, 3.2)

    caption(page, "Useful tomorrow", "Save the screen. Reopen the work.")
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Save to library").click()
    page.locator('[data-view="library"]').click()
    item = page.locator(".library-item").filter(has_text="Explain the false nine role").last
    item.wait_for(timeout=10000)
    hold(page, 1.4)
    item.locator("button[data-open]").click()
    page.locator(".generated-meta").wait_for(timeout=10000)
    hold(page, 1.8)

    for view, title in [
        ("championship", "Find overlooked talent"),
        ("women", "Explore the women's game"),
        ("monitoring", "Track what changes"),
        ("development", "Follow development"),
    ]:
        page.locator(f'[data-view="{view}"]').click()
        caption(page, "One football workspace", title)
        hold(page, 1.25)

    card(page, "Halfspace / Application track", "Ask once.\nKeep working.",
         "Discover talent. Compare evidence. Build squads. Return to the right screen.", 4.0)
    hold(page, 0.5)
    video = page.video
    context.close()
    browser.close()
    source = video.path()
    target = ROOT / "raw-walkthrough.webm"
    Path(source).replace(target)
    print({"raw_video": str(target), "elapsed_seconds": round(time.monotonic() - started, 1)})
