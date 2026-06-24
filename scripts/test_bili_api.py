#!/usr/bin/env python3
import json, hashlib, re, time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
MIXIN_KEY_ENC_TAB = [46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52]

def get_mixin_key(orig):
    return "".join(orig[i] for i in MIXIN_KEY_ENC_TAB)[:32]

def enc_wbi(params, img_key, sub_key):
    mixin_key = get_mixin_key(img_key + sub_key)
    params = dict(sorted(params.items()))
    params["wts"] = round(time.time())
    params = {k: "".join(c for c in str(v) if c not in "!'()*") for k, v in params.items()}
    query = urlencode(params)
    params["w_rid"] = hashlib.md5((query + mixin_key).encode()).hexdigest()
    return params

def fetch(url, referer="https://www.bilibili.com"):
    req = Request(url, headers={"User-Agent": UA, "Referer": referer})
    with urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())

v = fetch("https://api.bilibili.com/x/web-interface/view?bvid=BV1kwE165E5P", "https://www.bilibili.com/video/BV1kwE165E5P")
print("view", v.get("code"), (v.get("data") or {}).get("title", "")[:50])

nav = fetch("https://api.bilibili.com/x/web-interface/nav")
img = re.search(r"/([^/]+)\.png", nav["data"]["wbi_img"]["img_url"]).group(1)
sub = re.search(r"/([^/]+)\.png", nav["data"]["wbi_img"]["sub_url"]).group(1)
params = enc_wbi({"mid": 103118875, "ps": 10, "tid": 0, "pn": 1, "order": "pubdate"}, img, sub)
space = fetch("https://api.bilibili.com/x/space/wbi/arc/search?" + urlencode(params), "https://space.bilibili.com/103118875/video")
print("space", space.get("code"), space.get("message"), len((space.get("data") or {}).get("list", {}).get("vlist") or []))

params2 = enc_wbi({"search_type": "video", "keyword": "AI 大模型周报", "page": 1, "page_size": 20, "order": "pubdate"}, img, sub)
ws = fetch("https://api.bilibili.com/x/web-interface/wbi/search/type?" + urlencode(params2))
print("wbi search", ws.get("code"), ws.get("message"), len((ws.get("data") or {}).get("result") or []))
