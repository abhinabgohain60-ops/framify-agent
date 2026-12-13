import os
import re
import json
import time
import logging
import threading
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime, timezone
from xml.etree import ElementTree as ET
from bs4 import BeautifulSoup

logger = logging.getLogger("gig_scout")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_LAST_ERROR = ""
GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3-32b",
    "llama-3.3-70b-versatile",
]

REDDIT_UA = "web:scalefinity-gig-scout:v1.0 (by /u/scalefinity_scout)"
REDDIT_ACCEPT = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8"

# Browser User-Agent for Groq calls
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

SUBREDDITS = [
    # Core video editing hiring subreddits (reliable RSS)
    "HireAnEditor",
    "YouTubeEditorsForHire",
    "VideoEditingJobs",
    "FindVideoEditors",
    "CreatorServices",
    # General freelance/hiring (high volume, reliable RSS)
    "forhire",
    "freelance_forhire",
    # Design/creative adjacent (thumbnails, graphics, UGC) - reliable RSS
    "DesignJobs",
    "GraphicDesignJobs",
    "HungryArtists",
    # Additional high-value subreddits with confirmed working RSS
    "VideoProduction",
    "videography",
    "NewTubers",
]

SEEN_FILE = "/tmp/gig_scout_seen.json"
_seen_cache = set()
_seen_lock = threading.Lock()


def _env(key, default=None):
    return os.environ.get(key, default)


def _load_seen():
    global _seen_cache
    try:
        with open(SEEN_FILE) as f:
            _seen_cache = set(json.load(f))
    except Exception:
        _seen_cache = set()


def _save_seen():
    try:
        with open(SEEN_FILE, "w") as f:
            json.dump(list(_seen_cache), f)
    except Exception as e:
        logger.warning("save_seen failed: %s", e)


_load_seen()


def _supabase_available():
    return bool(_env("SUPABASE_URL") and _env("SUPABASE_KEY"))


def _supabase_headers():
    key = _env("SUPABASE_KEY")
    return {"apikey": key, "Authorization": f"Bearer {key}",
            "Content-Type": "application/json", "Prefer": "return=minimal"}


def _is_seen_supabase(key):
    if not _supabase_available():
        return False
    try:
        q = urllib.parse.urlencode({"guid": f"eq.{key}", "select": "guid", "limit": "1"})
        url = _env("SUPABASE_URL").rstrip("/") + "/rest/v1/seen_reddit_gigs?" + q
        req = urllib.request.Request(url, headers=_supabase_headers(), method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return bool(json.loads(resp.read().decode()))
    except Exception:
        return False


def _mark_seen_supabase(key):
    if not _supabase_available():
        return
    try:
        url = _env("SUPABASE_URL").rstrip("/") + "/rest/v1/seen_reddit_gigs"
        payload = json.dumps({"guid": key, "link": key}).encode()
        req = urllib.request.Request(url, data=payload, headers=_supabase_headers(), method="POST")
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass


def _is_seen(key):
    with _seen_lock:
        if key in _seen_cache:
            return True
    if _is_seen_supabase(key):
        with _seen_lock:
            _seen_cache.add(key)
        _save_seen()
        return True
    return False


def _mark_seen(key):
    with _seen_lock:
        _seen_cache.add(key)
    _mark_seen_supabase(key)
    _save_seen()


def _http_get(url, accept=None):
    headers = {"User-Agent": REDDIT_UA}
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def _parse_rss(xml_text):
    posts = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        logger.error("RSS parse error: %s", e)
        return posts
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("atom:entry", ns):
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        link_el = entry.find("atom:link", ns)
        link = link_el.get("href") if link_el is not None else ""
        guid = entry.findtext("atom:id", default="", namespaces=ns) or link
        content = entry.findtext("atom:content", default="", namespaces=ns) or ""
        published = entry.findtext("atom:published", default="", namespaces=ns) or entry.findtext("atom:updated", default="", namespaces=ns) or ""
        posts.append({"title": title, "link": link, "guid": guid,
                      "content": re.sub(r"<[^>]+>", " ", content)[:3000],
                      "published": published})
    if not posts:
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            guid = (item.findtext("guid") or link).strip()
            desc = (item.findtext("description") or "").strip()
            pub = item.findtext("pubDate") or ""
            posts.append({"title": title, "link": link, "guid": guid,
                          "content": re.sub(r"<[^>]+>", " ", desc)[:3000],
                          "published": pub})
    return posts


def _parse_dt(s):
    if not s:
        return None
    s = s.strip()
    # ISO 8601
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        pass
    # RFC 2822 (RSS pubDate)
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _fetch_arctic_shift(sub):
    posts = []
    url = f"https://arctic-shift.photon-reddit.com/api/posts/search?subreddit={sub}&limit=25&sort=desc"
    status, body = _http_get(url, accept="application/json")
    data = json.loads(body)
    items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for p in items:
        title = p.get("title", "")
        permalink = p.get("permalink") or p.get("url") or ""
        link = ("https://www.reddit.com" + permalink) if permalink.startswith("/") else permalink
        guid = p.get("id") or link
        content = p.get("selftext", "") or ""
        created = p.get("created_utc")
        if created is not None:
            try:
                published = datetime.fromtimestamp(float(created), tz=timezone.utc).isoformat()
            except Exception:
                published = ""
        else:
            published = ""
        posts.append({"title": title, "link": link, "guid": guid,
                      "content": content[:3000], "published": published,
                      "_created_utc": created})
    return posts


# Subreddit priority tiers (higher = more relevant, fetch more)
SUBREDDIT_LIMITS = {
    # Tier 1: Core video editing hiring (fetch 25)
    "HireAnEditor": 25,
    "YouTubeEditorsForHire": 25,
    "VideoEditingJobs": 25,
    "FindVideoEditors": 25,
    "CreatorServices": 20,
    # Tier 2: General freelance (fetch 15)
    "forhire": 15,
    "freelance_forhire": 15,
    # Tier 3: Design/creative (fetch 15)
    "DesignJobs": 15,
    "GraphicDesignJobs": 15,
    "HungryArtists": 15,
    # Tier 4: Adjacent niches with confirmed working RSS (fetch 10)
    "VideoProduction": 10,
    "videography": 10,
    "NewTubers": 10,
}

def fetch_posts():
    """Staggered per-subreddit fetch with Arctic Shift fallback. Returns (posts, source)."""
    combined = []
    ok_count = 0
    for i, sub in enumerate(SUBREDDITS):
        limit = SUBREDDIT_LIMITS.get(sub, 10)
        fetched = False
        for host in ("old.reddit.com", "www.reddit.com"):
            try:
                url = f"https://{host}/r/{sub}/new/.rss?limit={limit}"
                status, body = _http_get(url, accept=REDDIT_ACCEPT)
                if status == 200:
                    parsed = _parse_rss(body)
                    if parsed:
                        for pp in parsed:
                            pp["subreddit"] = sub
                        combined.extend(parsed)
                        ok_count += 1
                        fetched = True
                        break
            except urllib.error.HTTPError as e:
                logger.warning("%s %s failed: %s", host, sub, e.code)
            except Exception as e:
                logger.warning("%s %s error: %s", host, sub, e)
        if not fetched:
            try:
                posts = _fetch_arctic_shift(sub)
                if posts:
                    for pp in posts:
                        pp["subreddit"] = sub
                    combined.extend(posts)
                    ok_count += 1
            except Exception as e:
                logger.warning("arctic-shift %s failed: %s", sub, e)
        if i < len(SUBREDDITS) - 1:
            time.sleep(1)  # Reduced from 2s for faster cycles
    if combined:
        return combined, f"staggered rss+arctic ({ok_count}/{len(SUBREDDITS)} subs)"

    # Last resort
    for sub in SUBREDDITS:
        try:
            posts = _fetch_arctic_shift(sub)
            if posts:
                combined.extend(posts)
        except Exception as e:
            logger.warning("arctic-shift %s failed: %s", sub, e)
        time.sleep(1)
    if combined:
        return combined, "arctic-shift all"
    return [], "none"


def _post_time(post):
    if "_created_utc" in post and post["_created_utc"] is not None:
        try:
            return float(post["_created_utc"])
        except Exception:
            pass
    dt = _parse_dt(post.get("published", ""))
    if dt is not None:
        return dt.timestamp()
    return None


# Budget pattern for quick pre-filtering
BUDGET_PATTERNS = [
    r'\$\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*[kK]',  # $Xk or $X.K
    r'\$\s*(\d+(?:,\d{3})*(?:\.\d+)?)',  # $X or $X.XX
    r'(\d+(?:,\d{3})*(?:\.\d+)?)\s*[kK]\s*(?:usd|USD|\$)',  # Xk USD
    r'budget\s*:?\s*\$?\s*(\d+(?:,\d{3})*(?:\.\d+)?)',  # budget: $X
    r'paying\s*\$?\s*(\d+(?:,\d{3})*(?:\.\d+)?)',  # paying $X
    r'rate\s*:?\s*\$?\s*(\d+(?:,\d{3})*(?:\.\d+)?)',  # rate: $X
]


def _extract_budget(text):
    """Extract first budget-like number from text. Returns float or None."""
    text_lower = text.lower()
    for pattern in BUDGET_PATTERNS:
        matches = re.findall(pattern, text_lower, re.IGNORECASE)
        if matches:
            try:
                val = float(matches[0].replace(',', ''))
                # Check if it was in thousands
                if 'k' in pattern.lower() or 'k' in text_lower[max(0, text_lower.index(matches[0])-5):text_lower.index(matches[0])+len(matches[0])+5]:
                    val *= 1000
                return val
            except Exception:
                continue
    return None


# Pre-AI Gate 1a: Strict [HIRING] title regex
HIRING_TITLE_REGEX = re.compile(r'(\[\s*hiring\s*\]|\(\s*hiring\s*\)|\bhiring\s*[:\-–—])', re.IGNORECASE)

# Rule A: Reject [for hire] variations (for-hire, for_hire, for hire)
FOR_HIRE_REGEX = re.compile(r'\bfor[\s\-_]*hire\b', re.IGNORECASE)


def _has_hiring_title_tag(title):
    """Check if title contains explicit [HIRING] tag per spec."""
    return bool(HIRING_TITLE_REGEX.search(title))


def _has_for_hire_in_title(title):
    """Check if title contains 'for hire' variations (for-hire, for_hire, for hire)."""
    return bool(FOR_HIRE_REGEX.search(title))


# Pre-AI Gate 1b: Disqualify removed/deleted/empty posts
# Matches: [removed], [deleted], [ Removed by moderator ], [ Deleted by user ], etc.
REMOVED_DELETED_REGEX = re.compile(r'^\s*\[\s*(removed|deleted).*\]\s*$', re.IGNORECASE)

# Also catch [removed] or [deleted] anywhere in body as sole content
REMOVED_DELETED_ANYWHERE_REGEX = re.compile(r'\[\s*(removed|deleted).*\]', re.IGNORECASE)


def _normalize_text(text):
    """Normalize text: collapse whitespace, strip HTML."""
    if not text:
        return ""
    # Strip HTML first
    text = BeautifulSoup(text, "html.parser").get_text()
    # Collapse whitespace
    return re.sub(r'\s+', ' ', text).strip()


def _is_valid_post_body(raw_content, raw_title):
    """
    Hard Gate 1b: Reject [removed], [deleted], empty, or too-short posts.
    Returns False if post should be rejected.
    """
    # Normalize title and body
    clean_title = _normalize_text(raw_title)
    clean_body = _normalize_text(raw_content)

    # Check title for removed/deleted markers first
    if REMOVED_DELETED_REGEX.match(clean_title):
        return False
    if clean_title.lower() in ('[removed]', '[deleted]'):
        return False

    # Check body
    if not clean_body:
        return False
    if REMOVED_DELETED_REGEX.match(clean_body):
        return False
    # Check for [removed] or [deleted] anywhere in body as the sole content
    if clean_body.lower() in ('[removed]', '[deleted]'):
        return False
    # If body contains [removed] or [deleted] anywhere, reject
    if REMOVED_DELETED_ANYWHERE_REGEX.search(clean_body):
        return False
    # Minimum 25 characters of real text
    if len(clean_body) < 25:
        return False
    return True


def _has_low_budget_signal(text):
    """Quick check for explicit low budget signals."""
    text_lower = text.lower()
    low_signals = [
        r'under\s*\$?\s*100', r'less than\s*\$?\s*100', r'below\s*\$?\s*100',
        r'\$\s*([1-9]\d?)\s*(?![\d,])',  # $1-$99 not followed by more digits
        r'budget\s*\$?\s*([1-9]\d?)\s*(?![\d,])',
        r'cheap', r'low budget', r'tight budget', r'\$50', r'\$75', r'\$80', r'\$90', r'\$95',
    ]
    for pattern in low_signals:
        if re.search(pattern, text_lower):
            return True
    return False


def _has_good_budget_signal(text):
    """Quick check for good budget (>= $100) signals."""
    text_lower = text.lower()
    good_signals = [
        r'\$\s*(?:[1-9]\d{2,}|[2-9]\d{2,})',  # $100+
        r'\$\s*1\s*[,.]?\s*00',  # $100, $1,000
        r'[2-9]\d{2,}\s*(?:usd|USD|\$)',  # 200+ USD
        r'1\s*[,.]?\s*00\s*(?:usd|USD|\$)',  # 100 USD
        r'per video', r'per project', r'per edit', r'per asset',
        r'fixed price', r'flat rate', r'one.time',
        r'negotiable', r'dm for rates', r'flexible',
        r'\$[2-9]\d{2,}',  # $200+
    ]
    for pattern in good_signals:
        if re.search(pattern, text_lower):
            return True
    return False


# Pre-AI Gate 2: Tiered budget detection
SHORTFORM_KEYWORDS = [
    'short', 'shorts', 'reel', 'reels', 'tiktok', 'tiktoks',
    'vertical', 'vertical video', 'short-form', 'short form',
    '60 second', '60s', '30 second', '30s', '15 second', '15s',
    'under 60', 'under 30', 'under 15',
]


def _is_shortform_post(title, content):
    """Detect if post is about short-form vertical editing (Shorts/Reels/TikToks)."""
    combined = (title + " " + content).lower()
    return any(kw in combined for kw in SHORTFORM_KEYWORDS)


def _extract_budget_tiered(text):
    """Extract budget with tiered thresholds: $20+ for short-form, $70+ for long-form/other."""
    budget = _extract_budget(text)
    if budget is None:
        return None, "unknown"

    is_shortform = _is_shortform_post("", text)
    threshold = 20 if is_shortform else 70
    tier = "shortform" if is_shortform else "longform"
    return budget, tier


def filter_recent(posts, window=2100):
    """Filter posts within the rolling window (default 35 min = 2100 seconds)."""
    now = time.time()
    out = []
    for p in posts:
        t = _post_time(p)
        if t is None:
            # keep unknown-time posts (can't verify) — conservative keep
            out.append(p)
            continue
        if now - t <= window:
            out.append(p)
    return out


def filter_budget(posts):
    """Pre-filter posts by budget signals before Groq. Keeps unknown, filters explicit low (tier-aware)."""
    filtered = []
    for p in posts:
        title = p.get("title", "")
        content = p.get("content", "")
        combined = title + " " + content

        # Detect if short-form to apply correct threshold
        is_shortform = _is_shortform_post(title, content)
        threshold = 20 if is_shortform else 70

        # Extract explicit budget number
        budget = _extract_budget(combined)
        if budget is not None:
            if budget < threshold:
                logger.debug("Budget pre-filter reject (explicit %s < %d): %s",
                           f"${budget:.0f}", threshold, title[:80])
                continue
            # Budget meets threshold - keep
        else:
            # No explicit budget - check for low budget signals
            if _has_low_budget_signal(combined):
                # But allow if also has good budget signal (conflict = let Groq decide)
                if not _has_good_budget_signal(combined):
                    logger.debug("Budget pre-filter reject (low budget signal): %s", title[:80])
                    continue
        filtered.append(p)
    logger.info("Budget pre-filter: %d -> %d", len(posts), len(filtered))
    return filtered


def _strip_json_fences(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


GROQ_SYSTEM = (
    "You are a lead qualifier for Scalefinity (https://scalefinitymedia.com/#work). "
    "Given a Reddit post, return strict JSON with fields: "
    "niche (short description, e.g. \"Video editing for YouTube (storytelling, pacing)\"), "
    "creator (Reddit author username), "
    "budget_usd (e.g. \"100 USD\" or \"Not specified\"), "
    "outreach_dm (short, tailored outreach DM referencing their exact video/project scope and offering a 40-second test cut to match their footage), "
    "qualification_status (\"QUALIFIED\" or \"DISQUALIFIED\"). "
    ""
    "QUALIFICATION RULES - Set qualification_status = \"QUALIFIED\" ONLY when ALL are true: "
    "1) The post is a GENUINE CLIENT looking to HIRE someone (not a freelancer/editor offering services). "
    "   - ACCEPT: \"Looking for editor\", \"Need someone to edit\", \"Hiring video editor\", \"Seeking editor\", "
    "            \"Want to pay for\", \"Budget for editing\", \"Commissioning\", \"Need help with editing\" "
    "   - REJECT: \"For hire\", \"Offering services\", \"Available for work\", \"My rates\", \"I edit videos\", "
    "            \"Freelancer available\", \"Editor for hire\", \"Looking for work\", \"Open to commissions\" "
    "2) The scope matches Scalefinity services: video editing (YouTube long-form, Reels/Shorts, clipping, talking-head, promo), "
    "   UGC creator ads, thumbnails, graphic/brand/ad design, motion graphics, animation, color grading, sound design. "
    "3) Payment is PER-VIDEO, PER-ASSET, or PER-PROJECT (strictly DISQUALIFIED if salaried, "
    "   full-time/part-time employee, hourly wage, fixed monthly retainer, OR pure revenue-share/profit-split/unpaid deals). "
    "   - ACCEPT: \"Per video\", \"Per project\", \"Per asset\", \"Fixed price\", \"Flat rate\", \"One-time\", "
    "            \"$X per video\", \"$X per edit\", \"Pay per\", \"Budget $X\" "
    "   - REJECT: \"Hourly\", \"$X/hr\", \"Salary\", \"Full-time\", \"Part-time\", \"Monthly retainer\", "
    "            \"Weekly pay\", \"Annual\", \"W-2\", \"Employee\", \"On payroll\", "
    "            \"Revenue share\", \"Rev share\", \"Profit split\", \"Percentage of revenue\", "
    "            \"% of revenue\", \"30% of revenue\", \"Commission only\", \"Unpaid\", \"No pay\", "
    "            \"For exposure\", \"Equity only\", \"Deferred payment\" "
    "4) TIERED BUDGET RULE — explicit budget must meet the correct tier threshold: "
    "   - SHORT-FORM (Shorts / Reels / TikToks / vertical short-form editing): >= $20 USD "
    "     (DISQUALIFY if explicitly <$20 total, e.g. \"$10\", \"$25\", \"$45 per short\", \"Under $20\") "
    "   - LONG-FORM / OTHER (YouTube long-form, thumbnails, graphic design, motion graphics, animation, "
    "     color grading, sound design, UGC creator ads, other projects): >= $70 USD "
    "     (DISQUALIFY if explicitly <$70 total, e.g. \"$50\", \"$75\", \"Under $70\", \"Budget $20-60\") "
    "   - UNSTATED / NEGOTIABLE (\"Not specified\", \"Negotiable\", \"DM for rates\", \"Flexible\", "
    "     \"Range including >= tier threshold\"): PASSES if genuine [HIRING] client offering paid per-video/per-project work "
    "     (REJECT salary, hourly, retainer, unpaid, revenue-share posts) "
    "   - ACCEPT EXAMPLES: \"$20 per short\", \"$75 per reel\", \"$100 per video\", \"$200 per edit\", "
    "     \"$500-1000\", \"$150 per video\", \"Negotiable\", \"Not specified\", \"DM for rates\" "
    "   - REJECT EXAMPLES: \"$10 per short\", \"$25 per reel\", \"$45 per tiktok\", "
    "     \"$50 per video\", \"$75 per video\", \"Under $20\", \"Under $70\", \"Budget $10\" "
    ""
    "If any rule fails, set qualification_status = \"DISQUALIFIED\". "
    "outreach_dm: short friendly DM pitching Scalefinity based on the client's ask, highlighting retention-first edits, UGC ad creatives, 24-hour turnarounds, portfolio https://scalefinitymedia.com/#work. Under 6 sentences. "
    "Return ONLY valid JSON."
)


def _groq_one(model, post):
    api_key = _env("GROQ_API_KEY")
    user = json.dumps({"title": post["title"], "link": post["link"], "content": post["content"][:3000]})
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": GROQ_SYSTEM},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        GROQ_URL,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
                "User-Agent": BROWSER_UA},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode())
        content = data["choices"][0]["message"]["content"]
        return json.loads(_strip_json_fences(content))


def groq_filter(post):
    global GROQ_LAST_ERROR
    api_key = _env("GROQ_API_KEY")
    if not api_key:
        GROQ_LAST_ERROR = "GROQ_API_KEY not set"
        logger.error("GROQ_API_KEY not set")
        return None
    for model in GROQ_MODELS:
        try:
            return _groq_one(model, post)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            if e.code in (404, 429):
                GROQ_LAST_ERROR = f"{model} {e.code}: {body}"
                logger.warning("Model %s returned %s, trying fallback", model, e.code)
                continue
            GROQ_LAST_ERROR = f"{model} HTTP {e.code}: {body}"
            logger.error("Groq HTTP error %s: %s %s", e.code, e, body)
            return None
        except Exception as e:
            import traceback
            GROQ_LAST_ERROR = f"{model} {type(e).__name__}: {e}"
            logger.error("Groq call failed (%s): %r\n%s", model, e, traceback.format_exc())
            return None
    GROQ_LAST_ERROR = f"all models failed ({GROQ_MODELS})"
    logger.error("All Groq models failed")
    return None


def send_telegram(text):
    token = _env("LEADS_BOT_TOKEN") or _env("TELEGRAM_BOT_TOKEN")
    chat_id = _env("LEADS_CHAT_ID", "8513926902") or _env("TELEGRAM_ADMIN_ID", "8513926902")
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


def run_scout_once(test=False):
    logger.info("Starting gig scout run (test=%s)", test)
    posts, source = fetch_posts()
    logger.info("Fetched %d posts from %s", len(posts), source)

    # Gate 1: Pre-AI Filter (HARD GATES - no AI needed)
    # 1a) Strict [HIRING] title requirement + reject "for hire" variations
    # 1b) Disqualify removed/deleted/empty posts
    # 1c) Positive keyword filter: only pass posts with hiring intent signals
    HIRING_KEYWORDS = [
        "looking for", "need", "hiring", "seeking", "want to", "budget",
        "commission", "pay for", "paying for", "willing to pay",
        "editor", "edit", "video", "thumbnail", "motion graphics",
        "animation", "reels", "shorts", "ugc", "creator ads",
        "color grading", "sound design", "post production",
        "video production", "content creation", "clipping",
        "talking head", "promo", "advertisement", "ad creatives",
        "fixed price", "flat rate", "per video", "per project",
        "per edit", "one-time", "dm for", "negotiable"
    ]
    FREELANCER_KEYWORDS = [
        "for hire", "offering services", "available for", "my rates",
        "i edit", "i do", "freelancer", "editor for hire",
        "looking for work", "open to commissions", "available now",
        "portfolio", "my work", "hire me", "dm me for"
    ]

    gate1_passed = []
    gate1_rejects = {"no_hiring_tag": 0, "for_hire_in_title": 0, "invalid_body": 0, "no_hiring_intent": 0, "freelancer_signals": 0}
    for p in posts:
        raw_title = p.get("title", "")
        raw_content = p.get("content", "")
        title_lower = raw_title.lower()
        content_lower = raw_content.lower()

        # Gate 1a: Strict [HIRING] title tag required
        if not _has_hiring_title_tag(raw_title):
            gate1_rejects["no_hiring_tag"] += 1
            logger.debug("Gate1a reject [No HIRING tag]: %s", raw_title[:80])
            continue

        # Gate 1a: Reject "for hire" variations in title (for-hire, for_hire, for hire)
        if _has_for_hire_in_title(raw_title):
            gate1_rejects["for_hire_in_title"] += 1
            logger.debug("Gate1a reject [For Hire in title]: %s", raw_title[:80])
            continue

        # Gate 1b: Disqualify removed/deleted/empty posts (normalizes internally)
        if not _is_valid_post_body(raw_content, raw_title):
            gate1_rejects["invalid_body"] += 1
            logger.debug("Gate1b reject [Invalid body]: %s", raw_title[:80])
            continue

        # Check for freelancer signals (strong negative)
        freelancer_score = sum(1 for kw in FREELANCER_KEYWORDS if kw in title_lower or kw in content_lower)
        if freelancer_score >= 2:
            gate1_rejects["freelancer_signals"] += 1
            logger.debug("Gate1c reject [Freelancer signals]: %s", raw_title[:80])
            continue

        # Require at least 1 hiring keyword (positive signal)
        hiring_score = sum(1 for kw in HIRING_KEYWORDS if kw in title_lower or kw in content_lower)
        if hiring_score == 0:
            gate1_rejects["no_hiring_intent"] += 1
            logger.debug("Gate1c reject [No hiring intent]: %s", raw_title[:80])
            continue

        gate1_passed.append(p)
    logger.info("Gate1 passed: %d (rejects: %s)", len(gate1_passed), gate1_rejects)

    # Deduplicate against seen
    unique = []
    for p in gate1_passed:
        key = p.get("guid") or p.get("link")
        if not key or _is_seen(key):
            continue
        unique.append((key, p))
    logger.info("Unique new posts after dedup: %d", len(unique))

    # Budget pre-filter (catches explicit low-budget posts before Groq).
    # filter_budget expects post dicts; unique holds (key, post) tuples, so
    # pass the posts and rebuild keyed pairs by guid/link afterwards.
    budget_ok = filter_budget([p for _, p in unique])
    ok_keys = {p.get("guid") or p.get("link") for p in budget_ok}
    unique = [(k, p) for k, p in unique if k in ok_keys]
    logger.info("After budget pre-filter: %d", len(unique))

    # 35-minute rolling window (2100s normal, 7200s for test)
    window = 7200 if test else 2100
    recent_keys = []
    recent_posts = []
    for key, p in unique:
        t = _post_time(p)
        if t is None or time.time() - t <= window:
            recent_keys.append(key)
            recent_posts.append(p)
    logger.info("Posts within %ds window: %d", window, len(recent_posts))

    qualified = 0
    sent = 0
    matches = []
    debug_recent = []
    for key, post in zip(recent_keys, recent_posts):
        if not test:
            _mark_seen(key)
        result = groq_filter(post)
        if not result:
            debug_recent.append({
                "subreddit": post.get("subreddit", ""),
                "title": post.get("title", "")[:120],
                "qualification_status": "ERROR",
                "reason": f"groq call failed: {GROQ_LAST_ERROR}",
            })
            continue

        # Gate 2: Strict Python Gate
        status = (result.get("qualification_status") or "").upper()
        # Pass ONLY if status == "QUALIFIED" AND "DISQUALIFIED" not in status
        is_qualified = (status == "QUALIFIED") and ("DISQUALIFIED" not in status)

        budget_usd = (result.get("budget_usd") or "Not specified").strip()
        niche = (result.get("niche") or "").strip()
        creator = (result.get("creator") or "").strip()
        outreach_dm = (result.get("outreach_dm") or "").strip()
        link = post.get("link", "")

        if not is_qualified:
            debug_recent.append({
                "subreddit": post.get("subreddit", ""),
                "title": post.get("title", "")[:120],
                "qualification_status": status or "UNKNOWN",
                "budget": budget_usd,
                "reason": "disqualified by AI",
            })
            continue

        # Qualified lead - send Telegram card (Framify Lead Hub format)
        # Build clean card WITHOUT drafted DM - user will react to generate pitch
        qualified += 1
        matches.append(niche or post.get("title", "")[:60])

        # Ensure link is full Reddit URL
        if link and not link.startswith("http"):
            link = "https://www.reddit.com" + link

        # Build clean card WITHOUT "Drafted outreach DM:" prefix
        # User will react with 👍 or 🔥 to trigger the single Outreach Agent
        msg = (
            f"🎯 Framify Qualified Lead\n\n"
            f"Budget (USD): {budget_usd}\n"
            f"Niche: {niche}\n"
            f"Source: {link}\n\n"
            f"React with 👍 or 🔥 to have the Outreach Agent generate a tailored pitch."
        )

        if send_telegram(msg):
            sent += 1

        debug_recent.append({
            "subreddit": post.get("subreddit", ""),
            "title": post.get("title", "")[:120],
            "qualification_status": status,
            "budget": budget_usd,
            "niche": niche,
            "reason": "PASS",
        })

    if test:
        summary = (
            f"✅ Framify Gig Scout test run\n"
            f"Source: {source}\n"
            f"Posts fetched: {len(posts)}\n"
            f"Gate1 passed: {len(gate1_passed)}\n"
            f"Unique new: {len(unique)}\n"
            f"Within window ({window}s): {len(recent_posts)}\n"
            f"Qualified leads: {qualified}\n"
            f"Matches: {', '.join(matches) if matches else 'none'}"
        )
        tg_ok = send_telegram(summary)
        return {"ok": True, "status": "ok", "test": True, "source": source,
                "fetched": len(posts), "gate1_passed": len(gate1_passed),
                "unique": len(unique), "recent": len(recent_posts),
                "qualified": qualified, "debug_recent": debug_recent,
                "telegram_sent": tg_ok}

    logger.info("Scout run done: qualified=%d sent=%d", qualified, sent)
    return {"ok": True, "status": "ok", "source": source, "fetched": len(posts),
            "gate1_passed": len(gate1_passed), "unique": len(unique),
            "recent": len(recent_posts), "qualified": qualified, "sent": sent}


def start_background_loop(interval_minutes=60):
    def loop():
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