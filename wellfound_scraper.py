"""Collects jobs from Wellfound. You log in yourself, in the browser window this opens."""
import argparse
import re
import time

from browser_jobs import job_links, open_browser, page_text, save, scroll_to_end

BASE = "https://wellfound.com"


def collect(limit):
    driver = open_browser(headless=False)
    added = 0
    try:
        driver.get(f"{BASE}/login")
        input("Log in to Wellfound in the browser, open the Jobs page with the filters you want, then press Enter here. ")
        driver.switch_to.window(driver.window_handles[-1])
        scroll_to_end(driver)
        links = [(url, link.get_text(" ", strip=True)) for url, link in job_links(driver, BASE)]
        links = [(url, title) for url, title in links if title]
        print(f"{len(links)} jobs found.")
        for url, title in links[:limit]:
            driver.get(url)
            time.sleep(2)
            text = page_text(driver)
            if len(text) < 100:
                continue
            # Page titles read "Role at Company - ...".
            company = re.search(r" at (.+?)(?: [-|•] |$)", driver.title)
            added += save({
                "url": url, "title": title, "company": company[1].strip() if company else None,
                "is_remote": bool(re.search(r"\bremote\b", text, re.I)), "description": text, "source": "Wellfound",
            })
    finally:
        driver.quit()
    return added


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=30)
    print(f"Done. {collect(parser.parse_args().limit)} new jobs.")
