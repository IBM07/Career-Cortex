"""Shared pieces for the two sites that need a real browser. Needs Chrome and requirements-browser.txt."""
import re
import time

from bs4 import BeautifulSoup
from selenium import webdriver

import db
import extractor

MAX_SCROLLS = 15
SCROLL_PAUSE = 2


def open_browser(headless=True):
    options = webdriver.ChromeOptions()
    options.add_argument("--window-size=1920,1080")
    if headless:
        options.add_argument("--headless=new")
    return webdriver.Chrome(options=options)


def scroll_to_end(driver):
    height = 0
    for _ in range(MAX_SCROLLS):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(SCROLL_PAUSE)
        new = driver.execute_script("return document.body.scrollHeight")
        if new == height:
            return
        height = new


def job_links(driver, base):
    """(url, link element) for every distinct job link on the page."""
    seen = {}
    for link in BeautifulSoup(driver.page_source, "html.parser").select("a[href]"):
        href = link["href"].split("?")[0]
        if re.search(r"/jobs/\d+", href):
            seen.setdefault(href if href.startswith("http") else base + href, link)
    return list(seen.items())


def page_text(driver):
    soup = BeautifulSoup(driver.page_source, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer"]):
        tag.decompose()
    text = (soup.main or soup.body or soup).get_text("\n", strip=True)
    return re.sub(r"\n{2,}", "\n", text)


def save(job):
    with db.connect() as conn:
        added = db.save_job(conn, extractor.with_keywords(job))
    print(f"{'Saved' if added else 'Already stored'}: {job['title']}")
    return added
