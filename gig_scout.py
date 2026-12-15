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
GROQ_STEP1_MODEL = "openai/gpt-oss-20b"    # hiring intent classifier (~1500 chars)
GROQ_STEP2_MODEL = "openai/gpt-oss-120b"   # budget & fit qualifier (structured JSON)
GROQ_MIN_INTERVAL = 2.1                    # seconds between Groq calls (30 RPM free tier)
_GROQ_LAST_CALL = 0.0
_GROQ_LOCK = threading.Lock()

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


# Rule A: Reject [for hire] variations (for-hire, for_hire, for hire)
FOR_HIRE_REGEX = re.compile(r'\bfor[\s\-_]*hire\b', re.IGNORECASE)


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


# Hard pre-filters for client-intent + service keywords (Gate 1c)
CLIENT_INTENT_PATTERNS = [
    r'\b(looking for|need|seeking|want|hiring|require)\b',
    r'\b(looking to hire|want to hire|need someone|need an|need a)\b',
    r'\b(posting|job|gig|project|work|task)\b',
    r'\b(budget|pay|paying|rate|compensation)\b',
]

SERVICE_KEYWORDS = [
    # Video editing
    "video editing", "video editor", "edit", "editing", "editor",
    "youtube", "youtube video", "youtube editor",
    "shorts", "reels", "tiktok", "vertical", "short-form", "short form",
    "clipping", "clips", "highlight", "highlights",
    "talking head", "talking-head", "a-roll", "b-roll",
    "pacing", "storytelling", "retention", "engagement",
    # Thumbnails
    "thumbnail", "thumbnails", "thumb",
    # Graphic design / brand / ad design
    "graphic design", "graphic designer", "brand design", "ad design",
    "ad creative", "creative design", "social media design",
    "motion graphics", "motion graphic", "animation", "animator",
    "after effects", "aftereffects", "ae", "blender", "3d", "c4d",
    # UGC creator ads
    "ugc", "creator ad", "creator ads", "ugc creator", "ugc video",
    "spark ad", "spark ads", "whitelisting", "whitelist",
    # Color grading / sound design
    "color grading", "colour grading", "colorist", "colourist",
    "sound design", "audio", "mixing", "mastering", "voiceover",
]


def _has_client_intent(text):
    """Check if text contains client hiring intent patterns."""
    text_lower = text.lower()
    return any(re.search(pattern, text_lower) for pattern in CLIENT_INTENT_PATTERNS)


def _has_service_keyword(text):
    """Check if text contains relevant service keywords."""
    text_lower = text.lower()
    return any(kw in text_lower for kw in SERVICE_KEYWORDS)


# Hard rejection patterns (Gate 1d) - explicit disqualifiers
REJECTION_PATTERNS = [
    # Freelancer offering services
    r'\b(i (?:edit|do|make|create|offer|provide|can|am|available))\b',
    r'\b(my (?:rates|services|portfolio|work|reel|prices|price))\b',
    r'\b(freelancer|for hire|available for|looking for work|open to (?:commissions|work))\b',
    r'\b(hire me|dm me for|contact me for|message me for)\b',
    # Job employee (salaried, hourly, full-time, part-time, W-2, on payroll)
    r'\b(salary|salaried|hourly|full.time|part.time|w.?2|on.payroll|payroll|employee|employment)\b',
    r'\b(monthly retainer|retainer fee|fixed monthly|per month|monthly salary)\b',
    # Unpaid / revenue-share / deferred / exposure
    r'\b(unpaid|free|exposure|rev.?share|revenue.?share|profit.?split|deferred|no.?pay|no.?budget)\b',
    r'\b(for exposure|for portfolio|for experience|trade for|barter)\b',
    # Portfolio / showcase posts
    r'\b(portfolio|showcase|my work|reel|demo reel|sample|examples of my)\b',
    # Automod / megathread / weekly recurring threads
    r'\b(automod|auto.?mod|megathread|mega.?thread|weekly thread|monthly thread|sticky)\b',
    r'\b(motivational monday|feedback friday|self.?promotion|promo friday|weekly critique|weekly discussion|daily discussion|introduce yourself)\b',
    r'\b(welcome wednesday|thursday thoughts|friday feedback|saturday showcase|sunday review)\b',
]


def _has_rejection_signal(text):
    """Check if text contains explicit rejection signals (freelancer, employee, unpaid, etc.)."""
    text_lower = text.lower()
    return any(re.search(pattern, text_lower) for pattern in REJECTION_PATTERNS)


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


def _groq_pace():
    """Enforce minimum interval between Groq calls (free tier: 30 RPM)."""
    global _GROQ_LAST_CALL
    with _GROQ_LOCK:
        now = time.time()
        elapsed = now - _GROQ_LAST_CALL
        if elapsed < GROQ_MIN_INTERVAL:
            time.sleep(GROQ_MIN_INTERVAL - elapsed)
        _GROQ_LAST_CALL = time.time()


def _groq_call(model, system_prompt, post):
    """Single Groq chat call with 429 backoff / retry-after pacing."""
    api_key = _env("GROQ_API_KEY")
    if not api_key:
        return None, "GROQ_API_KEY not set"
    user = json.dumps({"title": post.get("title", ""), "content": post.get("content", "")[:1500]})
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
    }
    last_err = ""
    for attempt in range(3):
        _groq_pace()
        req = urllib.request.Request(
            GROQ_URL,
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
                    "User-Agent": BROWSER_UA},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
                content = data["choices"][0]["message"]["content"]
                return json.loads(_strip_json_fences(content)), ""
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}"
            try:
                last_err += ": " + e.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            if e.code == 429:
                # Honor Retry-After header if present
                retry_after = e.headers.get("Retry-After", "") if hasattr(e, "headers") else ""
                try:
                    wait = float(retry_after) if retry_after else GROQ_MIN_INTERVAL * (attempt + 1)
                except Exception:
                    wait = GROQ_MIN_INTERVAL * (attempt + 1)
                logger.warning("Groq 429 on %s, backing off %.1fs: %s", model, wait, last_err)
                time.sleep(min(wait, 30.0))
                continue
            if e.code in (400, 401, 403, 404):
                logger.error("Groq non-retryable %s on %s: %s", e.code, model, last_err)
                return None, last_err
            logger.warning("Groq %s on %s, retrying: %s", e.code, model, last_err)
            time.sleep(GROQ_MIN_INTERVAL * (attempt + 1))
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            logger.warning("Groq call failed on %s: %s", model, last_err)
            time.sleep(GROQ_MIN_INTERVAL)
    return None, last_err


# Step 1 system prompt — hiring intent classifier (fast, cheap model)
GROQ_STEP1_SYSTEM = (
    "You are a fast hiring-intent classifier for Scalefinity. "
    "Given a Reddit post title + body, decide if the post is written by a GENUINE CLIENT "
    "looking to HIRE someone for creative/video work. "
    "Return STRICT JSON only: {\"is_hiring_client\": true|false, \"reason\": \"<one sentence>\"}. "
    "Return is_hiring_client=true ONLY when a client is seeking to hire/pay a freelancer/editor "
    "for video editing, thumbnails, graphic design, UGC ads, motion graphics, animation, "
    "color grading, sound design, or similar creative work. "
    "Return is_hiring_client=false for freelancers offering services (\"for hire\", \"available for work\", "
    "\"I edit videos\", \"my rates\", \"hire me\", \"looking for work\", \"portfolio\", \"open to commissions\"), "
    "job employees (salaried, hourly, full-time, part-time, W-2, on payroll, monthly retainer), "
    "unpaid/revenue-share/deferred/exposure deals, and non-hiring chatter."
)

# Step 2 system prompt — budget & fit qualifier (larger model, structured JSON)
GROQ_STEP2_SYSTEM = (
    "You are a lead qualifier for Scalefinity (https://scalefinitymedia.com/#work). "
    "Given a Reddit post from a genuine hiring client, return STRICT JSON only with fields: "
    "niche (short description, e.g. \"Video editing for YouTube (storytelling, pacing)\"), "
    "creator (Reddit author username), "
    "budget_usd (e.g. \"100 USD\" or \"Not specified\"), "
    "summary (one sentence describing the job), "
    "qualified (true|false). "
    ""
    "QUALIFIED=true ONLY when ALL are true: "
    "1) The post is a genuine client looking to hire (not a freelancer offering services). "
    "2) Scope matches Scalefinity services: video editing (YouTube long-form, Reels/Shorts, clipping, "
    "   talking-head, promo), UGC creator ads, thumbnails, graphic/brand/ad design, motion graphics, "
    "   animation, color grading, sound design. "
    "3) Payment is per-video, per-asset, or per-project (strictly DISQUALIFIED if salaried, "
    "   full-time/part-time employee, hourly wage, fixed monthly retainer, OR pure revenue-share/"
    "   profit-split/unpaid deals). "
    "4) TIERED BUDGET RULE — explicit budget must meet the correct tier threshold: "
    "   - SHORT-FORM (Shorts / Reels / TikToks / vertical short-form editing): >= $20 USD "
    "     DISQUALIFY if explicitly <$20 total (e.g. \"$10\", \"$25\", \"$45 per short\", \"Under $20\"). "
    "   - LONG-FORM / OTHER (YouTube long-form, thumbnails, graphic design, motion graphics, animation, "
    "     color grading, sound design, UGC creator ads, other projects): >= $70 USD "
    "     DISQUALIFY if explicitly <$70 total (e.g. \"$50\", \"$75\", \"Under $70\", \"Budget $20-60\"). "
    "   - UNSTATED / NEGOTIABLE (\"Not specified\", \"Negotiable\", \"DM for rates\", \"Flexible\", "
    "     range including >= tier threshold): PASSES if genuine hiring client offering paid per-video/per-project work. "
    "   - ACCEPT EXAMPLES: \"$20 per short\", \"$75 per reel\", \"$100 per video\", \"$200 per edit\", "
    "     \"$500-1000\", \"$150 per video\", \"Negotiable\", \"Not specified\", \"DM for rates\". "
    "   - REJECT EXAMPLES: \"$10 per short\", \"$25 per reel\", \"$45 per tiktok\", \"$50 per video\", "
    "     \"$75 per video\", \"Under $20\", \"Under $70\", \"Budget $10\", \"Hourly\", \"Salary\", "
    "     \"Monthly retainer\", \"Revenue share\", \"Unpaid\", \"For exposure\". "
    "If any rule fails, set qualified=false. "
    "summary: one sentence describing the client's job ask. "
    "Return ONLY valid JSON."
)


def groq_qualify(post):
    """2-step Groq qualification chain.
    Step 1: gpt-oss-20b hiring-intent classifier.
    Step 2: gpt-oss-120b budget & fit qualifier (structured JSON).
    Returns (result_dict, error_string). On success result_dict has:
    qualified, budget_usd, niche, summary, creator, step1_reason.
    FAIL-CLOSED: If GROQ_API_KEY missing, timeout, 429, invalid JSON, or qualified!=true → DROP silently.
    """
    api_key = _env("GROQ_API_KEY")
    if not api_key:
        GROQ_LAST_ERROR = "GROQ_API_KEY not set"
        logger.error("GROQ_API_KEY not set")
        return None, "GROQ_API_KEY not set"

    # Step 1: hiring intent classification
    result1, err1 = _groq_call(GROQ_STEP1_MODEL, GROQ_STEP1_SYSTEM, post)
    if not result1:
        GROQ_LAST_ERROR = f"step1 failed: {err1}"
        logger.error("Groq step1 (hiring intent) failed: %s", err1)
        return None, GROQ_LAST_ERROR

    if not result1.get("is_hiring_client"):
        reason = result1.get("reason", "not a hiring client")
        GROQ_LAST_ERROR = f"step1 rejected: {reason}"
        logger.debug("Step1 rejected: %s — %s", post.get("title", "")[:80], reason)
        # Not an error — deliberately disqualified
        return {"qualified": False, "disqualified_reason": reason, "step1": result1}, ""

    # Step 2: budget & fit qualification
    result2, err2 = _groq_call(GROQ_STEP2_MODEL, GROQ_STEP2_SYSTEM, post)
    if not result2:
        GROQ_LAST_ERROR = f"step2 failed: {err2}"
        logger.error("Groq step2 (budget & fit) failed: %s", err2)
        return None, GROQ_LAST_ERROR

    result2["step1"] = result1
    result2["step1_reason"] = result1.get("reason", "")
    logger.info("Groq qualify: qualified=%s budget=%s niche=%s title=%s",
                result2.get("qualified"), result2.get("budget_usd"),
                result2.get("niche"), post.get("title", "")[:60])
    return result2, ""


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

    # =========================================================
    # HARD PRE-FILTERS (Gates 1a-1e) - NO AI, FAIL-FAST
    # =========================================================
    gate1_passed = []
    gate1_rejects = {
        "for_hire_in_title": 0,
        "invalid_body": 0,
        "freelancer_signals": 0,
        "no_client_intent": 0,
        "no_service_keyword": 0,
        "rejection_signals": 0,
        "automod_megathread": 0
    }

    # Pre-compile automod/megathread patterns for early rejection
    AUTOMOD_MEGATHREAD_PATTERNS = [
        r'motivational monday', r'feedback friday', r'self.?promotion', r'promo friday',
        r'weekly critique', r'weekly discussion', r'daily discussion', r'introduce yourself',
        r'welcome wednesday', r'thursday thoughts', r'friday feedback', r'saturday showcase',
        r'sunday review', r'megathread', r'auto.?mod', r'sticky'
    ]
    AUTOMOD_REGEX = [re.compile(p, re.IGNORECASE) for p in AUTOMOD_MEGATHREAD_PATTERNS]

    def _is_automod_megathread(text):
        return any(rx.search(text) for rx in AUTOMOD_REGEX)

    for p in posts:
        raw_title = p.get("title", "")
        raw_content = p.get("content", "")
        title_lower = raw_title.lower()
        content_lower = raw_content.lower()
        combined_text = title_lower + " " + content_lower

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

        # Gate 1c: Reject automod/megathread/weekly recurring posts EXPLICITLY
        if _is_automod_megathread(combined_text):
            gate1_rejects["automod_megathread"] += 1
            logger.debug("Gate1c reject [Automod/Megathread]: %s", raw_title[:80])
            continue

        # Gate 1d: Require client-intent phrase + service keyword (HARD FILTER)
        if not _has_client_intent(combined_text):
            gate1_rejects["no_client_intent"] += 1
            logger.debug("Gate1d reject [No client intent]: %s", raw_title[:80])
            continue

        if not _has_service_keyword(combined_text):
            gate1_rejects["no_service_keyword"] += 1
            logger.debug("Gate1d reject [No service keyword]: %s", raw_title[:80])
            continue

        # Gate 1e: Explicit rejection signals (freelancer, employee, unpaid, etc.)
        if _has_rejection_signal(combined_text):
            gate1_rejects["rejection_signals"] += 1
            logger.debug("Gate1e reject [Rejection signal]: %s", raw_title[:80])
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
    budget_ok = filter_budget([p for _, p in unique])
    ok_keys = {p.get("guid") or p.get("link") for p in budget_ok}
    unique = [(k, p) for k, p in unique if k in ok_keys]
    logger.info("After budget pre-filter: %d", len(unique))

    # Rolling window: 35 min (2100s) for both normal and test - prevents megathread flood
    # Test mode just adds debug output, doesn't widen the time window
    window = 2100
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

    # HARD CAP: max 5 Telegram lead notifications per run
    MAX_TELEGRAM_PER_RUN = 5

    for key, post in zip(recent_keys, recent_posts):
        if not test:
            _mark_seen(key)
        result, err = groq_qualify(post)
        if result is None:
            debug_recent.append({
                "subreddit": post.get("subreddit", ""),
                "title": post.get("title", "")[:120],
                "qualification_status": "ERROR",
                "reason": f"groq call failed: {err or GROQ_LAST_ERROR}",
            })
            continue

        # Step 1 already rejected non-hiring-clients — treat as disqualified (not an error)
        if not result.get("qualified") and not result.get("disqualified_reason"):
            # qualified explicitly False from step 2
            debug_recent.append({
                "subreddit": post.get("subreddit", ""),
                "title": post.get("title", "")[:120],
                "qualification_status": "DISQUALIFIED",
                "budget": result.get("budget_usd", "Not specified"),
                "reason": "disqualified by AI (budget/fit)",
            })
            continue

        if result.get("disqualified_reason"):
            debug_recent.append({
                "subreddit": post.get("subreddit", ""),
                "title": post.get("title", "")[:120],
                "qualification_status": "DISQUALIFIED",
                "reason": f"step1: {result['disqualified_reason']}",
            })
            continue

        # Qualified lead — FAIL-CLOSED: only proceed if qualified == true
        if result.get("qualified") is not True:
            debug_recent.append({
                "subreddit": post.get("subreddit", ""),
                "title": post.get("title", "")[:120],
                "qualification_status": "DISQUALIFIED",
                "reason": "qualified != true (fail-closed)",
            })
            continue

        qualified += 1
        budget_usd = (result.get("budget_usd") or "Not specified").strip()
        niche = (result.get("niche") or "").strip()
        creator = (result.get("creator") or "").strip()
        summary = (result.get("summary") or "").strip()
        link = post.get("link", "")
        matches.append(niche or post.get("title", "")[:60])

        # Ensure link is full Reddit URL
        if link and not link.startswith("http"):
            link = "https://www.reddit.com" + link

        # Build clean card WITHOUT drafted DM - user will react to generate pitch
        msg = (
            f"🎯 Framify Qualified Lead\n\n"
            f"Budget (USD): {budget_usd}\n"
            f"Niche: {niche}\n"
            f"Source: {link}\n\n"
            f"React with 👍 or 🔥 to have the Outreach Agent generate a tailored pitch."
        )

        # HARD CAP: max 5 Telegram notifications per run
        if sent < MAX_TELEGRAM_PER_RUN:
            if send_telegram(msg):
                sent += 1
        else:
            logger.info("Telegram cap reached (%d), skipping send for: %s", MAX_TELEGRAM_PER_RUN, post.get("title", "")[:60])

        debug_recent.append({
            "subreddit": post.get("subreddit", ""),
            "title": post.get("title", "")[:120],
            "qualification_status": "QUALIFIED",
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
            "unique_posts": unique,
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