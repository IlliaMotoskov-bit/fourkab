import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import re
import json
import pymorphy3
import time

START_URL = "https://www.interfax.ru/"
MAX_DEPTH = 1
MAX_THREADS = 5
MAX_PAGES = 500
TIMEOUT = 10
OUTPUT_FILE = "results.json"

STOP_WORDS = {
    "и", "в", "не", "на", "с", "что", "по", "как", "то", "а", "это", "из",
    "к", "о", "от", "у", "за", "для", "же", "но", "до", "бы", "еще", "или",
    "под", "при", "про", "так", "все", "его", "я", "мы", "он", "она", "они",
    "вы", "ты", "ее", "их", "себя", "весь", "этот", "тот", "который"
}

visited = set()
lock = threading.Lock()
all_text_words = []

def get_domain(url: str) -> str:
    return urlparse(url).netloc

def is_internal(url: str, base_domain: str) -> bool:
    parsed = urlparse(url)
    return parsed.netloc == base_domain or parsed.netloc == ""

def extract_links(soup: BeautifulSoup, base_url: str, base_domain: str) -> list[str]:
    links = set()
    for tag in soup.find_all("a", href=True):
        href = tag["href"]
        full_url = urljoin(base_url, href).split("#")[0].split("?")[0]
        if is_internal(full_url, base_domain):
            links.add(full_url.rstrip("/"))
    return list(links)

def extract_text(soup: BeautifulSoup) -> str:
    for tag in soup(["script", "style", "nav", "footer", "header", "form"]):
        tag.decompose()
    return soup.get_text(separator=" ", strip=True)

def fetch_page(url: str) -> tuple[str, str | None, list[str] | None]:
    try:
        time.sleep(0.1)
        resp = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "lxml")
            text = extract_text(soup)
            links = extract_links(soup, url, get_domain(url))
            print(f"[OK 200] {url} | Текст: {len(text)} символов | Ссылок: {len(links)}")
            return url, text, links
        else:
            print(f"[ERR {resp.status_code}] {url}")
            return url, None, None
    except Exception as e:
        print(f"[EXCEPTION] {url} → {e}")
        return url, None, None

def process_words(text: str):
    morph = pymorphy3.MorphAnalyzer()
    words = re.findall(r"[а-яё]+", text.lower())
    lemmas = []
    for w in words:
        if w in STOP_WORDS or len(w) < 3:
            continue
        parsed = morph.parse(w)[0]
        lemmas.append(parsed.normal_form)
    with lock:
        all_text_words.extend(lemmas)

def crawl(start_url: str, max_depth: int):
    base_domain = get_domain(start_url)
    queue = [(start_url, 0)]
    futures = []

    with ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
        while queue or futures:
            while queue and len(futures) < MAX_THREADS * 2:
                url, depth = queue.pop(0)
                if url not in visited:
                    visited.add(url)
                    futures.append(executor.submit(fetch_page, url))

            done_futures = []
            for f in futures:
                if f.done():
                    done_futures.append(f)
                    url, text, links = f.result()
                    if text:
                        process_words(text)
                    if links and depth < max_depth:
                        for link in links:
                            if link not in visited:
                                queue.append((link, depth + 1))
                if len(done_futures) >= MAX_THREADS:
                    break

            for f in done_futures:
                futures.remove(f)

            print(f"[СТАТУС] Осталось в очереди: {len(queue)} | Потоков активно: {len(futures)}")

    print("\nОбход завершён.")

def analyse_and_save():
    counter = Counter(all_text_words)
    top10 = counter.most_common(10)

    print("\n ТОП-10 ЧАСТО ИСПОЛЬЗУЕМЫХ СЛОВ ")
    for i, (word, count) in enumerate(top10, 1):
        print(f"{i}. {word} — {count}")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "top10": [{"word": w, "count": c} for w, c in top10],
            "total_words_analysed": len(all_text_words),
            "pages_visited": len(visited)
        }, f, ensure_ascii=False, indent=2)

    print(f"\nРезультаты сохранены в {OUTPUT_FILE}")

def main():
    print(" ЗАПУСК КРАУЛЕРА \n")
    crawl(START_URL, MAX_DEPTH)
    analyse_and_save()

if __name__ == "__main__":
    main()
