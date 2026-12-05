import os
import re
import json
import time
import logging
import threading
import urllib.request
import urllib.error
from xml.etree import ElementTree as ET

logger = logging.getLogger("gig_scout")

REDDIT_RSS = "https://www.reddit.com/r/YouTubeEditorsForHire+VideoEditingJobs+CreatorServices+forhire+freelance_forhire/new/.rss"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"

# In-memory fallback cache for seen guids/links
_seen_cache = set()
_seen_lock = threading.Lock()


def _env(key, default=None):
    return os.environ.get(key, default)


def _supabase_headers():
    key = _env("SUPABASE_KEY")
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }


def _supabase_available():
    return bool(_env("SUPABASE_URL") and _env("SUPABASE_KEY"))


def _mark_seen_supabase(guid, link):
    """Try to insert into seen_reddit_gigs; return True on success, False on any failure."""
    if not _supabase_available():
        return False
    try:
        import urllib.request as ur
        url = _env("SUPABASE_URL").rstrip("/") + "/rest/v1/seen_reddit_gigs"
        payload = json.dumps({"guid": guid, "link": link}).encode()
        req = ur.Request(url, data=payload, headers=_supabase_headers(), method="POST")
        with ur.urlopen(req, timeout=10) as resp:
            return resp.status in (200, 201, 204)
    except Exception as e:
        logger.warning("Supabase mark_seen failed (schema mismatch?): %s", e)
        return False


def _is_seen_supabase(guid, link):
    if not _supabase_available():
        return False
    try:
        import urllib.parse as up
        q = up.urlencode({"guid": f"eq.{guid}", "select": "guid", "limit": "1"})
        url = _env("SUPABASE_URL").rstrip("/") + "/rest/v1/seen_reddit_gigs?" + q
        req = urllib.request.Request(url, headers=_supabase_headers(), method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            return bool(data)
    except Exception as e:
        logger.warning("Supabase is_seen failed (schema mismatch?): %s", e)
        return False


def _is_seen(guid, link):
    key = guid or link
    with _seen_lock:
        if key in _seen_cache:
            return True
    # Supabase check (safe fallback)
    if _is_seen_supabase(guid, link):
        with _seen_lock:
            _seen_cache.add(key)
        return True
    return False


def _mark_seen(guid, link):
    key = guid or link
    with _seen_lock:
        _seen_cache.add(key)
    _mark_seen_supabase(guid, link)


def fetch_rss():
    req = urllib.request.Request(
        REDDIT_RSS,
        headers={"User-Agent": "Mozilla/5.0 (compatible; SyncifyLeadScout/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_posts(xml_text):
    posts = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        logger.error("RSS parse error: %s", e)
        return posts
    # Atom/RSS namespace handling
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    # Reddit serves Atom feed
    for entry in root.findall("atom:entry", ns):
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        link_el = entry.find("atom:link", ns)
        link = link_el.get("href") if link_el is not None else ""
        guid = entry.findtext("atom:id", default="", namespaces=ns) or link
        content = entry.findtext("atom:content", default="", namespaces=ns) or ""
        posts.append({"title": title, "link": link, "guid": guid, "content": content})
    # Fallback RSS <item>
    if not posts:
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            guid = (item.findtext("guid") or link).strip()
            desc = (item.findtext("description") or "").strip()
            posts.append({"title": title, "link": link, "guid": guid, "content": desc})
    return posts


def groq_filter(post):
    api_key = _env("GROQ_API_KEY")
    if not api_key:
        logger.error("GROQ_API_KEY not set")
        return None
    system = (
        "You are a lead qualifier. Given a Reddit post, return strict JSON with fields: "
        "isHiring (boolean), paysOver100 (boolean), gigTitle (string), budget (string), "
        "outreachDM (string, short Syncify outreach DM). Only genuine [HIRING] video editing "
        "gigs paying over $100 qualify. If not qualifying, set isHiring=false."
    )
    user = json.dumps({"title": post["title"], "link": post["link"], "content": post["content"][:2000]})
    body = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        GROQ_URL,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
            content = data["choices"][0]["message"]["content"]
            return json.loads(content)
    except Exception as e:
        logger.error("Groq call failed: %s", e)
        return None


def send_telegram(text):
    token = _env("LEADS_BOT_TOKEN") or _env("TELEGRAM_BOT_TOKEN")
    chat_id = _env("TELEGRAM_ADMIN_ID", "8513926902")
    if not token:
        logger.error("No Telegram bot token set")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = {"chat_id": chat_id, "text": text}
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status == 200
    except Exception as e:
        logger.error("Telegram send failed: %s", e)
        return False


def run_scout_once():
    logger.info("Starting gig scout run")
    try:
        xml_text = fetch_rss()
    except Exception as e:
        logger.error("RSS fetch failed: %s", e)
        return {"ok": False, "error": str(e)}
    posts = parse_posts(xml_text)
    logger.info("Fetched %d posts", len(posts))
    qualified = 0
    sent = 0
    for post in posts:
        if _is_seen(post["guid"], post["link"]):
            continue
        _mark_seen(post["guid"], post["link"])
        result = groq_filter(post)
        if not result:
            continue
        if not (result.get("isHiring") and result.get("paysOver100")):
            continue
        qualified += 1
        dm = result.get("outreachDM", "")
        msg = (
            f"🎯 New [HIRING] Video Editing Gig (>$100)\n"
            f"Title: {result.get('gigTitle', post['title'])}\n"
            f"Budget: {result.get('budget', 'n/a')}\n"
            f"Link: {post['link']}\n\n"
            f"Draft outreach DM:\n{dm}"
        )
        if send_telegram(msg):
            sent += 1
    logger.info("Scout run done: qualified=%d sent=%d", qualified, sent)
    return {"ok": True, "fetched": len(posts), "qualified": qualified, "sent": sent}


def start_background_loop(interval_minutes=60):
    def loop():
        # initial delay small
        time.sleep(5)
        while True:
            try:
                run_scout_once()
            except Exception as e:
                logger.error("Scout loop error: %s", e)
            time.sleep(interval_minutes * 60)
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    logger.info("Background gig scout loop started (every %d min)", interval_minutes)
    return t
