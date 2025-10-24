from flask import Flask, render_template, request, jsonify
import os
import requests
import whois
import validators
from bs4 import BeautifulSoup
from datetime import datetime, timezone
import tldextract
import time
import re
from urllib.parse import urljoin, urlsplit

app = Flask(__name__)

# --- CRAWLER FUNCTION ---
def crawl_site(start_url, max_pages=50):
    """Crawls a site to find internal links. Returns a set of URLs."""
    try:
        base_domain = urlsplit(start_url).netloc
        links_to_visit = {start_url}
        visited_links = set()
        headers = {'User-Agent': 'SitemapGeneratorBot/1.0'}

        while links_to_visit and len(visited_links) < max_pages:
            current_url = links_to_visit.pop()

            if current_url in visited_links:
                continue

            if urlsplit(current_url).netloc != base_domain:
                continue

            visited_links.add(current_url)

            try:
                response = requests.get(current_url, timeout=5, headers=headers)
                if response.status_code == 200 and 'text/html' in response.headers.get('Content-Type', ''):
                    soup = BeautifulSoup(response.text, 'html.parser')
                    for a_tag in soup.find_all('a', href=True):
                        href = a_tag['href']
                        absolute_link = urljoin(start_url, href)
                        absolute_link = urlsplit(absolute_link)._replace(fragment="").geturl()

                        if absolute_link not in visited_links:
                            links_to_visit.add(absolute_link)
            except Exception:
                continue

        return visited_links
    except Exception as e:
        print(f"Crawl failed for {start_url}: {e}")
        return {start_url}

# --- SEO EXTRACTION FUNCTION ---
def extract_seo_from_html(html: str) -> dict:
    try:
        soup = BeautifulSoup(html, 'html.parser')
        page_title = soup.title.string.strip() if soup.title and soup.title.string else None

        meta_desc = soup.find('meta', attrs={'name': re.compile(r'^description$', re.I)}) or \
                    soup.find('meta', attrs={'property': re.compile(r'^og:description$', re.I)})
        description = (meta_desc.get('content') or '').strip() if meta_desc else None

        meta_kw = soup.find('meta', attrs={'name': re.compile(r'^keywords$', re.I)})
        keywords = (meta_kw.get('content') or '').strip() if meta_kw else None

        og_title = (soup.find('meta', attrs={'property': 'og:title'}) or {}).get('content', '').strip()
        og_desc = (soup.find('meta', attrs={'property': 'og:description'}) or {}).get('content', '').strip()
        og_image = (soup.find('meta', attrs={'property': 'og:image'}) or {}).get('content', '').strip()
        og_url = (soup.find('meta', attrs={'property': 'og:url'}) or {}).get('content', '').strip()

        twitter_card = (soup.find('meta', attrs={'name': 'twitter:card'}) or {}).get('content', '').strip()
        twitter_title = (soup.find('meta', attrs={'name': 'twitter:title'}) or {}).get('content', '').strip()
        twitter_desc = (soup.find('meta', attrs={'name': 'twitter:description'}) or {}).get('content', '').strip()
        twitter_image = (soup.find('meta', attrs={'name': 'twitter:image'}) or {}).get('content', '').strip()

        canonical_tag = soup.find('link', attrs={'rel': 'canonical'})
        canonical = (canonical_tag.get('href') or '').strip() if canonical_tag else None

        robots_tag = soup.find('meta', attrs={'name': 'robots'})
        robots = (robots_tag.get('content') or '').strip() if robots_tag else None

        h1_tags = [h1.get_text().strip() for h1 in soup.find_all('h1') if h1.get_text().strip()]

        images_without_alt = len(soup.find_all('img', alt=False))
        total_images = len(soup.find_all('img'))

        seo_score = 0
        if page_title and 30 <= len(page_title) <= 60: seo_score += 20
        elif page_title: seo_score += 10
        if description and 120 <= len(description) <= 160: seo_score += 20
        elif description: seo_score += 10
        if h1_tags: seo_score += 15
        if canonical: seo_score += 10
        if og_title and og_desc: seo_score += 15
        elif og_title or og_desc: seo_score += 8
        if twitter_card: seo_score += 10
        if total_images > 0:
            alt_ratio = (total_images - images_without_alt) / total_images
            seo_score += int(10 * alt_ratio)

        return {
            'title': page_title,
            'description': description,
            'keywords': keywords,
            'og_title': og_title,
            'og_description': og_desc,
            'og_image': og_image,
            'og_url': og_url,
            'twitter_card': twitter_card,
            'twitter_title': twitter_title,
            'twitter_description': twitter_desc,
            'twitter_image': twitter_image,
            'canonical': canonical,
            'robots': robots,
            'h1_tags': h1_tags,
            'images_without_alt': images_without_alt,
            'total_images': total_images,
            'seo_score': seo_score,
            'seo_grade': get_seo_grade(seo_score)
        }
    except Exception:
        return {'seo_score': 0, 'seo_grade': 'F'}

def get_seo_grade(score):
    if score >= 90: return 'A+'
    elif score >= 80: return 'A'
    elif score >= 70: return 'B'
    elif score >= 60: return 'C'
    elif score >= 50: return 'D'
    return 'F'

# --- MAIN CHECK FUNCTION ---
def check_url(url):
    start_time = time.perf_counter()
    result = {"url": url, "status": "", "domain_info": {}, "seo": {}, "duration": "0.00s"}

    if not validators.url(url):
        result['status'] = "Invalid URL"
        result['duration'] = f"{time.perf_counter() - start_time:.2f}s"
        return result

    try:
        extracted = tldextract.extract(url)
        domain = f"{extracted.domain}.{extracted.suffix}"
    except Exception:
        result['status'] = 'Invalid Domain'
        result['duration'] = f"{time.perf_counter() - start_time:.2f}s"
        return result

    try:
        response = requests.get(url, timeout=10, headers={'User-Agent': 'WebsiteChecker/1.0'})
        result['status'] = f"Working ({response.status_code})"
        if response.ok and 'text/html' in response.headers.get('Content-Type', ''):
            result['seo'] = extract_seo_from_html(response.text)
    except Exception:
        result['status'] = "Not Working"

    try:
        w = whois.whois(domain)
        def get_date(d): return d[0] if isinstance(d, list) and d else d
        result['domain_info'] = {
            'domain': domain,
            'registrar': w.registrar or 'Unknown',
            'registered_on': get_date(w.creation_date).strftime('%Y-%m-%d %H:%M:%S') if get_date(w.creation_date) else 'Unknown',
            'expires_on': get_date(w.expiration_date).strftime('%Y-%m-%d %H:%M:%S') if get_date(w.expiration_date) else 'Unknown',
            'updated_on': get_date(w.updated_date).strftime('%Y-%m-%d %H:%M:%S') if get_date(w.updated_date) else 'Unknown'
        }
    except Exception:
        result['domain_info'] = {}

    result['duration'] = f"{time.perf_counter() - start_time:.2f}s"
    return result

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/check_one', methods=['POST'])
def check_one():
    data = request.get_json()
    url = data.get('url')
    if not url:
        return jsonify({'error': 'No URL provided'}), 400

    if not url.startswith('http'):
        url = 'http://' + url

    result = check_url(url)
    return jsonify(result=result)

@app.route('/generate_sitemap', methods=['POST'])
def generate_sitemap():
    data = request.get_json()
    url = data.get('url')
    if not url:
        return jsonify({'error': 'No URL provided'}), 400
    if not url.startswith('http'):
        url = 'http://' + url

    found_urls = crawl_site(url)
    return jsonify(urls=list(found_urls))

if __name__ == '__main__':
    app.run(debug=True)
