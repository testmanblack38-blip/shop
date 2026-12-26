import json
import os
import re
import urllib.parse
import urllib.request

# ========= НАСТРОЙКИ =========
VK_GROUP = "https://vk.ru/club244584079"  # например: "club123456" или "my_test_shop"
HASHTAG = "#товар"
MAX_POSTS = 200
# =============================


def resolve_group(group_str):
    s = group_str.strip()
    s = re.sub(r"^https?://(m\.)?(vk\.com|vk\.ru)/", "", s).strip("/")
    if re.fullmatch(r"-\d+", s):
        return {"owner_id": s}
    m = re.fullmatch(r"(?:club|public|event)(\d+)", s)
    if m:
        return {"owner_id": f"-{m.group(1)}"}
    return {"domain": s}


def vk_get(method, params, token):
    params = dict(params)
    params["v"] = "5.199"
    url = f"https://api.vk.com/method/{method}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "error" in data:
        err = data["error"]
        raise RuntimeError(f"VK API Error {err.get('error_code')}: {err.get('error_msg')}")
    return data["response"]


def fetch_all_posts(token):
    base_params = resolve_group(VK_GROUP)
    all_posts = []
    offset = 0
    while offset < MAX_POSTS:
        params = dict(base_params)
        params.update({"count": 100, "offset": offset, "filter": "owner"})
        resp = vk_get("wall.get", params, token)
        items = resp.get("items", [])
        if not items:
            break
        all_posts.extend(items)
        if len(items) < 100 or len(all_posts) >= resp.get("count", 0):
            break
        offset += 100
    return all_posts


def is_price_line(line):
    if re.search(r"(?i)\bцена\b", line):
        return True
    if re.search(r"\d[\d\s]*\s*(?:₽|руб\.?|р\.?)(?=\s|$|[.,!?;:])", line, re.IGNORECASE):
        return True
    return False


def parse_price(line):
    m = re.search(r"(\d[\d\s]{0,12}\d|\d)", line)
    if m:
        num = int(re.sub(r"\s+", "", m.group(1)))
        return num, f"{num:,}".replace(",", " ") + " ₽"
    cleaned = re.sub(r"(?i)^цена\s*[:\-–—]?\s*", "", line).strip()
    return None, cleaned or "Уточняйте"


def extract_photos(post):
    urls = []
    attachments = post.get("attachments", [])
    if not attachments and post.get("copy_history"):
        attachments = post["copy_history"][0].get("attachments", [])

    for att in attachments:
        if att.get("type") == "photo":
            photo = att["photo"]
            orig = photo.get("orig_photo", {}).get("url")
            if orig:
                urls.append(orig)
            elif photo.get("sizes"):
                best = max(photo["sizes"], key=lambda s: s.get("width", 0) * s.get("height", 0))
                urls.append(best["url"])
        elif att.get("type") == "market":
            thumb = att["market"].get("thumb_photo")
            if thumb:
                urls.append(thumb)
    return urls


def parse_post(post, target_hashtag):
    text = post.get("text", "")
    hashtags = re.findall(r"#[\wа-яА-ЯёЁ0-9_]+", text)
    if target_hashtag.lower() not in [h.lower() for h in hashtags]:
        return None

    categories = [
        h.lstrip("#").capitalize()
        for h in hashtags
        if h.lower() != target_hashtag.lower()
    ]

    market_att = next((a["market"] for a in post.get("attachments", []) if a.get("type") == "market"), None)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    title = ""
    price_num = None
    price_text = "Уточняйте"
    desc_lines = []

    for ln in lines:
        clean_ln = re.sub(r"#[\wа-яА-ЯёЁ0-9_]+", "", ln).strip()
        if not clean_ln:
            continue
        if not title and not is_price_line(clean_ln):
            title = re.sub(r"(?i)^название\s*[:\-–—]?\s*", "", clean_ln).strip()
        elif price_num is None and is_price_line(clean_ln):
            price_num, price_text = parse_price(clean_ln)
        else:
            desc_lines.append(clean_ln)

    if not title and market_att:
        title = market_att.get("title", "Без названия")
    if price_num is None and market_att and "price" in market_att:
        price_text = market_att["price"].get("text", price_text)
        try:
            price_num = int(market_att["price"]["amount"]) // 100
        except (KeyError, ValueError, TypeError):
            pass
    if not desc_lines and market_att and market_att.get("description"):
        desc_lines.append(market_att["description"].strip())

    return {
        "id": f"{post['owner_id']}_{post['id']}",
        "title": title or "Товар без названия",
        "price_num": price_num,
        "price_text": price_text,
        "description": "\n".join(desc_lines),
        "categories": categories,
        "photos": extract_photos(post),
        "post_url": f"https://vk.com/wall{post['owner_id']}_{post['id']}",
        "date": post.get("date", 0),
    }


def main():
    token = os.environ["VK_TOKEN"]
    posts = fetch_all_posts(token)
    products = []
    for post in posts:
        item = parse_post(post, HASHTAG)
        if item:
            products.append(item)

    with open("products.json", "w", encoding="utf-8") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)

    print(f"Обработано постов: {len(posts)}, найдено товаров: {len(products)}")


if __name__ == "__main__":
    main()
