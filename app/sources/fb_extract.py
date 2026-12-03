"""Разбор внутренних данных Facebook: ответы GraphQL и JSON, встроенный в первую загрузку страницы.

Формат не документирован и меняется без предупреждения, поэтому жёстких путей здесь нет:
посты узнаются по признакам (__typename=Story, post_id) в любом месте ответа.
Идея — как в github.com/eladb/fb-group-archiver: перехватывать данные, а не разбирать вёрстку.
"""
from __future__ import annotations

import json
import re

MAX_DEPTH = 80
JSON_PREFIX = "for (;;);"
RATE_LIMIT_CODES = {1675004}

# поддеревья с комментариями и данными о том, кто смотрит страницу (наш аккаунт) —
# оттуда нельзя брать ни текст поста, ни автора
SKIP_KEYS = frozenset({
    "comments", "comment_list_renderer", "interesting_top_level_comments", "top_level_comments",
    "comet_ufi_summary_and_actions_renderer", "feedback_target_with_context", "comment_rendering_instance",
    "viewer", "viewer_actor", "actor_provider", "comet_composer", "comment_composer",
    "comment_composer_placeholder", "owning_profile",
})
ACTOR_TYPES = ("User", "Page", "GroupAnonAuthorProfile")
GROUP_IN_URL = re.compile(r"facebook\.com/groups/([^/?#]+)", re.I)
POST_URL = re.compile(r"https://(?:www|m|web)\.facebook\.com/groups/[^/?#]+/(?:posts|permalink)/\d+", re.I)


def walk(obj, skip: frozenset = frozenset(), depth: int = 0):
    """Все словари внутри obj (кроме поддеревьев из skip)."""
    if depth > MAX_DEPTH:
        return
    if isinstance(obj, dict):
        yield obj
        for key, value in obj.items():
            if key not in skip:
                yield from walk(value, skip, depth + 1)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk(value, skip, depth + 1)


def dig(obj, *path):
    for step in path:
        if isinstance(step, int):
            if not isinstance(obj, list) or len(obj) <= step:
                return None
        elif not isinstance(obj, dict):
            return None
        obj = obj[step] if isinstance(step, int) else obj.get(step)
    return obj


def group_key(url: str | None) -> str | None:
    """«https://facebook.com/groups/Budva.Transfer/?x» → «budva.transfer»."""
    m = GROUP_IN_URL.search(url or "")
    if not m or m.group(1).lower() in ("feed", "discover", "joins", "search"):
        return None
    return m.group(1).lower()


# ---------------------------------------------------------------- разбор ответов

def parse_graphql_body(body: str) -> list[dict]:
    """Один ответ /api/graphql может содержать несколько JSON-документов, по одному на строку."""
    if body.startswith(JSON_PREFIX):
        body = body[len(JSON_PREFIX):]
    out = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            doc = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(doc, dict):
            out.append(doc)
    return out


def rate_limit_error(payload) -> str | None:
    """Facebook отвечает HTTP 200 с массивом errors — отказ по лимиту иначе не заметить."""
    errors = payload.get("errors") if isinstance(payload, dict) else None
    for err in errors or []:
        if not isinstance(err, dict):
            continue
        message = str(err.get("message") or err.get("summary") or "")
        if err.get("code") in RATE_LIMIT_CODES or "rate limit" in message.lower():
            return message or f"code {err.get('code')}"
    return None


# ---------------------------------------------------------------- узлы постов

def is_story(d: dict) -> bool:
    post_id = d.get("post_id")
    if not isinstance(post_id, str) or not post_id.isdigit():
        return False
    return d.get("__typename") == "Story" or any(k in d for k in ("message", "comet_sections", "creation_time"))


def _text(node: dict) -> str | None:
    for path in (("message", "text"), ("comet_sections", "content", "story", "message", "text"),
                 ("content", "story", "message", "text")):
        value = dig(node, *path)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for d in walk(node, SKIP_KEYS):
        value = dig(d, "message", "text")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _created_at(node: dict) -> int | None:
    for d in walk(node, SKIP_KEYS):
        value = d.get("creation_time")
        if isinstance(value, (int, float)) and value > 1_000_000_000:
            return int(value)
    return None


def _url(node: dict) -> str | None:
    for d in walk(node, SKIP_KEYS):
        for key in ("url", "wwwURL", "permalink_url"):
            value = d.get(key)
            if isinstance(value, str):
                m = POST_URL.search(value)
                if m:
                    return m.group(0).replace("://m.", "://www.").replace("://web.", "://www.") + "/"
    return None


def _group(node: dict) -> tuple[str | None, str | None]:
    """id и название группы, в которой опубликован пост."""
    for key in ("to", "target_group", "group"):
        g = node.get(key)
        if isinstance(g, dict) and g.get("__typename") == "Group" and g.get("id"):
            return str(g["id"]), g.get("name")
    for d in walk(node, SKIP_KEYS):
        if d.get("__typename") == "Group" and d.get("id") and d.get("name"):
            return str(d["id"]), d.get("name")
    return None, None


def _author(node: dict) -> tuple[str | None, str | None]:
    for d in walk(node, SKIP_KEYS):
        actors = d.get("actors")
        if isinstance(actors, list) and actors:
            a = actors[0]
            if isinstance(a, dict) and a.get("name") and a.get("__typename", "User") in ACTOR_TYPES:
                return (str(a["id"]) if a.get("id") else None), a["name"]
    return None, None


def post_from_node(node: dict) -> dict | None:
    text = _text(node)
    if not text:
        return None
    url = _url(node)
    group_id, group_name = _group(node)
    author_id, author_name = _author(node)
    if not url and group_id:
        url = f"https://www.facebook.com/groups/{group_id}/posts/{node['post_id']}/"
    return {
        "id": node["post_id"], "text": text[:4000], "created_at": _created_at(node), "url": url,
        "group_key": group_key(url), "group_id": group_id, "group_name": group_name,
        "author_id": author_id, "author_name": author_name,
    }


def extract_posts(payloads) -> list[dict]:
    """Посты из набора JSON-документов; один пост встречается несколько раз — склеиваем поля."""
    found: dict[str, dict] = {}
    for payload in payloads:
        for node in walk(payload):
            if not is_story(node):
                continue
            post = post_from_node(node)
            if not post:
                continue
            have = found.get(post["id"])
            if have is None:
                found[post["id"]] = post
            else:
                for key, value in post.items():
                    if have.get(key) is None and value is not None:
                        have[key] = value
    return list(found.values())
