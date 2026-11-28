"""社区：帖子、评论、点赞、收藏，全部存在服务端。

- 帖子正文按段存成 JSON 数组；前后对比、关联工具、标签同样存 JSON。
- 官方示例帖启动时导入一次并标 is_seed=1；历史示例基数保留但不再对外计数。
- 点赞、收藏从真实关系表计算；示例评论不进入公开评论或运营统计。
- 匿名发帖：作者名显示「匿名同学」，库里仍记 user_id，用于删帖和防刷，不对外返回。
- 帖子和评论存之前去掉手机号、邮箱、证件号、银行卡号（规则同 pii.py）。姓名、学校认不准，靠用户自己检查。
"""

import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db import _conn

SCENES = ("study", "job", "abroad", "exam")
COVERS = {
    "study": "linear-gradient(135deg,#48cae4,#0096c7)",
    "job": "linear-gradient(135deg,#00b4d8,#0077b6)",
    "abroad": "linear-gradient(135deg,#90e0ef,#0096c7)",
    "exam": "linear-gradient(135deg,#0077b6,#48cae4)",
}
AVATARS = "🐟🐠🐡🦐🦀🐚🐳🐬🦭🐙"
TITLE_MAX, PARA_MAX, BODY_MAX, PARAS_MAX = 60, 2000, 8000, 40
COMMENT_MAX = 500
PAGE_MAX = 100

# 发帖奖励：每人每天最多领一次，防刷
POST_REWARD = 30


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_tables() -> None:
    with _conn() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS posts (
                id          TEXT PRIMARY KEY,
                user_id     TEXT,                    -- 示例帖为空
                author      TEXT NOT NULL,
                avatar      TEXT NOT NULL DEFAULT '🐟',
                badge       TEXT NOT NULL DEFAULT '',
                anonymous   INTEGER NOT NULL DEFAULT 0,
                scene       TEXT NOT NULL,
                title       TEXT NOT NULL,
                excerpt     TEXT NOT NULL DEFAULT '',
                body        TEXT NOT NULL,           -- JSON 数组：一段一项
                tags        TEXT NOT NULL DEFAULT '[]',
                tool_ids    TEXT NOT NULL DEFAULT '[]',
                before_after TEXT,                   -- JSON {before, after}，可空
                cover       TEXT NOT NULL,
                is_seed     INTEGER NOT NULL DEFAULT 0,
                base_likes  INTEGER NOT NULL DEFAULT 0,   -- 示例帖自带的计数，用户帖为 0
                base_views  INTEGER NOT NULL DEFAULT 0,
                base_comments INTEGER NOT NULL DEFAULT 0,
                views       INTEGER NOT NULL DEFAULT 0,
                created_at  TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at);
            CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id);

            CREATE TABLE IF NOT EXISTS post_comments (
                id          TEXT PRIMARY KEY,
                post_id     TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                user_id     TEXT,
                author      TEXT NOT NULL,
                avatar      TEXT NOT NULL DEFAULT '🐟',
                text        TEXT NOT NULL,
                base_likes  INTEGER NOT NULL DEFAULT 0,
                created_at  TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_comments_post ON post_comments(post_id, created_at);

            CREATE TABLE IF NOT EXISTS post_likes (
                post_id     TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                user_id     TEXT NOT NULL,
                created_at  TEXT NOT NULL,
                PRIMARY KEY (post_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS post_saves (
                post_id     TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                user_id     TEXT NOT NULL,
                created_at  TEXT NOT NULL,
                PRIMARY KEY (post_id, user_id)
            );
            CREATE INDEX IF NOT EXISTS idx_saves_user ON post_saves(user_id, created_at);

            -- 示例帖导入过哪些：删掉的示例帖不会被重新导回来
            CREATE TABLE IF NOT EXISTS post_seeded (id TEXT PRIMARY KEY);
        """)
    _seed()


def _seed() -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_posts.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return
    comments = data.get("comments") or {}
    with _conn() as c:
        done = {r[0] for r in c.execute("SELECT id FROM post_seeded")}
        for p in data.get("posts") or []:
            if p["id"] in done:
                continue
            created = f"{p['date']}T08:00:00+00:00"
            c.execute("INSERT OR IGNORE INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                p["id"], None, p["author"], p["avatar"], p.get("authorBadge") or "", 0, p["scene"],
                p["title"], p["excerpt"], json.dumps(p["body"], ensure_ascii=False),
                json.dumps(p.get("tags") or [], ensure_ascii=False),
                json.dumps(p.get("relatedToolIds") or [], ensure_ascii=False),
                json.dumps(p["beforeAfter"], ensure_ascii=False) if p.get("beforeAfter") else None,
                p["cover"], 1, int(p.get("likes") or 0), int(p.get("views") or 0),
                max(0, int(p.get("comments") or 0) - len(comments.get(p["id"], []))), 0, created))
            for cm in comments.get(p["id"], []):
                c.execute("INSERT OR IGNORE INTO post_comments VALUES (?,?,?,?,?,?,?,?)", (
                    f"{p['id']}-{cm['id']}", p["id"], None, cm["user"], cm["avatar"], cm["text"],
                    int(cm.get("likes") or 0), f"{cm['date']}T08:00:00+00:00"))
            c.execute("INSERT OR IGNORE INTO post_seeded VALUES (?)", (p["id"],))


# ── 读 ──────────────────────────────────────────────────────────────────────

_LIST_SQL = """
    SELECT p.*,
           (SELECT COUNT(*) FROM post_likes l WHERE l.post_id = p.id) AS likes,
           (SELECT COUNT(*) FROM post_comments m WHERE m.post_id = p.id AND m.user_id IS NOT NULL AND m.id NOT IN (SELECT content_id FROM content_moderation WHERE kind='comment' AND status='hidden')) AS comments
    FROM posts p
"""


def _public(r, user_id: Optional[str], liked: set, saved: set, full: bool = False) -> Dict[str, Any]:
    out = {
        "id": r["id"], "title": r["title"], "excerpt": r["excerpt"],
        "author": r["author"], "avatar": r["avatar"],
        "authorBadge": "示例作者" if r["is_seed"] else (r["badge"] or None),
        "scene": r["scene"], "tags": json.loads(r["tags"]), "relatedToolIds": json.loads(r["tool_ids"]),
        "likes": r["likes"], "comments": r["comments"], "views": r["views"],
        "date": r["created_at"][:10], "cover": r["cover"],
        "official": bool(r["is_seed"]),
        "mine": bool(user_id) and r["user_id"] == user_id,
        "liked": r["id"] in liked, "saved": r["id"] in saved,
    }
    if full:
        out["body"] = json.loads(r["body"])
        if r["before_after"]:
            out["beforeAfter"] = json.loads(r["before_after"])
    else:
        out["body"] = []
    return out


def _marks(c, user_id: Optional[str]):
    if not user_id:
        return set(), set()
    return ({r[0] for r in c.execute("SELECT post_id FROM post_likes WHERE user_id=?", (user_id,))},
            {r[0] for r in c.execute("SELECT post_id FROM post_saves WHERE user_id=?", (user_id,))})


def list_posts(user_id: Optional[str] = None, scene: str = "", tool: str = "", mine: bool = False,
               saved: bool = False, limit: int = PAGE_MAX) -> List[Dict[str, Any]]:
    where, args = ["p.id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')"], []
    if scene in SCENES:
        where.append("p.scene = ?"); args.append(scene)
    if tool:
        # tool_ids 是 JSON 数组字符串，按带引号的 id 匹配，避免 id 互为前缀时误中
        where.append("p.tool_ids LIKE ?"); args.append(f'%"{tool}"%')
    if mine:
        if not user_id:
            return []
        where.append("p.user_id = ?"); args.append(user_id)
    if saved:
        if not user_id:
            return []
        where.append("p.id IN (SELECT post_id FROM post_saves WHERE user_id = ?)"); args.append(user_id)
    sql = _LIST_SQL + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY p.created_at DESC LIMIT ?"
    with _conn() as c:
        liked, saved_ids = _marks(c, user_id)
        rows = c.execute(sql, (*args, max(1, min(limit, PAGE_MAX)))).fetchall()
        return [_public(r, user_id, liked, saved_ids) for r in rows]


def get_post(post_id: str, user_id: Optional[str] = None, count_view: bool = False) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        r = c.execute(_LIST_SQL + " WHERE p.id = ? AND p.id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')", (post_id,)).fetchone()
        if not r:
            return None
        if count_view:
            c.execute("UPDATE posts SET views = views + 1 WHERE id=?", (post_id,))
            r = c.execute(_LIST_SQL + " WHERE p.id = ?", (post_id,)).fetchone()
        liked, saved = _marks(c, user_id)
        return _public(r, user_id, liked, saved, full=True)


def list_comments(post_id: str, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with _conn() as c:
        if not c.execute("SELECT 1 FROM posts WHERE id=? AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')", (post_id,)).fetchone():
            return []
        return [{"id": r["id"], "user": r["author"], "avatar": r["avatar"], "text": r["text"],
                 "date": r["created_at"][:10], "likes": 0,
                 "mine": bool(user_id) and r["user_id"] == user_id}
                for r in c.execute("SELECT * FROM post_comments WHERE post_id=? AND user_id IS NOT NULL AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='comment' AND status='hidden') ORDER BY created_at DESC", (post_id,))]


def stats() -> Dict[str, int]:
    with _conn() as c:
        r = c.execute("SELECT COUNT(*), COALESCE(SUM(views), 0) FROM posts WHERE id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')").fetchone()
        likes = c.execute("SELECT COUNT(*) FROM post_likes WHERE post_id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')").fetchone()[0]
        tools = set()
        for (t,) in c.execute("SELECT tool_ids FROM posts WHERE id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')"):
            tools.update(json.loads(t))
        return {"posts": r[0], "views": r[1], "likes": likes, "tools": len(tools)}


# ── 写 ──────────────────────────────────────────────────────────────────────

class PostError(Exception):
    pass


def _clean_text(s: Any, cap: int) -> str:
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(s or ""))
    return s.strip()[:cap]


_PII_LABEL = {"邮箱": "〔邮箱已隐去〕", "身份证": "〔证件号已隐去〕", "银行卡": "〔卡号已隐去〕", "手机号": "〔手机号已隐去〕"}


def _scrub(text: str) -> str:
    """帖子和评论公开可见：存之前把手机号、邮箱、证件号、卡号去掉（和发给模型前的脱敏同一套规则）。"""
    from pii import _PATTERNS
    for label, pat in _PATTERNS:
        text = pat.sub(_PII_LABEL.get(label, "〔已隐去〕"), text)
    return text


def create_post(user_id: str, nickname: str, f: Dict[str, Any], valid_tools: set) -> Dict[str, Any]:
    title = _scrub(_clean_text(f.get("title"), TITLE_MAX))
    if len(title) < 4:
        raise PostError("标题至少 4 个字")
    raw = f.get("body")
    paras = raw if isinstance(raw, list) else re.split(r"\n\s*\n|\n", str(raw or ""))
    body = [_scrub(p) for p in (_clean_text(x, PARA_MAX) for x in paras) if p][:PARAS_MAX]
    if sum(len(p) for p in body) < 20:
        raise PostError("正文至少写 20 个字")
    if sum(len(p) for p in body) > BODY_MAX:
        raise PostError(f"正文不能超过 {BODY_MAX} 字")
    scene = f.get("scene") if f.get("scene") in SCENES else "job"
    tags = [t for t in (_clean_text(x, 12).lstrip("#") for x in (f.get("tags") or [])[:5]) if t]
    tools = [t for t in (f.get("relatedToolIds") or []) if t in valid_tools][:3]
    excerpt = _scrub(_clean_text(f.get("excerpt"), 120)) or body[0][:90]
    ba = f.get("beforeAfter")
    before_after = None
    if isinstance(ba, dict) and _clean_text(ba.get("before"), 600) and _clean_text(ba.get("after"), 600):
        before_after = json.dumps({"before": _scrub(_clean_text(ba["before"], 600)),
                                   "after": _scrub(_clean_text(ba["after"], 600))}, ensure_ascii=False)
    anon = bool(f.get("anonymous"))
    pid = "u" + uuid.uuid4().hex[:12]
    avatar = AVATARS[int(uuid.uuid4().hex, 16) % len(AVATARS)]
    with _conn() as c:
        c.execute("INSERT INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            pid, user_id, "匿名同学" if anon else (nickname or "同学")[:20], avatar, "", 1 if anon else 0,
            scene, title, excerpt, json.dumps(body, ensure_ascii=False), json.dumps(tags, ensure_ascii=False),
            json.dumps(tools, ensure_ascii=False), before_after, COVERS[scene], 0, 0, 0, 0, 0, _now()))
    return get_post(pid, user_id)


def delete_post(user_id: str, post_id: str) -> bool:
    with _conn() as c:
        return c.execute("DELETE FROM posts WHERE id=? AND user_id=?", (post_id, user_id)).rowcount > 0


def add_comment(user_id: str, nickname: str, post_id: str, text: str) -> Optional[Dict[str, Any]]:
    text = _scrub(_clean_text(text, COMMENT_MAX))
    if not text:
        raise PostError("评论不能为空")
    cid = uuid.uuid4().hex[:16]
    with _conn() as c:
        if not c.execute("SELECT 1 FROM posts WHERE id=? AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')", (post_id,)).fetchone():
            return None
        c.execute("INSERT INTO post_comments VALUES (?,?,?,?,?,?,?,?)",
                  (cid, post_id, user_id, (nickname or "同学")[:20], "🐠", text, 0, _now()))
    return next(x for x in list_comments(post_id, user_id) if x["id"] == cid)


def delete_comment(user_id: str, comment_id: str) -> bool:
    with _conn() as c:
        return c.execute("DELETE FROM post_comments WHERE id=? AND user_id=?", (comment_id, user_id)).rowcount > 0


def toggle(table: str, user_id: str, post_id: str, on: bool) -> Optional[bool]:
    """点赞 / 收藏。返回操作后的状态；帖子不存在返回 None。"""
    assert table in ("post_likes", "post_saves")
    with _conn() as c:
        if not c.execute("SELECT 1 FROM posts WHERE id=? AND id NOT IN (SELECT content_id FROM content_moderation WHERE kind='post' AND status='hidden')", (post_id,)).fetchone():
            return None
        if on:
            c.execute(f"INSERT OR IGNORE INTO {table} VALUES (?,?,?)", (post_id, user_id, _now()))
        else:
            c.execute(f"DELETE FROM {table} WHERE post_id=? AND user_id=?", (post_id, user_id))
    return on


def import_marks(user_id: str, liked: List[str], saved: List[str]) -> int:
    """浏览器里旧的点赞 / 收藏迁到账号上（一次性）。只认存在的帖子。"""
    n = 0
    with _conn() as c:
        ids = {r[0] for r in c.execute("SELECT id FROM posts")}
        for table, items in (("post_likes", liked), ("post_saves", saved)):
            for pid in items[:200]:
                if isinstance(pid, str) and pid in ids:
                    n += c.execute(f"INSERT OR IGNORE INTO {table} VALUES (?,?,?)", (pid, user_id, _now())).rowcount
    return n
