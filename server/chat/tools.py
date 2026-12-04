"""
Helpers the chat rules can call: Wikipedia, BBC News, calculator, time.
Only the Python standard library is used.
"""

import ast
import json
import math
import operator
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

USER_AGENT = "HaruV2-chatbot/2.0 (local hobby project)"
_cache = {}  # url -> (time, data); simple in-memory cache
CACHE_SECONDS = 15 * 60


def _get(url, timeout=6):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    _cache[url] = (time.time(), data)
    return data


# ---------------------------------------------------------------- Wikipedia

def wikipedia_summary(topic, sentences=2):
    """Return (title, short_text, full_text, url) or None if nothing found."""
    topic = topic.strip(" ?.!")
    if not topic:
        return None
    try:
        # 1) search, so "newtons 3rd law" finds "Newton's laws of motion"
        q = urllib.parse.urlencode({
            "action": "query", "list": "search", "srsearch": topic,
            "srlimit": 1, "format": "json",
        })
        found = json.loads(_get("https://en.wikipedia.org/w/api.php?" + q))
        hits = found.get("query", {}).get("search", [])
        if not hits:
            return None
        title = hits[0]["title"]

        # 2) fetch the summary of the best match
        page = json.loads(_get(
            "https://en.wikipedia.org/api/rest_v1/page/summary/"
            + urllib.parse.quote(title.replace(" ", "_"))
        ))
        full = (page.get("extract") or "").strip()
        if not full:
            return None
        parts = re.split(r"(?<=[.!?])\s+", full)
        short = " ".join(parts[:sentences])
        url = page.get("content_urls", {}).get("desktop", {}).get("page", "")
        return title, short, full, url
    except Exception as e:
        print("[wiki] failed:", e)
        return None


# ---------------------------------------------------------------- BBC News

BBC_FEEDS = {
    "top": "https://feeds.bbci.co.uk/news/rss.xml",
    "world": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "technology": "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    "business": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "sport": "https://feeds.bbci.co.uk/sport/rss.xml",
    "entertainment": "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
}
CATEGORY_ALIASES = {"tech": "technology", "sports": "sport", "games": "technology"}


def bbc_headlines(category="top", count=5):
    """Return a list of (title, link), or None on failure."""
    category = CATEGORY_ALIASES.get(category, category)
    url = BBC_FEEDS.get(category, BBC_FEEDS["top"])
    try:
        root = ET.fromstring(_get(url))
        items = []
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if title:
                items.append((title, link))
            if len(items) >= count:
                break
        return items or None
    except Exception as e:
        print("[news] failed:", e)
        return None


# ---------------------------------------------------------------- Calculator
# Safe maths: parse into a syntax tree and allow only numbers, operators and
# a few math functions. Never uses eval().

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}
_FUNCS = {
    "sqrt": math.sqrt, "root": math.sqrt, "sin": lambda x: math.sin(math.radians(x)),
    "cos": lambda x: math.cos(math.radians(x)), "tan": lambda x: math.tan(math.radians(x)),
    "log": math.log10, "ln": math.log, "abs": abs, "round": round,
    "factorial": math.factorial,
}
_CONSTS = {"pi": math.pi, "e": math.e}

_WORDS = [
    (r"\bplus\b", "+"), (r"\bminus\b", "-"), (r"\b(times|multiplied by|x)\b", "*"),
    (r"\b(divided by|over)\b", "/"), (r"\b(to the power of|power|\^)\b", "**"),
    (r"\^", "**"), (r"\bmod(ulo)?\b", "%"), (r"\bsquare root of\b", "sqrt "),
    (r"×", "*"), (r"÷", "/"),
]


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCS and len(node.args) == 1):
        arg = _eval(node.args[0])
        if node.func.id == "factorial" and arg > 500:
            raise ValueError("too large")
        return _FUNCS[node.func.id](arg)
    raise ValueError("unsupported expression")


def calculate(expr):
    """Return a number, or None if expr isn't valid maths."""
    expr = expr.lower().strip(" ?=.")
    for pat, rep in _WORDS:
        expr = re.sub(pat, rep, expr)
    # "sqrt 16" -> "sqrt(16)"
    expr = re.sub(r"\b(" + "|".join(_FUNCS) + r")\s+([\d.]+)", r"\1(\2)", expr)
    if not re.search(r"\d", expr) or len(expr) > 200:
        return None
    try:
        result = _eval(ast.parse(expr, mode="eval"))
    except Exception:
        return None
    if isinstance(result, float):
        if result.is_integer() and abs(result) < 1e15:
            result = int(result)
        else:
            result = round(result, 6)
    return result


# ---------------------------------------------------------------- Time

def browser_now(tz_offset_minutes):
    """Current time in the user's timezone (offset from JS getTimezoneOffset)."""
    try:
        offset = -int(tz_offset_minutes)
    except (TypeError, ValueError):
        offset = 0
    return datetime.now(timezone.utc) + timedelta(minutes=offset)
