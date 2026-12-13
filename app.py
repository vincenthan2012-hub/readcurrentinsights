# -*- coding: utf-8 -*-
"""
英语时文阅读工作台 · 本地版
- 新闻池：NPR + CGTN / Google News RSS / 中新网，SQLite 持久化
- 分级改写：调用用户自填的 OpenAI 兼容大模型（通用 Base URL / 模型 / 密钥）
- 发音：Python edge-tts 生成真实 mp3，音色可选并保存
- 输出：单文件 HTML 导出（含音色选择 + PDF/图片）
"""
import os
import re
import io
import json
import html
import time
import hashlib
import sqlite3
import asyncio
import threading
import requests
from urllib.parse import quote_plus
from datetime import datetime, timezone
from flask import Flask, request, jsonify, send_from_directory, send_file, Response
import edge_tts
from bs4 import BeautifulSoup

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
STATIC_DIR = os.path.join(BASE, "static")
AUDIO_DIR = os.path.join(DATA_DIR, "audio")
DB_PATH = os.path.join(DATA_DIR, "news.db")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
os.makedirs(AUDIO_DIR, exist_ok=True)

app = Flask(__name__, static_folder=None)
_db_lock = threading.RLock()
_DB_BUSY_MS = 30000

# ---------------------------------------------------------------- 常量
LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"]
GRADE_LEVEL = {"primary": "A2", "junior": "B1", "senior": "B2"}
TOPIC_LABELS = {
    "culture": "传统文化", "people": "人物风采", "sports": "体育健康", "society": "社会热点",
    "tech": "科技创新", "environment": "环境保护", "growth": "个人成长", "business": "商业动态",
}
TOPIC_MIN_SCORE = 1
GOOGLE_NEWS_RSS = "https://news.google.com/rss/search"
GOOGLE_NEWS_QUERIES = {
    "culture": "中国传统文化 OR 非遗 OR 文物 OR 博物馆",
    "people": "人物专访 OR 科学家 OR 劳动模范 OR 见义勇为",
    "sports": "体育 OR 运动 OR 奥运 OR 足球 OR 篮球",
    "society": "社会民生 OR 法治 OR 政策 OR 热点",
    "tech": "科技创新 OR 人工智能 OR 芯片 OR 航天",
    "environment": "环境保护 OR 生态 OR 气候 OR 碳中和",
    "growth": "青年成长 OR 大学生 OR 就业 OR 创业 OR 教育",
    "business": "财经 OR 经济 OR 商业 OR 股市 OR 企业",
}
# CGTN RSS（见 https://www.cgtn.com/subscribe/rss ）
CGTN_RSS_SECTION = "https://www.cgtn.com/subscribe/rss/section/{section}.xml"
CGTN_SECTIONS_BY_TOPIC = {
    "culture": ["culture", "china"],
    "people": ["china", "opinion"],
    "sports": ["sports"],
    "society": ["china", "politics", "world"],
    "tech": ["tech-sci", "china"],
    "environment": ["nature", "world"],
    "growth": ["china", "opinion"],
    "business": ["business"],
}
CGTN_SECTION_PRIMARY = {
    "sports": {"sports"}, "tech": {"tech-sci"}, "business": {"business"},
    "environment": {"nature"},
}

# refresh 时 provider 与前端「新闻来源」sourceKind 对应
FEED_PROVIDER_KIND = {
    "npr": "npr", "cgtn": "cgtn", "googlenews": "googlenews", "cn": "cn",
}

# 每话题：NPR + CGTN + Google News RSS + 中新网兜底
FEEDS = {
    "culture": [("npr", "1008", "NPR Culture", "en"),
                ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
                ("cn", "culture", "中国新闻网·文化", "zh")],
    "people": [("npr", "1019", "NPR Books & Authors", "en"),
               ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
               ("cn", "importnews", "中国新闻网·要闻", "zh")],
    "sports": [("npr", "1001", "NPR News", "en"),
               ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
               ("cn", "sports", "中国新闻网·体育", "zh")],
    "society": [("npr", "1001", "NPR News", "en"),
                ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
                ("cn", "society", "中国新闻网·社会", "zh")],
    "tech": [("npr", "1007", "NPR Science", "en"),
             ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
             ("cn", "it", "中国新闻网·IT", "zh")],
    "environment": [("npr", "1004", "NPR World", "en"),
                    ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
                    ("cn", "world", "中国新闻网·国际", "zh")],
    "growth": [("npr", "1128", "NPR Health", "en"),
               ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
               ("cn", "edu", "中国新闻网·教育", "zh")],
    "business": [("npr", "1006", "NPR Business", "en"),
                 ("cgtn", "", "CGTN", "en"), ("googlenews", "", "Google News", "zh"),
                 ("cn", "finance", "中国新闻网·财经", "zh")],
}

# 中文标题话题匹配（聚合/Google 要闻跨板块，需按关键词归类）
TOPIC_KEYWORDS = {
    "culture": [
        "文化", "传统", "非遗", "文物", "博物馆", "考古", "遗产", "民俗", "文明", "古籍", "敦煌",
        "汉字", "诗词", "汉服", "京剧", "书法", "绘画", "茶道", "节庆", "春节", "中秋", "端午",
        "国风", "文旅", "古城", "古镇", "老字号", "老厂", "传承", "文脉", "国潮", "手艺", "戏曲",
        "非物质文化遗产", "历史", "典故",
    ],
    "people": [
        "人物", "科学家", "院士", "模范", "致敬", "功勋", "志愿者", "工作者", "工匠", "大师", "楷模",
        "医生", "教师", "英雄", "获得者", "感人事迹", "奋斗者", "建设者", "获奖者", "专访",
        "访谈", "对话", "突出贡献", "最美", "采访", "书记", "校长", "教授",
    ],
    "sports": [
        "体育", "奥运", "冬奥", "亚运", "足球", "篮球", "马拉松", "游泳", "网球", "健身", "运动员",
        "冠军", "赛事", "联赛", "世界杯", "全运会", "NBA", "乒乓球", "羽毛球", "冰雪", "八强",
        "洲际", "球员", "教练", "举重", "田径", "国乒", "男篮", "男足",
    ],
    "society": [
        "社会", "民生", "法治", "政策", "调查", "事故", "救援", "突发", "热点", "监管", "整治",
        "公安", "法院", "检察", "通报", "回应", "发布会", "房价", "养老", "户籍", "交通",
    ],
    "tech": [
        "科技", "创新", "人工智能", "AI", "芯片", "航天", "卫星", "量子", "5G", "6G", "机器人",
        "数字", "算力", "科创", "研发", "专利", "无人机", "新能源", "电池", "半导体", "智造",
        "制造", "机器", "智能", "互联网", "信息化",
    ],
    "environment": [
        "环境", "生态", "气候", "碳", "减排", "污染", "治理", "低碳", "保护", "野生动物", "森林",
        "湖泊", "河流", "沙尘", "天气", "暴雪", "暴雨", "台风", "干旱", "物种", "国家公园",
        "岭南", "绿水青山", "可持续", "防灾",
    ],
    "growth": [
        "青年", "大学生", "就业", "创业", "成长", "励志", "梦想", "志愿", "实习", "职场", "留学",
        "圆梦", "奋斗", "自强", "素养", "心理", "生涯", "升学", "支教", "村官", "基层", "新生",
        "生活", "转型",
    ],
    "business": [
        "经济", "财经", "商业", "市场", "企业", "股市", "金融", "银行", "投资", "贸易", "消费",
        "油价", "房价", "出口", "进口", "GDP", "并购", "上市", "营收", "利润", "免税", "自贸",
        "产业", "工厂", "制造", "调控", "人民币",
    ],
}
TOPIC_KEYWORDS_EN = {
    "culture": ["culture", "heritage", "tradition", "museum", "festival", "film", "art", "history"],
    "people": ["people", "scientist", "hero", "interview", "premier", "leader", "community"],
    "sports": ["sport", "olympic", "football", "basketball", "athlete", "championship", "marathon"],
    "society": ["society", "policy", "law", "government", "development", "livelihood", "reform"],
    "tech": ["tech", "technology", "AI", "artificial intelligence", "innovation", "science", "digital"],
    "environment": ["environment", "climate", "ecology", "green", "carbon", "nature", "wildlife"],
    "growth": ["youth", "education", "student", "employment", "career", "learning", "startup"],
    "business": ["economy", "economic", "business", "market", "trade", "finance", "enterprise"],
}

# ---------------------------------------------------------------- 配置文件
DEFAULT_CONFIG = {
    "base_url": "",     # 例如 https://api.deepseek.com/v1 或 https://api.openai.com/v1
    "model": "",        # 例如 deepseek-chat / gpt-4o-mini
    "api_key": "",      # 用户密钥，仅存本地 config.json
    "temperature": 0.7,
    "system_prompt": "",
}

def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg

def save_config(cfg):
    merged = load_config()
    for k in DEFAULT_CONFIG:
        if k in cfg:
            merged[k] = cfg[k]
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    return public_config(merged)

def public_config(cfg):
    """对外返回时隐藏密钥，仅露出末 4 位。"""
    key = cfg.get("api_key", "")
    masked = ("*" * 8 + key[-4:]) if key else ""
    return {
        "base_url": cfg.get("base_url", ""),
        "model": cfg.get("model", ""),
        "api_key_set": bool(key),
        "api_key_masked": masked,
        "temperature": cfg.get("temperature", 0.7),
        "system_prompt": cfg.get("system_prompt", ""),
        # 密钥可选：本地 Ollama / 免密钥兼容接口无需 key
        "ready": bool(cfg.get("base_url") and cfg.get("model")),
    }

# ---------------------------------------------------------------- 数据库
def db():
    conn = sqlite3.connect(DB_PATH, timeout=_DB_BUSY_MS / 1000.0)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={_DB_BUSY_MS}")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

def init_db():
    conn = db()
    conn.execute("""
    CREATE TABLE IF NOT EXISTS news (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        topic TEXT,
        topic_label TEXT,
        url TEXT UNIQUE,
        source TEXT,
        published TEXT,
        summary TEXT,
        raw_text TEXT,
        language TEXT DEFAULT 'en',
        origin TEXT DEFAULT 'rss',
        created_at TEXT
    )
    """)
    # 兼容已有数据库：新增全文抓取标记列
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(news)")}
    if "full_fetched" not in cols:
        conn.execute("ALTER TABLE news ADD COLUMN full_fetched INTEGER DEFAULT 0")
    conn.commit()
    conn.close()

SOURCE_KIND_LABELS = {
    "cgtn": "CGTN", "googlenews": "Google News", "cn": "中新网", "npr": "NPR", "seed": "内置",
}
SOURCE_KIND_RANK = {"cgtn": 0, "googlenews": 1, "npr": 2, "cn": 3, "seed": 9}

def source_kind(origin, language):
    origin = origin or "rss"
    lang = language or "en"
    if origin == "cgtn":
        return "cgtn"
    if origin in ("googlenews", "chinadaily"):
        return "googlenews"
    if origin == "juhe":
        return "cn"
    if origin in ("seed", "demo"):
        return "seed"
    if lang == "en":
        return "npr"
    return "cn"

def body_word_count(text, lang):
    """原文正文字数：英文按词，中文按非空白字符。"""
    t = (text or "").strip()
    if not t:
        return 0
    if (lang or "en") == "zh":
        return len(re.sub(r"\s+", "", t))
    return len(re.findall(r"[A-Za-z0-9'’-]+", t))

def row_to_dict(r):
    origin = r["origin"] or "rss"
    lang = r["language"] or "en"
    sk = source_kind(origin, lang)
    body = r["raw_text"] or r["summary"] or ""
    wc = body_word_count(body, lang)
    return {
        "id": str(r["id"]),
        "title": r["title"], "topic": r["topic"] or "",
        "topicLabel": r["topic_label"] or "", "source": r["source"] or "",
        "published": r["published"] or "", "summary": r["summary"] or "",
        "rawText": r["raw_text"] or "", "language": lang,
        "url": r["url"] or "", "origin": origin,
        "sourceKind": sk, "sourceKindLabel": SOURCE_KIND_LABELS.get(sk, sk),
        "fullFetched": bool(r["full_fetched"]) if "full_fetched" in r.keys() else False,
        "bodyWordCount": wc,
    }

# ---------------------------------------------------------------- RSS 解析
def decode_entities(s):
    s = html.unescape(s)
    return re.sub(r"\]\]>", "", s).strip()

def clean_text(s):
    s = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", s or "")
    s = re.sub(r"<[^>]*>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()

def html_fragment_to_text(fragment):
    if not fragment:
        return ""
    frag = re.sub(r"<!\[CDATA\[([\s\S]*?)\]\]>", r"\1", fragment)
    try:
        txt = BeautifulSoup(frag, "html.parser").get_text(" ", strip=True)
    except Exception:
        txt = clean_text(frag)
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()

def looks_like_html_snippet(text):
    t = (text or "").strip().lower()
    if not t:
        return False
    return "<a " in t or "<font" in t or (t.count("<") >= 2 and ">" in t)

def text_quality_ok(text, title=""):
    t = (text or "").strip()
    if len(t) < 80 or looks_like_html_snippet(t):
        return False
    title = (title or "").strip()
    if title and t == title:
        return False
    return True

BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.9",
}

def resolve_article_url(url, timeout=22):
    """Google News RSS 链接多为跳转页，解析为媒体站正文 URL。"""
    if not url or "news.google.com" not in url:
        return url
    try:
        r = requests.get(url, timeout=timeout, headers=BROWSER_HEADERS, allow_redirects=True)
        if r.url and r.url.startswith("http") and "news.google.com" not in r.url:
            return r.url
        if not r.content:
            return url
        soup = BeautifulSoup(r.content, "html.parser")
        canonical = soup.select_one('link[rel="canonical"][href]')
        if canonical:
            href = canonical.get("href", "").strip()
            if href.startswith("http") and "google.com" not in href:
                return href
        og = soup.select_one('meta[property="og:url"][content]')
        if og:
            href = og.get("content", "").strip()
            if href.startswith("http") and "google.com" not in href:
                return href
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href.startswith("http"):
                continue
            if any(x in href for x in ("google.com", "googleusercontent.com", "gstatic.com")):
                continue
            if re.search(r"/(article|news|content|a/\d{8}|dy/)", href, re.I) or len(href) > 40:
                return href
    except Exception:
        pass
    return url

def tag(block, name):
    m = re.search(r"<" + name + r"(?:\s[^>]*)?>([\s\S]*?)</" + name + r">", block, re.I)
    return m.group(1) if m else ""

def fetch_feed(url, timeout=12, browser=False):
    ua = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36") if browser else "english-reading-workbench/1.0"
    try:
        r = requests.get(url, timeout=timeout, headers={
            "User-Agent": ua,
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        })
        if r.status_code == 200 and r.content:
            return r.content.decode("utf-8", errors="ignore")
    except Exception:
        pass
    return ""

def parse_items(xml_text, source_name, language, topic, seen):
    blocks = re.findall(r"<item>[\s\S]*?</item>", xml_text or "", re.I)
    parsed = []
    for b in blocks:
        title = clean_text(tag(b, "title"))
        link = decode_entities(tag(b, "link") or tag(b, "alink"))
        if not title or not link or link in seen or len(title) <= 5:
            continue
        desc_raw = tag(b, "content:encoded") or tag(b, "description")
        raw = html_fragment_to_text(desc_raw)
        if "news.google.com" in link:
            link = resolve_article_url(link)
            if not text_quality_ok(raw, title):
                raw = title
        parsed.append({
            "title": title, "url": link, "raw_text": raw[:5000],
            "published": decode_entities(tag(b, "pubDate")),
            "source": source_name, "language": language, "topic": topic,
        })
        seen.add(link)
    parsed.sort(key=lambda x: x["published"], reverse=True)
    return parsed

def topic_relevance(topic, title, body=""):
    """标题/摘要与话题关键词的匹配分，越高越相关。"""
    text = f"{title or ''} {body or ''}"
    if not text.strip():
        return 0
    score = 0
    for kw in TOPIC_KEYWORDS.get(topic, []):
        if kw.lower() in text.lower():
            score += 2 if len(kw) >= 3 else 1
    for kw in TOPIC_KEYWORDS_EN.get(topic, []):
        if kw.lower() in text.lower():
            score += 2 if len(kw) >= 4 else 1
    return score

def best_topic_for_text(title, body=""):
    scores = {t: topic_relevance(t, title, body) for t in TOPIC_KEYWORDS}
    best, val = max(scores.items(), key=lambda x: x[1])
    return best if val > 0 else None

def google_news_feed_url(topic):
    query = GOOGLE_NEWS_QUERIES.get(topic, TOPIC_LABELS.get(topic, "新闻"))
    q = f"{query} when:7d"
    return (f"{GOOGLE_NEWS_RSS}?q={quote_plus(q)}"
            "&hl=zh-CN&gl=CN&ceid=CN:zh-Hans")

def google_news_items_for_topic(topic, seen, limit=5):
    url = google_news_feed_url(topic)
    xml_text = fetch_feed(url, timeout=22, browser=True)
    if not xml_text:
        return [], False
    label = TOPIC_LABELS.get(topic, topic)
    source_name = f"Google News·{label}"
    items = rss_items_for_topic(xml_text, source_name, "zh", topic, seen, limit=limit)
    return items, bool(items)

def rss_items_for_topic(xml_text, source_name, language, topic, seen, limit=3):
    items = parse_items(xml_text, source_name, language, topic, seen)
    matched = [it for it in items if topic_relevance(topic, it["title"], it["raw_text"])
               >= TOPIC_MIN_SCORE]
    chosen = matched if matched else items
    chosen.sort(key=lambda it: topic_relevance(topic, it["title"], it["raw_text"]), reverse=True)
    return chosen[:limit]

def cgtn_section_title(slug):
    names = {
        "china": "China", "world": "World", "politics": "Politics", "business": "Business",
        "sports": "Sports", "culture": "Culture", "nature": "Nature", "opinion": "Opinion",
        "tech-sci": "Tech & Sci", "travel": "Travel",
    }
    return names.get(slug, slug.replace("-", " ").title())

def cgtn_items_for_topic(topic, seen, limit=5):
    sections = CGTN_SECTIONS_BY_TOPIC.get(topic, ["china"])
    primary = CGTN_SECTION_PRIMARY.get(topic, set())
    ranked = []
    for sec in sections:
        url = CGTN_RSS_SECTION.format(section=sec)
        xml_text = fetch_feed(url, timeout=22, browser=True)
        if not xml_text:
            continue
        batch = rss_items_for_topic(
            xml_text, f"CGTN·{cgtn_section_title(sec)}", "en", topic, seen, limit=8)
        for it in batch:
            sc = topic_relevance(topic, it["title"], it["raw_text"])
            if sec in primary:
                sc += 12
            ranked.append((sc, it))
    ranked.sort(key=lambda x: (-x[0], x[1].get("published", "")))
    chosen = []
    for sc, it in ranked:
        if len(chosen) >= limit:
            break
        if sc >= TOPIC_MIN_SCORE:
            chosen.append(it)
    if not chosen:
        chosen = [x[1] for x in ranked[:limit]]
    return chosen[:limit], bool(chosen)

def fetch_full_text(url, language):
    """从原文链接抓取正文全文。NPR 用 article/div.storytext，中新网用 div.content。返回 (text, ok)。"""
    if not url or url.startswith("demo:") or url.startswith("juhe:") or not url.startswith("http"):
        return "", False
    url = resolve_article_url(url)
    headers = dict(BROWSER_HEADERS)
    if language != "zh":
        headers["Accept-Language"] = "en-US,en;q=0.9,zh;q=0.8"
    try:
        resp = requests.get(url, timeout=20, headers=headers)
        if resp.status_code != 200 or not resp.content:
            return "", False
        soup = BeautifulSoup(resp.content, "html.parser")
        for el in soup(["script", "style", "noscript", "iframe", "form"]):
            el.decompose()

        def paras_from(node, minlen):
            out = []
            if not node:
                return out
            for p in node.find_all(["p"]):
                try:
                    cls = " ".join(p.get("class") or []).lower()
                except Exception:
                    cls = ""
                if any(k in cls for k in ("related", "recommend", "caption", "byline", "disclaimer", "share")):
                    continue
                t = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
                if len(t) >= minlen:
                    out.append(t)
            return out

        if language == "zh":
            node = (soup.select_one("#Content") or soup.select_one("div#Content")
                    or soup.select_one("div.article") or soup.select_one("div.content")
                    or soup.select_one("div.left_zw") or soup.select_one("div.content_desc")
                    or soup.select_one("article"))
            paras = paras_from(node, 18)
        elif "cgtn.com" in url:
            node = (soup.select_one("div.content-desc") or soup.select_one("div.detail-body")
                    or soup.select_one("article") or soup.select_one("div.detail-content"))
            paras = paras_from(node, 35)
        else:
            node = soup.select_one("article") or soup.select_one("div.storytext")
            paras = paras_from(node, 40)
            # 去掉 NPR 免责声明类句子
            paras = [p for p in paras if "does not offer or accept money" not in p.lower()
                     and "is not an npr employee" not in p.lower()]

        # 去重（footer 里可能重复首段）
        seen, uniq = set(), []
        for p in paras:
            if p[:60] in seen:
                continue
            seen.add(p[:60])
            uniq.append(p)
            if sum(len(x) for x in uniq) > 6000:  # 限制正文上限，防止混入无关内容
                break
        text = "\n".join(uniq).strip()
        return text[:6000], bool(text)
    except Exception:
        return "", False

def ensure_full_text(news_id):
    """若该条尚未抓全文，则抓取并写回，返回最新记录 dict。"""
    with _db_lock:
        conn = db()
        row = conn.execute("SELECT * FROM news WHERE id=?", (news_id,)).fetchone()
        conn.close()
    if not row:
        return None
    snap = dict(row)
    raw_now = snap["raw_text"] or ""
    title = snap["title"] or ""
    need_fetch = (not snap["full_fetched"]) or (not text_quality_ok(raw_now, title))
    if not need_fetch:
        return row_to_dict(snap)

    url = snap["url"] or ""
    lang = snap["language"] or "en"
    resolved_url = url
    if url.startswith("juhe:"):
        text, ok = "", False
    else:
        resolved = resolve_article_url(url)
        if resolved != url and resolved.startswith("http"):
            resolved_url = resolved
        text, ok = fetch_full_text(resolved_url, lang)

    with _db_lock:
        conn = db()
        try:
            if resolved_url != url and resolved_url.startswith("http"):
                conn.execute("UPDATE news SET url=? WHERE id=?", (resolved_url, news_id))
            if ok and text_quality_ok(text, title):
                conn.execute(
                    "UPDATE news SET raw_text=?, full_fetched=1 WHERE id=?", (text, news_id))
            elif text_quality_ok(raw_now, title):
                conn.execute("UPDATE news SET full_fetched=1 WHERE id=?", (news_id,))
            else:
                cleaned = html_fragment_to_text(raw_now)
                if text_quality_ok(cleaned, title):
                    conn.execute(
                        "UPDATE news SET raw_text=?, full_fetched=1 WHERE id=?", (cleaned, news_id))
                else:
                    conn.execute(
                        "UPDATE news SET raw_text=?, full_fetched=0 WHERE id=?", (title, news_id))
            conn.commit()
            row = conn.execute("SELECT * FROM news WHERE id=?", (news_id,)).fetchone()
            return row_to_dict(row)
        finally:
            conn.close()


def refresh_topic(topic, source_kinds=None, language=None):
    """仅抓取当前话题；source_kinds / language 与页面筛选一致时只拉选中来源。"""
    feeds = FEEDS.get(topic, [])
    if source_kinds is not None:
        source_kinds = {s.strip() for s in source_kinds if s and str(s).strip()}
        if not source_kinds:
            source_kinds = None
    lang_filter = (language or "all").strip()
    if lang_filter == "all":
        lang_filter = None
    with _db_lock:
        conn = db()
        existing = {r["url"] for r in conn.execute("SELECT url FROM news WHERE url IS NOT NULL")}
        conn.close()
    added, stats = 0, []
    provider_caps = {"cgtn": 3, "googlenews": 3, "cn": 2, "npr": 4}
    provider_counts = {k: 0 for k in provider_caps}

    def _insert_batch(provider, items, origin):
        nonlocal added
        cap = provider_caps.get(provider, 3)
        n = 0
        with _db_lock:
            conn = db()
            try:
                for it in items:
                    if provider_counts[provider] >= cap or added >= 10:
                        break
                    cur = conn.execute("""INSERT OR IGNORE INTO news
                        (title,topic,topic_label,url,source,published,summary,raw_text,language,origin,created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
                        it["title"], topic, TOPIC_LABELS.get(topic, topic), it["url"], it["source"],
                        it.get("published", ""), it["raw_text"][:320], it["raw_text"],
                        it["language"], origin, datetime.now(timezone.utc).isoformat()))
                    if cur.rowcount:
                        added += 1
                        provider_counts[provider] += 1
                        existing.add(it["url"])
                        n += 1
                conn.commit()
            finally:
                conn.close()
        return n

    for provider, fid, name, lang in feeds:
        if added >= 10:
            break
        kind = FEED_PROVIDER_KIND.get(provider, "cn")
        if source_kinds and kind not in source_kinds:
            continue
        if lang_filter and lang != lang_filter:
            continue
        items = []
        if provider == "cgtn":
            items, cg_ok = cgtn_items_for_topic(topic, existing, limit=5)
            err = ""
            if not cg_ok:
                err = "CGTN RSS 暂不可达或未匹配到本话题条目"
            stats.append({
                "source": name, "ok": cg_ok, "candidates": len(items),
                "origin": "cgtn", **({"error": err} if err else {}),
            })
            _insert_batch("cgtn", items, "cgtn")
        elif provider == "googlenews":
            items, gn_ok = google_news_items_for_topic(topic, existing, limit=5)
            err = ""
            if not gn_ok:
                err = "Google News RSS 暂不可达（网络或地区限制）"
            elif not items:
                err = "Google News 暂无匹配本话题的条目"
            stats.append({
                "source": name, "ok": gn_ok and bool(items), "candidates": len(items),
                "origin": "googlenews", **({"error": err} if err else {}),
            })
            _insert_batch("googlenews", items, "googlenews")
        elif provider == "npr":
            url = f"https://feeds.npr.org/{fid}/rss.xml"
            xml_text = fetch_feed(url)
            if not xml_text:
                stats.append({"source": name, "ok": False, "origin": "npr"})
                continue
            items = parse_items(xml_text, name, lang, topic, existing)
            stats.append({"source": name, "ok": True, "candidates": len(items), "origin": "npr"})
            _insert_batch("npr", items, "rss")
        elif provider == "cn":
            url = f"https://www.chinanews.com.cn/rss/{fid}.xml"
            xml_text = fetch_feed(url)
            if not xml_text:
                stats.append({"source": name, "ok": False, "origin": "cn"})
                continue
            items = rss_items_for_topic(xml_text, name, lang, topic, existing, limit=5)
            stats.append({"source": name, "ok": True, "candidates": len(items), "origin": "cn", "fallback": True})
            _insert_batch("cn", items, "rss")
    with _db_lock:
        conn = db()
        total = conn.execute("SELECT COUNT(*) FROM news").fetchone()[0]
        conn.close()
    return {
        "ok": True, "topic": topic, "added": added, "stats": stats, "totalInPool": total,
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "filteredSources": sorted(source_kinds) if source_kinds else None,
        "filteredLanguage": lang_filter,
    }

def seed_demo_news():
    """首次运行时写入少量内置精选示例，确保空库也有可读内容。"""
    conn = db()
    if conn.execute("SELECT COUNT(*) FROM news").fetchone()[0] > 0:
        conn.close()
        return
    demo = [
        ("Hanfu Steps Back Into Everyday Life", "culture", "NPR Culture", "en",
         "Young people in China are wearing Hanfu on ordinary days, and nobody turns to stare. The trend has grown quietly over the past decade, driven by social media and a renewed sense of cultural pride. Designers say the style is now practical as well as beautiful. Traditional patterns are being reimagined for modern routines, from commuting to weekend gatherings."),
        ("City Gardens Give Cities Room to Breathe", "environment", "NPR World", "en",
         "Urban gardens are spreading across crowded cities, turning unused rooftops and vacant lots into green spaces. City planners say these small pockets of nature help cool streets, absorb rainwater and support birds and insects. Residents who once lived far from a park now find one just a short walk away, changing how neighbourhoods connect."),
        ("A New Chapter for Community Libraries", "culture", "NPR Culture", "en",
         "Community libraries are reinventing themselves as lively gathering places. Beyond books, they now offer coding clubs, language classes and shared workspaces for local people. Librarians say the goal is to make knowledge accessible to everyone, regardless of age or background. The change has brought new visitors through the doors."),
    ]
    for title, topic, source, lang, raw in demo:
        conn.execute("""INSERT OR IGNORE INTO news
            (title,topic,topic_label,url,source,published,summary,raw_text,language,origin,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
            title, topic, TOPIC_LABELS[topic], "demo:" + hashlib.md5(title.encode()).hexdigest(),
            source, "2026-01-01", raw[:320], raw, lang, "seed", datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()

# ---------------------------------------------------------------- AI 改写
SYSTEM_TMPL = """You are a professional English reading material editor for school students.
Rewrite the SOURCE NEWS below into a CEFR {level} reading passage of about {length} words.
STRICT requirements:
- The passage MUST be based ONLY on the facts, people, numbers and events in the SOURCE NEWS. Do NOT invent, guess or add outside information. If the source is short, expand by explaining and connecting the SAME facts in more natural, reader-friendly sentences — never add new facts.
- The final passage length MUST be close to {length} words (within about 10%). Write enough paragraphs to reach it.
- Use vocabulary and sentence complexity appropriate for CEFR {level}.
- Provide an accurate, natural Chinese translation for every paragraph.
Return ONLY a JSON object (no markdown, no explanation) with this exact structure:
{{
  "title": "short English title",
  "paragraphs": [{{"en": "English paragraph", "zh": "中文翻译"}}],
  "vocab": [{{"word": "", "ip": "/phonetic/", "pos": "n./v./adj.", "zh": "中文释义", "en": "English definition", "level": "{level}"}}],
  "phrases": [{{"phrase": "", "zh": "中文", "en": "English meaning"}}],
  "outline": [{{"en": "key point", "zh": "中文要点"}}]
}}
Pick 6-8 key vocabulary items and 3 key phrases from the passage. Provide {n_outline} outline points."""

def call_llm(cfg, messages, timeout=180):
    base = cfg["base_url"].rstrip("/")
    if base.endswith("/chat/completions"):
        url = base
    else:
        url = base + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": cfg.get("temperature", 0.7),
    }
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = "Bearer " + cfg["api_key"]
    r = requests.post(url, json=payload, headers=headers, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"AI HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    return data["choices"][0]["message"]["content"]

def parse_json_loose(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    return None

def word_count(s):
    return len(re.findall(r"[A-Za-z0-9'’-]+", s or ""))

def fallback_rewrite(raw, level, length):
    """AI 不可用时的兜底：只重组原文现有句子，绝不伪造内容。
    因原文过短而达不到目标词数时，在 note 中如实说明。"""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", re.sub(r"\s+", " ", raw).strip()) if s.strip()]
    items = [{"en": s, "zh": ""} for s in sentences]
    # 兜底不做扩写：有多少原文就展示多少，按目标词数上限截取
    chosen, total = [], 0
    for it in items:
        w = word_count(it["en"])
        if not chosen or total + w <= length * 1.15:
            chosen.append(it)
            total += w
        if total >= length:
            break
    if not chosen:
        chosen = items[:1]
    per = 3 if word_count_level(level) >= 3 else 2
    paras = [{"en": " ".join(x["en"] for x in chosen[i:i+per]), "zh": ""}
             for i in range(0, len(chosen), per)]
    outline = [{"en": p["en"][:80], "zh": ""} for p in paras[:4]]
    return {
        "title": "", "paragraphs": paras, "vocab": [], "phrases": [], "outline": outline,
        "short": total < length * 0.7, "actualWords": total,
    }

def word_count_level(level):
    return LEVELS.index(level) if level in LEVELS else 2

def build_article(news_id, level, length, explain_lang):
    rec = ensure_full_text(news_id)
    if not rec:
        return {"ok": False, "error": "NEWS_NOT_FOUND"}
    level = level if level in LEVELS else "B1"
    length = int(length) if str(length).isdigit() else 200
    length = length if length in (100, 200, 300, 400) else 200
    raw = rec["rawText"] or rec["summary"] or rec["title"]
    source_text = (rec["title"] + ". " + raw).strip() if rec["language"] == "en" else raw

    cfg = load_config()
    used_ai = False
    result = None
    note = ""
    if public_config(cfg)["ready"]:
        custom = cfg.get("system_prompt", "").strip()
        system = (custom + "\n\n" if custom else "") + SYSTEM_TMPL.format(
            level=level, length=length, n_outline=3)
        lang_note = (" The source is Chinese; translate it into English first, then rewrite."
                     if rec["language"] == "zh" else "")
        try:
            content = call_llm(cfg, [
                {"role": "system", "content": system},
                {"role": "user", "content": "News to rewrite (" + rec["language"] + "):\n" + source_text + lang_note},
            ])
            result = parse_json_loose(content)
            used_ai = bool(result and result.get("paragraphs"))
        except Exception as e:
            note = "AI 调用失败，已用规则改写兜底：" + str(e)[:120]
    else:
        note = "尚未配置 AI（在右上角「AI 设置」填写接口地址/模型/密钥），当前为规则改写。"

    if not result:
        result = fallback_rewrite(source_text, level, length)
        if result.get("short"):
            note = (note + " 原文可用内容仅约 " + str(result.get("actualWords", 0)) +
                    " 词，规则改写无法凭空扩写；要达到 " + str(length) +
                    " 词请配置 AI，或改用内置精选文章。").strip()
    elif used_ai:
        # 校验 AI 输出词数，明显偏短时给出提示
        ai_words = word_count(" ".join(str(p.get("en", "")) for p in (result.get("paragraphs") or [])
                                       if isinstance(p, dict)))
        if ai_words < length * 0.7:
            note = ("AI 改写仅约 " + str(ai_words) + " 词，短于目标 " + str(length) +
                    " 词；可在 AI 设置的附加指令中强调「必须写满词数」，或重试。")

    paras = result.get("paragraphs") or []
    paras = [{"en": str(p.get("en", "")), "zh": str(p.get("zh", ""))} for p in paras if isinstance(p, dict)]
    vocab = []
    for v in (result.get("vocab") or []):
        if isinstance(v, dict) and v.get("word"):
            vocab.append({
                "word": str(v.get("word", "")), "ip": str(v.get("ip", "")),
                "pos": str(v.get("pos", "")), "zh": str(v.get("zh", "")),
                "en": str(v.get("en", "")), "level": str(v.get("level", level)),
            })
    phrases = []
    for p in (result.get("phrases") or []):
        if isinstance(p, dict) and p.get("phrase"):
            phrases.append({"phrase": str(p.get("phrase", "")),
                            "zh": str(p.get("zh", "")), "en": str(p.get("en", ""))})
    outline = []
    for o in (result.get("outline") or []):
        if isinstance(o, dict) and o.get("en"):
            outline.append({"en": str(o.get("en", "")), "zh": str(o.get("zh", ""))})
    if not outline:
        outline = [{"en": p["en"][:80], "zh": p.get("zh", "")} for p in paras[:4]]

    title = str(result.get("title") or rec["title"])
    selected_en = " ".join(p["en"] for p in paras)
    highlights = [v["word"] for v in vocab if re.search(
        r"\b" + re.escape(v["word"]) + r"\b", selected_en, re.I)]
    en_words = word_count(selected_en)
    return {
        "ok": True, "id": news_id,
        "title": title,
        "topicLabel": rec["topicLabel"] or TOPIC_LABELS.get(rec["topic"], ""),
        "source": rec["source"], "published": rec["published"],
        "url": rec["url"], "origin": rec["origin"], "language": rec["language"],
        "sourceChars": len(rec["rawText"] or ""), "fullFetched": rec.get("fullFetched", False),
        "sourceBodyWordCount": body_word_count(rec.get("rawText") or "", rec.get("language")),
        "level": level, "targetLength": length, "wordCount": en_words,
        "paragraphs": paras, "vocab": vocab, "phrases": phrases, "outline": outline,
        "highlights": highlights, "explainLang": explain_lang,
        "translationAvailable": any(p.get("zh") for p in paras),
        "usedAI": used_ai, "note": note,
    }

# ---------------------------------------------------------------- TTS
VOICE_CACHE = {"list": None, "ts": 0}

def list_voices():
    now = time.time()
    if VOICE_CACHE["list"] and now - VOICE_CACHE["ts"] < 3600:
        return VOICE_CACHE["list"]
    try:
        all_v = asyncio.run(edge_tts.list_voices())
        en = [{"name": v["ShortName"], "locale": v["Locale"],
               "gender": v.get("Gender", ""), "persona": v.get("VoicePersona", "")}
              for v in all_v if v.get("Locale", "").startswith("en-")]
        en.sort(key=lambda x: x["name"])
        VOICE_CACHE["list"] = en
        VOICE_CACHE["ts"] = now
        return en
    except Exception:
        return VOICE_CACHE["list"] or []

MIN_AUDIO_BYTES = 256

def purge_bad_audio_cache():
    try:
        for name in os.listdir(AUDIO_DIR):
            if not name.endswith(".mp3"):
                continue
            p = os.path.join(AUDIO_DIR, name)
            if os.path.isfile(p) and os.path.getsize(p) < MIN_AUDIO_BYTES:
                os.remove(p)
    except OSError:
        pass

def synth(text, voice):
    text = (text or "").strip()
    if not text:
        return None
    key = hashlib.md5((voice + "||" + text).encode("utf-8")).hexdigest()
    path = os.path.join(AUDIO_DIR, key + ".mp3")
    part = path + ".part"
    if os.path.exists(path) and os.path.getsize(path) >= MIN_AUDIO_BYTES:
        return path
    if os.path.exists(path):
        os.remove(path)
    chosen = voice or "en-US-AriaNeural"
    try:
        if os.path.exists(part):
            os.remove(part)
        asyncio.run(edge_tts.Communicate(text, chosen).save(part))
        size = os.path.getsize(part) if os.path.exists(part) else 0
        if size < MIN_AUDIO_BYTES:
            if os.path.exists(part):
                os.remove(part)
            raise RuntimeError("Edge TTS 未返回有效音频，请升级 edge-tts≥7.4 或稍后重试")
        os.replace(part, path)
    except Exception:
        if os.path.exists(part):
            os.remove(part)
        raise
    return path

# ---------------------------------------------------------------- 路由
@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")

@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(STATIC_DIR, filename)

@app.route("/api/topics")
def api_topics():
    return jsonify({"topics": [{"key": k, "label": v} for k, v in TOPIC_LABELS.items()]})

@app.route("/api/sources")
def api_sources():
    return jsonify({
        "ok": True,
        "sources": [{"key": k, "label": v} for k, v in SOURCE_KIND_LABELS.items()],
    })

def _parse_topics_filter():
    """Query: topics=a,b 或兼容旧参数 topic=a；未传则不限话题。"""
    if "topics" in request.args:
        raw = (request.args.get("topics") or "").strip()
        return {s.strip() for s in raw.split(",") if s.strip()} if raw else set()
    topic = (request.args.get("topic") or "").strip()
    if topic:
        return {topic}
    return None


@app.route("/api/news")
def api_news():
    allowed_topics = _parse_topics_filter()
    lang = (request.args.get("language") or "all").strip()
    if "sources" in request.args:
        sources_raw = (request.args.get("sources") or "").strip()
        allowed_sources = (
            {s.strip() for s in sources_raw.split(",") if s.strip()} if sources_raw else set()
        )
    else:
        allowed_sources = None
    conn = db()
    rows = [row_to_dict(r) for r in conn.execute("SELECT * FROM news")]
    conn.close()
    def _visible(r):
        if allowed_sources is not None and r.get("sourceKind") not in allowed_sources:
            return False
        if allowed_topics is not None and r["topic"] not in allowed_topics:
            return False
        if allowed_topics is not None and r["language"] == "zh" and r.get("origin") not in (
                "googlenews", "chinadaily", "seed", "demo"):
            body = (r.get("summary") or r.get("rawText") or "")
            rt = r["topic"] or ""
            if topic_relevance(rt, r.get("title", ""), body) < TOPIC_MIN_SCORE:
                return False
        if lang != "all" and r["language"] != lang:
            return False
        return True

    rows = [r for r in rows if _visible(r)]
    rows.sort(key=lambda r: r.get("published") or "", reverse=True)
    rows.sort(key=lambda r: SOURCE_KIND_RANK.get(r.get("sourceKind"), 9))
    return jsonify({"ok": True, "items": rows, "total": len(rows)})

@app.route("/api/news/<news_id>", methods=["GET"])
def api_news_one(news_id):
    rec = ensure_full_text(news_id)
    if not rec:
        return jsonify({"ok": False, "error": "NEWS_NOT_FOUND"}), 404
    return jsonify({"ok": True, "item": rec})

@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    body = request.get_json(silent=True) or {}
    topics_raw = body.get("topics")
    if topics_raw is not None:
        if not isinstance(topics_raw, list):
            topics_raw = [topics_raw]
        topics = [str(t).strip() for t in topics_raw if str(t).strip() in FEEDS]
    else:
        topic = (body.get("topic") or "").strip()
        topics = [topic] if topic in FEEDS else []
    if not topics:
        return jsonify({"ok": False, "error": "TOPIC_REQUIRED"})
    sources = body.get("sources")
    if sources is not None and not isinstance(sources, list):
        sources = [sources]
    language = (body.get("language") or "all").strip()
    try:
        added = 0
        stats = []
        last = None
        for topic in topics:
            last = refresh_topic(topic, source_kinds=sources, language=language)
            added += last.get("added", 0)
            for s in last.get("stats") or []:
                entry = dict(s)
                entry["topic"] = topic
                stats.append(entry)
        total = last.get("totalInPool", 0) if last else 0
        return jsonify({
            "ok": True,
            "topics": topics,
            "topic": topics[0] if len(topics) == 1 else None,
            "added": added,
            "stats": stats,
            "totalInPool": total,
            "fetchedAt": datetime.now(timezone.utc).isoformat(),
            "filteredLanguage": last.get("filteredLanguage") if last else None,
            "filteredSources": last.get("filteredSources") if last else None,
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)[:200]})

@app.route("/api/rewrite", methods=["POST"])
def api_rewrite():
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(build_article(
            str(body.get("newsId", "")), body.get("level", "B1"),
            body.get("length", 200), body.get("explainLang", "zh")))
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)[:300]})

@app.route("/api/config", methods=["GET"])
def api_config_get():
    return jsonify({"ok": True, "config": public_config(load_config())})

@app.route("/api/config", methods=["POST"])
def api_config_post():
    body = request.get_json(silent=True) or {}
    cfg = {}
    for k in ("base_url", "model", "api_key", "temperature", "system_prompt"):
        if k in body:
            cfg[k] = body[k]
    try:
        return jsonify({"ok": True, "config": save_config(cfg)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)[:200]})

@app.route("/api/test-ai", methods=["POST"])
def api_test_ai():
    cfg = load_config()
    if not public_config(cfg)["ready"]:
        return jsonify({"ok": False, "error": "请先填写接口地址、模型和密钥"})
    try:
        out = call_llm(cfg, [{"role": "user", "content": "Reply with exactly: OK"}], timeout=60)
        return jsonify({"ok": True, "reply": out[:100]})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)[:200]})

@app.route("/api/voices")
def api_voices():
    return jsonify({"ok": True, "voices": list_voices()})

@app.route("/api/tts", methods=["POST"])
def api_tts():
    body = request.get_json(silent=True) or {}
    text = body.get("text", "")
    voice = body.get("voice", "") or "en-US-AriaNeural"
    try:
        path = synth(text, voice)
        if not path:
            return jsonify({"ok": False, "error": "EMPTY_TEXT"})
        return send_file(path, mimetype="audio/mpeg", as_attachment=False, conditional=False)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)[:200]}), 502

# ---------------------------------------------------------------- 定时增量
def auto_refresh_loop():
    """启动后每 30 分钟增量抓取一轮所有话题（静默，失败不影响服务）。"""
    time.sleep(20)  # 启动后稍等
    while True:
        for topic in FEEDS:
            try:
                refresh_topic(topic)
            except Exception:
                pass
        time.sleep(30 * 60)

def start_background():
    init_db()
    purge_bad_audio_cache()
    seed_demo_news()
    enable = os.environ.get("AUTO_REFRESH", "1") != "0"
    if enable:
        t = threading.Thread(target=auto_refresh_loop, daemon=True)
        t.start()

if __name__ == "__main__":
    start_background()
    port = int(os.environ.get("PORT", "8765"))
    app.run(host="0.0.0.0", port=port, threaded=True, debug=False)
