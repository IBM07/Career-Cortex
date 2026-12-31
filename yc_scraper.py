"""Collects startup jobs from Y Combinator's Work at a Startup."""
import argparse
import time
from urllib.parse import urlencode

from browser_jobs import job_links, open_browser, page_text, save, scroll_to_end

BASE = "https://www.workatastartup.com"


def read_card(link):
    """Title, company and facts from a job card. The last line reads 'Full-time · Seattle, WA · $80K - $140K'."""
    title = link.find("h3")
    lines = [p.get_text(" ", strip=True) for p in link.find_all("p")]
    if not title or not lines:
        return None
    facts = [f.strip() for f in lines[-1].split("·")] if len(lines) > 1 else []
    location = next((f for f in facts[1:] if "$" not in f and "%" not in f), None)
    return {
        "title": title.get_text(" ", strip=True), "company": lines[0], "job_type": facts[0] if facts else None,
        "location": location, "is_remote": "remote" in (location or "").lower(),
    }


def collect(query, limit):
    driver = open_browser()
    added = 0
    try:
        driver.get(f"{BASE}/jobs?{urlencode({'query': query})}")
        time.sleep(5)
        scroll_to_end(driver)
        cards = [(url, card) for url, link in job_links(driver, BASE) if (card := read_card(link))]
        print(f"{len(cards)} jobs found.")
        for url, card in cards[:limit]:
            driver.get(url)
            time.sleep(2)
            added += save({**card, "url": url, "description": page_text(driver), "source": "Y Combinator"})
    finally:
        driver.quit()
    return added


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help='what to search for, such as "python"')
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    print(f"Done. {collect(args.query, args.limit)} new jobs.")
