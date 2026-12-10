# -*- coding: utf-8 -*-
"""
单词记 · 本地生词本（米色拼贴版）
运行：双击桌面的「单词记」，或执行 streamlit run vocab_app.py
数据保存在同目录的 vocab_data.json，不会上传到任何地方。
"""

import datetime
import hashlib
import hmac
import html
import json
import re
import secrets
import shutil
import uuid
from pathlib import Path

import streamlit as st

# ---------------------------------------------------------------------------
# 基础设置
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "vocab_data.json"          # 旧版单用户数据（仅用于迁移）
USER_DATA_DIR = BASE_DIR / "用户数据"              # 每个账号一份进度文件
USERS_FILE = BASE_DIR / "users.json"               # 账号表（密码只存哈希）
PACK_DIR = BASE_DIR / "词库包"   # 分类词库包（四级/六级/考研/托福/雅思等）

INTERVALS = [1, 2, 4, 7, 15, 30, 60, 120]

STAGE_NAME = {
    0: "新词",
    1: "第 1 次 · 1 天后",
    2: "第 2 次 · 2 天后",
    3: "第 3 次 · 4 天后",
    4: "第 4 次 · 7 天后",
    5: "第 5 次 · 15 天后",
    6: "第 6 次 · 30 天后",
    7: "第 7 次 · 60 天后",
    8: "已长期记住 · 120 天后",
}


def today():
    return datetime.date.today()


def parse_date(value):
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except Exception:
        return today()


def norm_list(value):
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    return []


def empty_data():
    return {
        "words": [],
        "recite_log": {},   # 背诵记录：单词 -> {status: known/forgot, pack, date}
        "settings": {"api_key": "", "api_base": "", "model": ""},
    }


# ---------------------------------------------------------------------------
# 账号系统：本地多用户，每个账号一份独立进度文件
# ---------------------------------------------------------------------------
PWD_ROUNDS = 120_000


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", str(password).encode("utf-8"),
        str(salt).encode("utf-8"), PWD_ROUNDS
    ).hex()


def load_users():
    if not USERS_FILE.exists():
        return {"version": 1, "users": {}}
    try:
        with USERS_FILE.open("r", encoding="utf-8") as f:
            store = json.load(f)
        if not isinstance(store, dict) or "users" not in store:
            return {"version": 1, "users": {}}
        store.setdefault("version", 1)
        store.setdefault("users", {})
        return store
    except Exception:
        return {"version": 1, "users": {}}


def save_users(store):
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = USERS_FILE.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=2)
    tmp.replace(USERS_FILE)


def _slug(username):
    """把账号名转成安全的文件名片段（保留中英文数字）。"""
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5_-]", "", str(username))[:18]
    digest = hashlib.sha1(str(username).encode("utf-8")).hexdigest()[:6]
    return f"{s or 'user'}_{digest}"


def user_data_path(username):
    return USER_DATA_DIR / f"vocab_{_slug(username)}.json"


def key_of(username):
    """账号索引键：统一小写，避免大小写重复注册。"""
    return str(username).strip().lower()


def get_user(username):
    return load_users()["users"].get(key_of(username))


def register_user(username, password, display=""):
    name = str(username).strip()
    if len(name) < 2:
        return None, "账号至少 2 个字符。"
    if len(str(password)) < 4:
        return None, "密码至少 4 位。"
    store = load_users()
    if key_of(name) in store["users"]:
        return None, "这个账号已经存在了，换一个名字，或者直接登录。"

    salt = secrets.token_hex(16)
    record = {
        "name": name,
        "display": str(display).strip() or name,
        "salt": salt,
        "hash": hash_password(password, salt),
        "data_file": user_data_path(name).name,
        "created": str(today()),
        "last_login": "",
        "token": "",
    }
    store["users"][key_of(name)] = record
    save_users(store)

    # 第一个账号：把旧版单用户数据迁移过来，原有内容不丢
    target = USER_DATA_DIR / record["data_file"]
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not target.exists() and DATA_FILE.exists():
        try:
            shutil.copy2(DATA_FILE, target)
        except Exception:
            pass
    return record, ""


def authenticate(username, password):
    rec = get_user(username)
    if not rec:
        return None, "没有这个账号，先去注册一个吧。"
    calc = hash_password(password, rec.get("salt", ""))
    if not hmac.compare_digest(calc, rec.get("hash", "")):
        return None, "密码不对，再试一次。"
    return rec, ""


def start_session(username, remember=True):
    """登录成功：写入会话状态；勾选记住则把令牌存进网址，刷新不掉线。"""
    rec = get_user(username)
    if not rec:
        return
    store = load_users()
    rec = store["users"][key_of(username)]
    rec["last_login"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    token = ""
    if remember:
        token = secrets.token_urlsafe(24)
        rec["token"] = token
    else:
        rec["token"] = ""
    save_users(store)

    st.session_state["login_user"] = key_of(username)
    st.session_state.pop("confirm_clear", None)
    if token:
        st.query_params["session"] = token
    else:
        st.query_params.clear()


def end_session():
    uid = st.session_state.get("login_user")
    if uid:
        store = load_users()
        if uid in store["users"]:
            store["users"][uid]["token"] = ""
            save_users(store)
    st.session_state.pop("login_user", None)
    # 清掉只属于上一个账号的界面状态
    for k in [k for k in st.session_state.keys()
              if k.startswith(("show_", "recite_", "review_page", "lib_page", "confirm_clear"))]:
        st.session_state.pop(k, None)
    st.query_params.clear()


def current_user():
    """当前登录账号记录；未登录返回 None。支持网址令牌自动登录。"""
    uid = st.session_state.get("login_user")
    if uid:
        rec = get_user(uid)
        if rec:
            return rec
        st.session_state.pop("login_user", None)

    token = ""
    try:
        token = st.query_params.get("session", "")
    except Exception:
        token = ""

    if token:
        for rec in load_users()["users"].values():
            if rec.get("token") and hmac.compare_digest(str(rec["token"]), token):
                st.session_state["login_user"] = key_of(rec["name"])
                return rec
    return None


def load_data():
    if not DATA_FILE.exists():
        return empty_data()
    try:
        with DATA_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "words" not in data:
            return empty_data()
        data.setdefault("settings", {})
        data.setdefault("recite_log", {})
        return data
    except Exception:
        st.error(f"数据文件读取失败，请检查 {DATA_FILE.name} 是否损坏。")
        return empty_data()


def save_data(data):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(DATA_FILE)


def make_word(word, phonetic="", meaning_cn="", definition_en="",
              phrases=None, examples=None, note=""):
    return {
        "id": uuid.uuid4().hex[:8],
        "word": str(word).strip(),
        "phonetic": str(phonetic).strip(),
        "meaning_cn": str(meaning_cn).strip(),
        "definition_en": str(definition_en).strip(),
        "phrases": norm_list(phrases),
        "examples": norm_list(examples),
        "note": str(note).strip(),
        "added_at": str(today()),
        "stage": 0,
        "next_review": str(today()),
        "review_count": 0,
        "last_review": "",
        "history": [],
    }


def load_packs():
    """扫描词库包目录下的所有 JSON 词库包。"""
    packs = []
    if not PACK_DIR.exists():
        return packs
    for path in sorted(PACK_DIR.glob("*.json")):
        try:
            with path.open("r", encoding="utf-8") as f:
                pack = json.load(f)
            if isinstance(pack, dict) and "words" in pack:
                pack["_file"] = str(path)
                packs.append(pack)
        except Exception:
            continue
    return packs


def import_pack(data, pack, limit=None):
    """把词库包里的词导入生词表，跳过已存在的。返回 (新增, 跳过)。"""
    existing = {w["word"].lower() for w in data["words"]}
    added = skipped = 0
    for item in pack["words"]:
        word = str(item.get("word", "")).strip()
        if not word:
            continue
        if word.lower() in existing:
            skipped += 1
            continue
        data["words"].append(make_word(
            word,
            item.get("phonetic", ""),
            item.get("meaning_cn", ""),
            item.get("definition_en", ""),
            item.get("phrases"),
            item.get("examples"),
            item.get("note", ""),
        ))
        existing.add(word.lower())
        added += 1
        if limit and added >= limit:
            break
    save_data(data)
    return added, skipped


def collect_word(data, item):
    """背诵时把'忘了'的词收藏进生词库。已在库里则返回 False。"""
    word = str(item.get("word", "")).strip()
    if not word:
        return False
    if any(w["word"].lower() == word.lower() for w in data["words"]):
        return False
    data["words"].append(make_word(
        word,
        item.get("phonetic", ""),
        item.get("meaning_cn", ""),
        item.get("definition_en", ""),
        item.get("phrases"),
        item.get("examples"),
        item.get("note", ""),
    ))
    save_data(data)
    return True


def mark_recited(data, word, pack_name, status):
    """记录一次背诵结果。status: 'known'=背会了, 'forgot'=忘了。"""
    key = str(word).strip().lower()
    if not key:
        return
    log = data.setdefault("recite_log", {})
    old = log.get(key, {})
    log[key] = {
        "status": status,
        "pack": pack_name,
        "date": str(today()),
        "times": int(old.get("times", 0)) + 1,
    }
    save_data(data)


def is_mastered(data, word):
    """某个词是否背过且没忘（known）。"""
    return data.get("recite_log", {}).get(
        str(word).strip().lower(), {}).get("status") == "known"


def was_forgotten(data, word):
    """某个词是否曾经忘了（forgot）。"""
    return data.get("recite_log", {}).get(
        str(word).strip().lower(), {}).get("status") == "forgot"


def pack_recite_stats(data, pack):
    """统计某本词书：总词数、背会数、忘记数、待背数。"""
    total = len(pack["words"])
    known = sum(1 for it in pack["words"] if is_mastered(data, it.get("word", "")))
    forgot = sum(1 for it in pack["words"] if was_forgotten(data, it.get("word", "")))
    pending = sum(1 for it in pack["words"]
                  if not is_mastered(data, it.get("word", "")))
    return {"total": total, "known": known, "forgot": forgot, "pending": pending}


def interval_for_stage(stage):
    idx = max(0, min(int(stage) - 1, len(INTERVALS) - 1))
    return INTERVALS[idx]


def do_review(data, word_id, remembered):
    for w in data["words"]:
        if w.get("id") != word_id:
            continue
        if remembered:
            new_stage = min(int(w.get("stage", 0)) + 1, len(INTERVALS))
            days = interval_for_stage(new_stage)
            result = "记住了"
        else:
            new_stage, days, result = 0, 1, "忘了"
        w["stage"] = new_stage
        w["next_review"] = str(today() + datetime.timedelta(days=days))
        w["review_count"] = int(w.get("review_count", 0)) + 1
        w["last_review"] = str(today())
        w.setdefault("history", []).append(
            {"date": str(today()), "result": result, "stage": new_stage}
        )
        w["history"] = w["history"][-20:]
        break
    save_data(data)


def merge_pack(data, pack):
    added = updated = 0
    if not isinstance(pack, list):
        return added, updated
    for item in pack:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word", "")).strip()
        if not word:
            continue
        target = next((w for w in data["words"]
                       if w["word"].lower() == word.lower()), None)
        if target is None:
            data["words"].append(make_word(
                word,
                item.get("phonetic", ""),
                item.get("meaning_cn", ""),
                item.get("definition_en", ""),
                item.get("phrases"),
                item.get("examples"),
                item.get("note", ""),
            ))
            added += 1
        else:
            for key in ("phonetic", "meaning_cn", "definition_en", "note"):
                value = str(item.get(key, "")).strip()
                if value:
                    target[key] = value
            for key in ("phrases", "examples"):
                value = norm_list(item.get(key))
                if value:
                    target[key] = value
            updated += 1
    save_data(data)
    return added, updated


# ---------------------------------------------------------------------------
# 样式：米色纸张 + 欧式拼贴
# ---------------------------------------------------------------------------
PAGE_CSS = """
<style>
:root{
  --paper:#F7F2E7; --paper2:#FFFCF5; --paper3:#F1E7D3; --paper4:#EFE4CE;
  --line:#D8C9AE; --ink:#1A1815; --muted:#4A4138; --accent:#8A6C42;
}
.stApp, [data-testid="stAppViewContainer"]{background:var(--paper);}
[data-testid="stHeader"]{background:var(--paper);}
[data-testid="stSidebar"]{background:var(--paper2);}

h1,h2,h3,h4{color:var(--ink);font-family:Georgia,"Songti SC","STSong",serif;}
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li,
.stCaption, label, .stTextInput label, .stTextArea label{color:var(--ink);}
.stCaption{color:var(--muted);}

.stat-row{display:grid;grid-template-columns:repeat(3,1fr);gap:1px;
  background:var(--line);border:1px solid var(--line);margin:8px 0 20px;
  border-radius:14px;overflow:hidden;box-shadow:0 4px 16px rgba(120,95,55,.06);}
.stat-box{background:var(--paper2);padding:14px 18px;text-align:center;}
.stat-label{font-size:11px;letter-spacing:3px;color:var(--muted);}
.stat-value{font-family:Georgia,"Songti SC",serif;font-size:32px;color:var(--ink);
  margin-top:3px;line-height:1.1;}

.masthead{text-align:center;padding:4px 0 20px;border-bottom:1px solid var(--line);
  border-bottom:1px solid var(--line);margin-bottom:10px;}
.mh-kicker{font-family:Georgia,serif;font-size:11px;letter-spacing:5px;
  color:var(--accent);text-transform:uppercase;}
.mh-title{font-family:Georgia,"Songti SC","STSong",serif;font-size:46px;
  letter-spacing:10px;color:var(--ink);margin:6px 0 4px;font-weight:600;}
.mh-sub{font-size:12px;color:var(--muted);letter-spacing:3px;}
.mh-rule{color:var(--accent);letter-spacing:10px;margin-top:10px;font-size:11px;}

.stTabs [data-baseweb="tab-list"]{gap:6px;border-bottom:1px solid var(--line);}
.stTabs [data-baseweb="tab"]{background:transparent;color:var(--muted);
  border:1px solid transparent;padding:8px 18px;font-family:Georgia,"Songti SC",serif;
  font-size:14px;}
.stTabs [aria-selected="true"]{background:var(--paper2)!important;color:var(--ink)!important;
  border:1px solid var(--line)!important;border-bottom-color:var(--paper2)!important;}

[data-testid="stMetric"]{background:var(--paper2);border:1px solid var(--line);
  padding:14px 18px;}
[data-testid="stMetricLabel"]{color:var(--muted);font-size:12px;}
[data-testid="stMetricValue"]{color:var(--ink);font-family:Georgia,serif;font-size:28px;}

hr{border-color:var(--line);}
.stButton>button{background:var(--paper2);color:var(--ink);border:1px solid var(--line);
  border-radius:999px;font-family:inherit;padding:9px 18px;font-size:13px;
  box-shadow:0 2px 7px rgba(120,95,55,.07);transition:all .16s ease;}
.stButton>button:hover{background:var(--paper3);border-color:var(--accent);
  transform:translateY(-1px);box-shadow:0 4px 12px rgba(120,95,55,.12);}
.stFormSubmitButton>button{background:var(--paper3);color:var(--ink);
  border:1px solid var(--line)!important;border-radius:999px!important;}

input, textarea{background:var(--paper2)!important;color:var(--ink)!important;
  border:1px solid var(--line)!important;border-radius:10px!important;font-family:inherit!important;}
/* 输入框外层容器（Streamlit 1.50 的 baseweb 结构）也要改米色，否则是黑边 */
[data-testid="stTextInput"] div[data-baseweb="input"],
[data-testid="stTextInput"] div[data-baseweb="base-input"],
[data-testid="stTextArea"] div[data-baseweb="textarea"],
[data-testid="stTextArea"] div[data-baseweb="base-input"]{
  background:var(--paper2)!important;border:1px solid var(--line)!important;
  border-radius:10px!important;box-shadow:none!important;}
[data-testid="stTextInput"] input,
[data-testid="stTextArea"] textarea{
  background:transparent!important;border:none!important;
  box-shadow:none!important;color:var(--ink)!important;}
/* 密码框右侧的“显示/隐藏密码”按钮：默认是黑块，改成米色 */
[data-testid="stTextInput"] button,
[data-testid="stTextInputRootElement"] button{
  background:var(--paper3)!important;border:1px solid var(--line)!important;
  border-radius:8px!important;box-shadow:none!important;color:var(--ink)!important;}
[data-testid="stTextInput"] button *,
[data-testid="stTextInputRootElement"] button *{
  color:var(--ink)!important;fill:var(--ink)!important;}
/* 标签页：默认红色高亮线换成棕色 */
.stTabs [data-baseweb="tab-highlight"]{background:var(--accent)!important;}
.stTabs [data-baseweb="tab-border"]{background:var(--line)!important;}
/* 提示框：统一米色纸感，左侧一道细色条区分类型 */
[data-testid="stAlert"],
[data-testid="stAlert"] *,
[data-testid="stAlertContainer"],
[role="alert"]{background:var(--paper3)!important;}
[data-testid="stAlert"]{border:1px solid var(--line)!important;
  border-left:3px solid var(--accent)!important;border-radius:12px!important;}
[data-testid="stAlert"] *{color:var(--ink)!important;}
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]){
  border-left-color:#6B9068!important;}
[data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]){
  border-left-color:#C79A46!important;}
[data-testid="stAlert"]:has([data-testid="stAlertContentError"]){
  border-left-color:#B07870!important;}
/* 勾选框文字 */
[data-testid="stCheckbox"] label,[data-testid="stCheckbox"] p{color:var(--ink)!important;}

.stExpander{border:1px solid var(--line)!important;border-radius:14px!important;
  background:var(--paper2)!important;overflow:hidden;}
.stExpander summary{color:var(--ink);}

/* 艺术品卡片：外层圆角包裹，内部四格拼接 */
.art-card{border-radius:18px;overflow:hidden;border:1px solid var(--line);
  box-shadow:0 8px 26px rgba(120,95,55,.09);background:var(--line);
  margin:26px 0 4px;}
.art-grid{display:grid;grid-template-columns:0.95fr 1.35fr;grid-template-rows:auto auto;gap:1px;}
.art-grid>div{background:var(--paper2);padding:24px 26px;min-width:0;}
.plabel{font-family:Georgia,serif;font-size:10px;letter-spacing:3px;color:var(--accent);
  text-transform:uppercase;border-bottom:1px solid var(--line);padding-bottom:8px;
  margin-bottom:15px;position:relative;padding-left:19px;}
.plabel:before{content:"";position:absolute;left:0;top:4px;width:8px;height:8px;
  border:1px solid var(--accent);transform:rotate(45deg);}
.p-word{background:var(--paper3)!important;}
.big-word{font-family:Georgia,"Songti SC","STSong",serif;font-size:46px;line-height:1.1;
  color:var(--ink);word-break:break-word;letter-spacing:1px;}
.phonetic{font-family:Georgia,serif;color:var(--muted);font-size:15px;margin-top:12px;}
.cn-meaning{font-size:19px;line-height:1.75;color:var(--ink);}
.en-meaning{font-size:13px;line-height:1.75;color:var(--muted);margin-top:12px;
  font-family:Georgia,serif;font-style:italic;}
.p-phrase{background:var(--paper4)!important;}
.p-example{background:var(--paper2)!important;}
.ritem{font-size:13px;line-height:1.8;color:var(--ink);margin:5px 0;padding-left:16px;position:relative;}
.ritem:before{content:"✦";position:absolute;left:0;color:var(--accent);font-size:9px;top:2px;}
.note-line{font-size:12px;color:var(--muted);margin-top:12px;font-style:italic;
  border-top:1px dashed var(--line);padding-top:9px;}
.empty-line{color:var(--muted);font-size:12px;font-style:italic;}
.masked .cn-meaning,.masked .en-meaning,.masked .ritem,.masked .note-line{
  filter:blur(5px);user-select:none;opacity:.8;}
/* 卡片底部操作条：与上方两列同比例，按钮撑满格子，视觉比重对称 */
.art-bar{display:grid;grid-template-columns:0.95fr 1.35fr;gap:1px;
  background:var(--line);border-top:1px solid var(--line);min-height:96px;}
.art-bar>div{background:var(--paper2);}
.art-anchor{height:0;margin:0;padding:0;}
.art-anchor + [data-testid="stHorizontalBlock"]{
  margin-top:-96px!important;position:relative;z-index:3;
  padding:0 14px;min-height:96px;align-items:center;gap:6px;}
/* 按钮外观：大块、圆角、深棕描边（宽度由 width="stretch" 控制） */
[data-testid="stButton"]>button{
  min-height:58px;padding:14px 12px;font-size:16px;
  letter-spacing:2px;border-radius:12px;border:1px solid var(--accent)!important;
  background:var(--paper2);box-shadow:0 2px 8px rgba(120,95,55,.08);}
[data-testid="stButton"]>button:hover{
  background:var(--paper3);transform:translateY(-1px);
  box-shadow:0 5px 14px rgba(120,95,55,.14);}
/* 三个按钮区分颜色：显示答案=棕（中性），记住了=绿（正确），忘了=红（需重来） */
.art-anchor + [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child button{
  background:#F5EEDF!important;color:#5A4A32!important;border-color:#8A6C42!important;}
.art-anchor + [data-testid="stHorizontalBlock"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) button{
  background:#E4EFE1!important;color:#2E5D3A!important;border-color:#6B9068!important;}
.art-anchor + [data-testid="stHorizontalBlock"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) button{
  background:#F6E5E1!important;color:#8A3A32!important;border-color:#B07870!important;}

/* 错词列表：只列词条，详情点进去才看词组例句 */
.lib-head{font-family:Georgia,serif;font-size:10px;letter-spacing:2px;
  color:var(--accent);text-transform:uppercase;padding:2px 0 4px;}
/* 列表每一行：去掉多余留白，让条目紧凑成清单 */
[class*="st-key-librow_"]{padding:0!important;gap:0!important;}
[class*="st-key-librow_"] [data-testid="stHorizontalBlock"]{gap:0.6rem;}
[class*="st-key-librow_"] [data-testid="stMarkdownContainer"] p{margin:0!important;}
[class*="st-key-librow_"] [data-testid="stVerticalBlock"]{gap:0!important;}
[class*="st-key-librow_"] button{padding:2px 10px!important;min-height:1.9rem!important;}
.lib-word{font-family:Georgia,"Songti SC",serif;font-size:18px!important;
  color:var(--ink);letter-spacing:.3px;}
.lib-mean{font-size:13px;color:var(--ink);line-height:1.55;}
.lib-meta{font-size:11px;color:var(--muted);letter-spacing:.4px;}
.lib-sep{height:1px;background:var(--line);opacity:.4;margin:0;}
.footer-note{text-align:center;color:var(--muted);font-size:11px;letter-spacing:2px;
  margin-top:28px;padding-top:14px;border-top:1px solid var(--line);}

/* 颜色兜底：米色背景上不允许出现白字，所有文字强制深色 */
[data-testid="stAppViewContainer"] *{color:var(--ink)!important;}
.plabel,.mh-kicker,.mh-rule,.ritem:before{color:var(--accent)!important;}
.stCaption,.en-meaning,.phonetic,.note-line,.empty-line,.footer-note,
.stat-label,.mh-sub{color:var(--muted)!important;}
/* 代码块：去掉默认黑底，改成米色纸张，深色文字 */
[data-testid="stCodeBlock"],[data-testid="stCodeBlock"] code,
.stCode,pre,code{background:var(--paper3)!important;color:var(--ink)!important;}
[data-testid="stCodeBlock"] *{color:var(--ink)!important;background:transparent!important;}
/* 翻页按钮：小尺寸，区别于复习大按钮 */
.pager-anchor{height:0;margin:0;padding:0;}
.pager-anchor + [data-testid="stHorizontalBlock"] button{
  min-height:38px!important;padding:6px 16px!important;font-size:14px!important;
  border-radius:999px!important;letter-spacing:1px!important;}
/* 词书背诵进度小卡片 */
.prog-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));
  gap:8px;margin:10px 0 4px;}
.prog-card{background:var(--paper2);border:1px solid var(--line);border-radius:12px;
  padding:12px 16px;box-shadow:0 2px 8px rgba(120,95,55,.06);}
.prog-name{font-size:13px;color:var(--ink);font-family:Georgia,"Songti SC",serif;
  margin-bottom:6px;}
.prog-num{font-family:Georgia,serif;font-size:22px;color:var(--accent);}
.prog-sub{font-size:11px;color:var(--muted);margin-top:4px;}

/* 文件上传器：去掉默认深色底，改成米色纸张 */
[data-testid="stFileUploader"],
[data-testid="stFileUploader"] *{background:var(--paper2)!important;}
[data-testid="stFileUploaderDropzone"]{
  border:1px dashed var(--accent)!important;border-radius:12px!important;
  color:var(--ink)!important;}
[data-testid="stFileUploaderDropzone"] *{color:var(--ink)!important;}
/* 下载按钮：米色底 */
[data-testid="stDownloadButton"]>button{
  background:var(--paper3)!important;color:var(--ink)!important;
  border:1px solid var(--line)!important;border-radius:999px!important;}

/* ---------- 登录页 ---------- */
.auth-head{text-align:center;margin:18px auto 6px;max-width:620px;}
.auth-kicker{font-family:Georgia,serif;font-size:10px;letter-spacing:6px;
  color:var(--accent);text-transform:uppercase;}
.auth-title{font-family:Georgia,"Songti SC","STSong",serif;font-size:34px;
  letter-spacing:6px;color:var(--ink);margin:10px 0 6px;}
.auth-sub{font-size:12px;color:var(--muted);letter-spacing:2px;line-height:1.9;}
.auth-note{text-align:center;font-size:11px;color:var(--muted);letter-spacing:1px;
  margin-top:16px;line-height:1.9;}
/* 登录卡片：细边圆角 + 顶部一条米色装饰线 */
[data-testid="stForm"]{background:var(--paper2);border:1px solid var(--line);
  border-radius:18px;padding:22px 26px 10px;
  box-shadow:0 10px 30px rgba(120,95,55,.09);}
/* 账号栏 */
.acct-bar{display:flex;justify-content:space-between;align-items:center;
  border:1px solid var(--line);border-radius:12px;background:var(--paper2);
  padding:9px 16px;margin:0 0 14px;font-size:12px;letter-spacing:1px;}
.acct-name{font-family:Georgia,"Songti SC",serif;font-size:15px;color:var(--ink);}
.acct-tag{font-family:-apple-system,"PingFang SC",sans-serif;font-size:10px;
  letter-spacing:2px;color:var(--accent);text-transform:uppercase;
  margin-right:10px;font-weight:600;}
.acct-meta{color:var(--muted);font-size:11px;}
/* 退出登录：小号按钮，与账号栏等高 */
.st-key-logout_btn button{min-height:40px!important;padding:7px 14px!important;
  font-size:13px!important;letter-spacing:1px!important;border-radius:999px!important;}
/* 账号列表小卡 */
.user-row{display:grid;grid-template-columns:1.2fr 1fr 1fr;gap:1px;background:var(--line);
  border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:6px 0;}
.user-row>div{background:var(--paper2);padding:9px 14px;font-size:12px;color:var(--ink);}
.user-row.head>div{background:var(--paper3);font-family:Georgia,serif;font-size:10px;
  letter-spacing:2px;color:var(--accent);}
</style>
"""


def esc(value):
    return html.escape(str(value or ""))


def render_word_card(w, revealed):
    """欧式拼贴卡片：单词 / 意思 / 词组 / 例句 四块拼接。"""
    phrases = w.get("phrases", [])
    examples = w.get("examples", [])

    phrase_html = "".join(
        f'<div class="ritem">{esc(p)}</div>' for p in phrases
    ) or '<div class="empty-line">还没有词组，可以在词库里补上</div>'

    example_html = "".join(
        f'<div class="ritem">{esc(e)}</div>' for e in examples
    ) or '<div class="empty-line">还没有例句，可以在词库里补上</div>'

    meaning = esc(w.get("meaning_cn"))
    meaning_html = (f'<div class="cn-meaning">{meaning}</div>' if meaning
                    else '<div class="empty-line">还没有中文释义</div>')

    en = esc(w.get("definition_en"))
    en_html = f'<div class="en-meaning">{en}</div>' if en else ""

    note = esc(w.get("note"))
    note_html = f'<div class="note-line">笔记 — {note}</div>' if note else ""

    phonetic = esc(w.get("phonetic"))
    phonetic_html = f'<div class="phonetic">{phonetic}</div>' if phonetic else ""
    # 英音/美音：单词做 URL 编码后拼入有道发音接口（在下方独立 iframe 里渲染，支持 JS）
    import urllib.parse
    _word_q = urllib.parse.quote(str(w.get("word", "")).strip())

    cls = "art-card revealed" if revealed else "art-card masked"
    st.html(f"""
    <div class="{cls}">
      <div class="art-grid">
        <div class="p-word">
          <div class="plabel">Word · 单词</div>
          <div class="big-word">{esc(w['word'])}</div>
          {phonetic_html}
        </div>
        <div class="p-meaning">
          <div class="plabel">Meaning · 意思</div>
          {meaning_html}
          {en_html}
          {note_html}
        </div>
        <div class="p-phrase">
          <div class="plabel">Phrases · 词组</div>
          {phrase_html}
        </div>
        <div class="p-example">
          <div class="plabel">Examples · 例句</div>
          {example_html}
        </div>
      </div>
      <div class="art-bar">
        <div></div>
        <div class="art-bar-right"></div>
      </div>
    </div>
    <div class="art-anchor"></div>
    """)

    # 发音按钮放在独立 iframe 中：st.html 不执行 JS，只有 components.html 可以
    if _word_q:
        import streamlit.components.v1 as _components
        import hashlib as _hl
        # 本地音频优先（edge-tts 预生成，稳定）；md5 命名，与 gen_audio.py 一致
        _key = str(w.get("word", "")).strip().lower().encode("utf-8")
        _h = _hl.md5(_key).hexdigest()
        _local_uk = f"app/static/audio/{_h}_uk.mp3"
        _local_us = f"app/static/audio/{_h}_us.mp3"
        # 在线兜底（本地音频尚未生成时用）
        _uk = f"https://dict.youdao.com/dictvoice?audio={_word_q}&type=1"
        _us = f"https://dict.youdao.com/dictvoice?audio={_word_q}&type=2"
        _fallback = f"https://fanyi.baidu.com/gettts?text={_word_q}&lan=en&spd=5"
        # 例句英文部分（" — " 之前），用百度 TTS 读整句
        _ex_btns = ""
        for _i, _ex in enumerate(examples, 1):
            _en_sentence = str(_ex).split("—")[0].strip()
            if not _en_sentence:
                continue
            _q = urllib.parse.quote(_en_sentence)
            _tts = f"https://fanyi.baidu.com/gettts?text={_q}&lan=en&spd=5"
            _ex_btns += (
                f'<button class="aud-btn" onclick="sayOnline(\'{_tts}\')">🔊 例句{_i}</button>'
            )
        _ex_row = (f'<div class="aud">'
                   f'<span class="aud-lab">EXAMPLE · 例句</span>{_ex_btns}</div>') if _ex_btns else ""
        _components.html(f"""
        <meta name="referrer" content="no-referrer">
        <style>
          html,body{{margin:0;padding:0;background:#FFFCF5;overflow:hidden;}}
          .aud{{display:flex;gap:8px;align-items:center;padding:6px 26px 4px;flex-wrap:wrap;}}
          .aud-lab{{font:11px Georgia,serif;letter-spacing:2px;color:#8A6C42;min-width:112px;}}
          .aud-btn{{font:13px Georgia,"Songti SC",serif;color:#8A6C42;background:transparent;
            border:1px solid #8A6C42;border-radius:999px;padding:5px 14px;cursor:pointer;
            transition:background .15s,color .15s;}}
          .aud-btn:hover{{background:#8A6C42;color:#fff;}}
          .aud-btn:active{{transform:scale(.94);}}
        </style>
        <script>
        function sayLocal(localUrl, onlineUrl, fallbackUrl){{
          var a=new Audio(localUrl);
          a.onerror=function(){{ sayOnline(onlineUrl, fallbackUrl); }};
          a.play();
        }}
        function sayOnline(url, fallbackUrl){{
          var b=new Audio(); b.referrerPolicy='no-referrer';
          b.onerror=function(){{ if(fallbackUrl){{var c=new Audio();c.referrerPolicy='no-referrer';c.src=fallbackUrl;c.play();}} }};
          b.src=url; b.play();
        }}
        </script>
        <div class="aud">
          <span class="aud-lab">PRONUNCIATION · 发音</span>
          <button class="aud-btn" onclick="sayLocal('{_local_uk}','{_uk}','{_fallback}')">🔊 英音</button>
          <button class="aud-btn" onclick="sayLocal('{_local_us}','{_us}','{_fallback}')">🔊 美音</button>
        </div>
        {_ex_row}
        """, height=84 if _ex_btns else 46)


# ---------------------------------------------------------------------------
# 页面
# ---------------------------------------------------------------------------
st.set_page_config(page_title="单词记", page_icon="📖", layout="wide")
st.html(PAGE_CSS)


def render_masthead():
    st.html("""
    <div class="masthead">
      <div class="mh-kicker">Personal Vocabulary</div>
      <div class="mh-title">单 词 记</div>
      <div class="mh-sub">本地生词本 · 艾宾浩斯遗忘曲线</div>
      <div class="mh-rule">✦ ─────── ✦ ─────── ✦</div>
    </div>
    """)


def render_login():
    """客户登录 / 注册页。"""
    st.html("""
    <div class="auth-head">
      <div class="auth-kicker">Client Access</div>
      <div class="auth-title">登 录 你 的 词 本</div>
      <div class="auth-sub">一个账号一份进度 · 背到哪儿都记着</div>
    </div>
    """)

    store = load_users()
    has_user = bool(store["users"])

    pad_l, mid, pad_r = st.columns([1, 1.8, 1])
    with mid:
        if not has_user:
            st.info("这台电脑上还没有账号。第一次使用，请先在【注册新账号】里建一个，"
                    "原来的单词和背诵记录会自动归到这个账号下。")
        if has_user:
            t_login, t_reg = st.tabs(["登 录", "注 册 新 账 号"])
        else:
            t_reg, t_login = st.tabs(["注 册 新 账 号", "登 录"])

        with t_login:
            with st.form("login_form"):
                l_name = st.text_input("账号", placeholder="你的用户名",
                                       key="login_name")
                l_pwd = st.text_input("密码", type="password", key="login_pwd")
                l_remember = st.checkbox("在这台电脑上保持登录（关掉网页也不用重登）",
                                         value=True)
                l_ok = st.form_submit_button("登 录", width="stretch")
            if l_ok:
                rec, err = authenticate(l_name, l_pwd)
                if err:
                    st.error(err)
                else:
                    start_session(rec["name"], l_remember)
                    st.rerun()
            if has_user:
                st.caption(f"这台电脑上已有 {len(store['users'])} 个账号。"
                           "换个人用，就在右上角退出后再登录。")

        with t_reg:
            with st.form("reg_form"):
                r_name = st.text_input("账号（2 个字符以上）", key="reg_name",
                                       placeholder="例如：lorcan")
                r_disp = st.text_input("昵称（可不填）", key="reg_disp",
                                       placeholder="显示在页面右上角")
                r_pwd = st.text_input("密码（4 位以上）", type="password", key="reg_pwd")
                r_pwd2 = st.text_input("再输一次密码", type="password", key="reg_pwd2")
                r_ok = st.form_submit_button("创 建 账 号", width="stretch")
            if r_ok:
                if r_pwd != r_pwd2:
                    st.error("两次输入的密码不一样。")
                else:
                    rec, err = register_user(r_name, r_pwd, r_disp)
                    if err:
                        st.error(err)
                    else:
                        start_session(rec["name"], True)
                        st.rerun()

    st.html('<div class="auth-note">账号和进度只保存在这台电脑上（users.json 与「用户数据」文件夹）'
            '，不会上传到任何地方。<br>忘记密码：删掉 users.json 重新注册即可，'
            '旧进度文件仍在「用户数据」里。</div>')


render_masthead()

user = current_user()
if user is None:
    render_login()
    st.stop()

# 切换成当前账号的数据文件：每个账号一份，互不干扰
DATA_FILE = USER_DATA_DIR / user["data_file"]
DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
# 老账号可能还没有数据文件，首次登录就把旧版数据带过来
if not DATA_FILE.exists() and (BASE_DIR / "vocab_data.json").exists():
    try:
        shutil.copy2(BASE_DIR / "vocab_data.json", DATA_FILE)
    except Exception:
        pass

data = load_data()
words = data["words"]


# ------------------------------ 账号栏 -------------------------------------
_acct, _quit = st.columns([6, 1.1])
with _acct:
    _last = user.get("last_login") or "首次登录"
    st.html(
        '<div class="acct-bar"><div>'
        f'<span class="acct-tag">Signed in</span>'
        f'<span class="acct-name">{esc(user.get("display", user["name"]))}</span>'
        f'<span class="acct-meta">　· 账号 {esc(user["name"])} · 上次登录 {esc(_last)}'
        f' · 本账号 {len(words)} 词</span>'
        '</div></div>'
    )
with _quit:
    if st.button("退出登录", key="logout_btn", width="stretch"):
        end_session()
        st.rerun()

tab_review, tab_library, tab_packs, tab_add, tab_data = st.tabs(
    ["今日复习", "我的错词", "词库包", "添加单词", "说明与数据"]
)

# ------------------------------ 今日复习 -----------------------------------
with tab_review:
    due = [w for w in words if parse_date(w.get("next_review")) <= today()]
    mastered = [w for w in words if int(w.get("stage", 0)) >= 5]

    st.html(f"""
    <div class="stat-row">
      <div class="stat-box"><div class="stat-label">总 收 录</div><div class="stat-value">{len(words)}</div></div>
      <div class="stat-box"><div class="stat-label">今 日 待 复 习</div><div class="stat-value">{len(due)}</div></div>
      <div class="stat-box"><div class="stat-label">已 较 熟 练</div><div class="stat-value">{len(mastered)}</div></div>
    </div>
    """)

    st.write("")

    # 小贴士：说明背诵与复习的配合规则
    st.info("背诵与复习的配合：去【词库包】背单词，点「记住了」的词以后会自动跳过（换词书也跳过）；"
            "点「忘了」的词会收进生词库，换词书时仍会出现，直到你在复习里把它记住。")

    # 词书背诵进度
    _packs_all = load_packs()
    if _packs_all:
        st.markdown("#### 词书背诵进度")
        prog_rows = ""
        for _p in _packs_all:
            _s = pack_recite_stats(data, _p)
            prog_rows += (
                f'<div class="prog-card">'
                f'<div class="prog-name">{esc(_p.get("label", _p["name"]))}</div>'
                f'<div class="prog-num">{_s["known"]} / {_s["total"]}</div>'
                f'<div class="prog-sub">待背 {_s["pending"]} · 忘过 {_s["forgot"]}</div>'
                f'</div>'
            )
        st.html(f'<div class="prog-grid">{prog_rows}</div>')
        st.write("")

    if not words:
        st.info("词库还是空的。先去【添加单词】加几个词吧。")
    elif not due:
        st.success("今天的复习任务已完成，明天再来。")
    else:
        st.caption("先自己回忆，再点「显示答案」对照，最后选择记住或忘记。")
        # 分页：每页只渲染少量卡片，避免词库大时卡顿
        page_size = st.session_state.get("page_size", 8)
        total_pages = max(1, (len(due) + page_size - 1) // page_size)
        page = st.session_state.get("review_page", 1)
        page = max(1, min(page, total_pages))
        st.session_state["review_page"] = page
        page_words = due[(page - 1) * page_size: page * page_size]

        # 翻页控件
        st.html('<div class="pager-anchor"></div>')
        p_prev, p_info, p_next, p_size = st.columns([1, 2, 1, 1.4])
        with p_prev:
            if st.button("上一页", key="rev_prev", disabled=page <= 1):
                st.session_state["review_page"] = page - 1
                st.rerun()
        with p_info:
            st.caption(f"第 {page} / {total_pages} 页 · 共 {len(due)} 词")
        with p_next:
            if st.button("下一页", key="rev_next", disabled=page >= total_pages):
                st.session_state["review_page"] = page + 1
                st.rerun()
        with p_size:
            new_size = st.selectbox("每页", [5, 8, 10],
                                    index=[5, 8, 10].index(page_size),
                                    key="page_size_sel", label_visibility="collapsed")
            if new_size != page_size:
                st.session_state["page_size"] = new_size
                st.session_state["review_page"] = 1
                st.rerun()

        for w in page_words:
            shown = st.session_state.get(f"show_{w['id']}", False)
            render_word_card(w, shown)
            left_slot, right_slot = st.columns([0.95, 1.35], gap="small")
            with left_slot:
                if st.button("显示答案" if not shown else "收起答案",
                             key=f"tog_{w['id']}", width="stretch"):
                    st.session_state[f"show_{w['id']}"] = not shown
                    st.rerun()
            with right_slot:
                rb1, rb2 = st.columns(2)
                if rb1.button("记住了", key=f"known_{w['id']}", width="stretch"):
                    do_review(data, w["id"], True)
                    st.session_state.pop(f"show_{w['id']}", None)
                    st.rerun()
                if rb2.button("忘了", key=f"forgot_{w['id']}", width="stretch"):
                    do_review(data, w["id"], False)
                    st.session_state.pop(f"show_{w['id']}", None)
                    st.rerun()
            st.write("")

        # 底部翻页
        st.html('<div class="pager-anchor"></div>')
        b_prev, b_info, b_next = st.columns([1, 2, 1])
        with b_prev:
            if st.button("上一页", key="rev_prev_bottom", disabled=page <= 1):
                st.session_state["review_page"] = page - 1
                st.rerun()
        with b_info:
            st.caption(f"第 {page} / {total_pages} 页")
        with b_next:
            if st.button("下一页", key="rev_next_bottom", disabled=page >= total_pages):
                st.session_state["review_page"] = page + 1
                st.rerun()

    with st.expander("查看未来 7 天的复习安排"):
        plan = {}
        for w in words:
            d = parse_date(w.get("next_review"))
            if today() < d <= today() + datetime.timedelta(days=7):
                plan.setdefault(str(d), []).append(w["word"])
        if plan:
            for day in sorted(plan):
                st.markdown(f"**{day}**（{len(plan[day])} 个）：" + "、".join(plan[day]))
        else:
            st.caption("未来 7 天暂时没有安排。")

# ------------------------------ 我的错词 -----------------------------------
with tab_library:
    # 两层结构：列表只显示词条，点「查看」才进详情看词组和例句
    detail_id = st.session_state.get("lib_detail_id")
    detail_item = next((w for w in words if w["id"] == detail_id), None) if detail_id else None

    if detail_item is not None:
        # ==================== 详情层 ====================
        if st.button("← 返回错词列表", key="lib_back"):
            st.session_state["lib_detail_id"] = None
            st.rerun()

        render_word_card(detail_item, True)

        stage_txt = STAGE_NAME.get(int(detail_item.get("stage", 0)), "新词")
        st.caption(
            f"加入于 {detail_item.get('added_at') or '—'}"
            f"　·　复习阶段 {stage_txt}"
            f"　·　已复习 {detail_item.get('review_count', 0)} 次"
            f"　·　下次复习 {detail_item.get('next_review') or '—'}"
        )

        with st.expander("编辑这个单词"):
            with st.form("edit_form"):
                e_word = st.text_input("单词", value=detail_item["word"])
                e_phonetic = st.text_input("音标", value=detail_item.get("phonetic", ""))
                e_meaning = st.text_input("中文释义", value=detail_item.get("meaning_cn", ""))
                e_en = st.text_area("英文解释", value=detail_item.get("definition_en", ""), height=80)
                e_phrases = st.text_area("常用词组（一行一条）",
                                         value="\n".join(detail_item.get("phrases", [])), height=90)
                e_examples = st.text_area("例句（一行一条）",
                                          value="\n".join(detail_item.get("examples", [])), height=90)
                e_note = st.text_area("自己的笔记", value=detail_item.get("note", ""), height=60)
                saved = st.form_submit_button("保存修改")
            if saved:
                detail_item.update({
                    "word": e_word.strip() or detail_item["word"],
                    "phonetic": e_phonetic.strip(),
                    "meaning_cn": e_meaning.strip(),
                    "definition_en": e_en.strip(),
                    "phrases": norm_list(e_phrases),
                    "examples": norm_list(e_examples),
                    "note": e_note.strip(),
                })
                save_data(data)
                st.success("已保存")
                st.rerun()

        with st.expander("删除这个单词"):
            del_ok = st.checkbox("我确定要删除这个单词", key="del_confirm")
            if st.button("删除", key="del_word", disabled=not del_ok):
                data["words"] = [w for w in words if w["id"] != detail_item["id"]]
                save_data(data)
                st.session_state["lib_detail_id"] = None
                st.success("已删除")
                st.rerun()

    else:
        # ==================== 列表层 ====================
        col_title, col_clear = st.columns([3, 1])
        with col_title:
            st.subheader(f"错词本 · 共 {len(words)} 个词")
            st.caption("这里只列词条，点右边的「查看」才展开音标、词组和例句。")
        with col_clear:
            if words:
                if st.button("清除所有词库", key="clear_all_words"):
                    st.session_state["confirm_clear"] = True

        # 清除确认：需要二次确认，防止误删
        if st.session_state.get("confirm_clear"):
            st.warning(f"确定要删除全部 {len(words)} 个单词吗？此操作无法撤销。建议先去【说明与数据】导出备份。")
            yes, no = st.columns([1, 1])
            if yes.button("确认清除全部", key="confirm_clear_yes"):
                data["words"] = []
                save_data(data)
                st.session_state["confirm_clear"] = False
                st.success("已清除所有单词")
                st.rerun()
            if no.button("取消", key="confirm_clear_no"):
                st.session_state["confirm_clear"] = False
                st.rerun()

        if not words:
            st.info("错词本还是空的。去【词库包】开始背单词，背的时候忘了的词会自动收到这里。")
        else:
            keyword = st.text_input("搜索单词（输入一部分即可）",
                                    placeholder="例如：abandon")
            shown_words = [w for w in words
                           if keyword.strip().lower() in w["word"].lower()]

            st.caption(f"找到 {len(shown_words)} 个")
            # 词库列表分页，避免上千行一次性渲染卡顿
            lib_size = st.session_state.get("lib_page_size", 10)
            lib_total = max(1, (len(shown_words) + lib_size - 1) // lib_size)
            lib_page = st.session_state.get("lib_page", 1)
            lib_page = max(1, min(lib_page, lib_total))
            st.session_state["lib_page"] = lib_page
            lib_words = shown_words[(lib_page - 1) * lib_size: lib_page * lib_size]

            # 表头：与下面的行使用同一套列宽，保证严格对齐
            h1, h2, h3, h4 = st.columns([2.2, 4.0, 2.2, 1.0], vertical_alignment="center")
            with h1:
                st.markdown('<div class="lib-head">单词</div>', unsafe_allow_html=True)
            with h2:
                st.markdown('<div class="lib-head">意思</div>', unsafe_allow_html=True)
            with h3:
                st.markdown('<div class="lib-head">复习进度</div>', unsafe_allow_html=True)
            with h4:
                st.markdown('<div class="lib-head">　</div>', unsafe_allow_html=True)
            st.html('<div class="lib-sep"></div>')

            for w in lib_words:
                row = st.container(key=f"librow_{w['id']}")
                c1, c2, c3, c4 = row.columns([2.2, 4.0, 2.2, 1.0], vertical_alignment="center")
                with c1:
                    st.markdown(f'<div class="lib-word">{esc(w["word"])}</div>',
                                unsafe_allow_html=True)
                with c2:
                    st.markdown(f'<div class="lib-mean">{esc(w.get("meaning_cn")) or "—"}</div>',
                                unsafe_allow_html=True)
                with c3:
                    stage_txt = STAGE_NAME.get(int(w.get("stage", 0)), "新词")
                    st.markdown(
                        f'<div class="lib-meta">{esc(stage_txt)} · {esc(w.get("next_review")) or "—"}</div>',
                        unsafe_allow_html=True)
                with c4:
                    if st.button("查看", key=f"libview_{w['id']}", width="stretch"):
                        st.session_state["lib_detail_id"] = w["id"]
                        st.rerun()
                st.html('<div class="lib-sep"></div>')

            # 词库列表翻页
            st.html('<div class="pager-anchor"></div>')
            lp1, lp2, lp3, lp4 = st.columns([1, 2, 1, 1.4])
            with lp1:
                if st.button("上一页", key="lib_prev", disabled=lib_page <= 1):
                    st.session_state["lib_page"] = lib_page - 1
                    st.rerun()
            with lp2:
                st.caption(f"第 {lib_page} / {lib_total} 页")
            with lp3:
                if st.button("下一页", key="lib_next", disabled=lib_page >= lib_total):
                    st.session_state["lib_page"] = lib_page + 1
                    st.rerun()
            with lp4:
                new_lib_size = st.selectbox("每页", [10, 20, 50],
                                            index=[10, 20, 50].index(lib_size),
                                            key="lib_size_sel", label_visibility="collapsed")
                if new_lib_size != lib_size:
                    st.session_state["lib_page_size"] = new_lib_size
                    st.session_state["lib_page"] = 1
                    st.rerun()

# ------------------------------ 词库包 -------------------------------------
with tab_packs:
    packs = load_packs()

    # 背诵会话：若正在进行，则显示背诵界面
    if st.session_state.get("recite_pack"):
        pack = next((p for p in packs if p["name"] == st.session_state["recite_pack"]), None)
        if pack is None:
            st.session_state["recite_pack"] = None
            st.rerun()
        else:
            # 待背列表：跳过"背过没忘"的词；"忘过"的词继续出现
            recite_words = [it for it in pack["words"]
                            if not is_mastered(data, it.get("word", ""))]
            skipped_known = len(pack["words"]) - len(recite_words)
            idx = st.session_state.get("recite_idx", 0)

            # 退出按钮 + 进度
            head1, head2 = st.columns([3, 1])
            with head1:
                st.subheader(f"背诵中 · {pack.get('label', pack['name'])}")
            with head2:
                if st.button("退出背诵"):
                    st.session_state["recite_pack"] = None
                    st.rerun()

            if skipped_known:
                st.caption(f"已跳过 {skipped_known} 个背会的词；忘过的词会继续出现。")

            total = len(recite_words)
            if idx >= total:
                st.success(f"本轮背诵完成！共过 {total} 个词，"
                           f"其中 {st.session_state.get('recite_collected', 0)} 个忘了的词已收进生词库。")
                if st.button("再背一轮"):
                    st.session_state["recite_idx"] = 0
                    st.session_state["recite_collected"] = 0
                    st.rerun()
            else:
                st.caption(f"第 {idx + 1} / {total} 个 · 点「忘了」才会收进生词库")
                st.progress(idx / total)

                item = recite_words[idx]
                word_key = f"recite_show_{pack['name']}_{item.get('word','')}"

                # 用与复习页相同的拼贴卡片展示
                shown = st.session_state.get(word_key, False)
                render_word_card(item, shown)

                # 三个按钮：显示答案 / 记住了（跳过）/ 忘了（收藏）
                st.html('<div class="pager-anchor"></div>')
                rb0, rb1, rb2 = st.columns(3)
                with rb0:
                    if st.button("显示答案" if not shown else "收起答案", key=f"rshow_{idx}", width="stretch"):
                        st.session_state[word_key] = not shown
                        st.rerun()
                with rb1:
                    if st.button("记住了", key=f"rknown_{idx}", width="stretch"):
                        mark_recited(data, item.get("word", ""), pack["name"], "known")
                        st.session_state["recite_idx"] = idx + 1
                        st.rerun()
                with rb2:
                    if st.button("忘了", key=f"rforgot_{idx}", width="stretch"):
                        collect_word(data, item)
                        mark_recited(data, item.get("word", ""), pack["name"], "forgot")
                        st.session_state["recite_collected"] = st.session_state.get("recite_collected", 0) + 1
                        st.session_state["recite_idx"] = idx + 1
                        st.rerun()
    else:
        st.subheader("词库包 · 选一套开始背")
        st.caption("背词规则：点「记住了」= 这个词背会了，以后（包括换其他词书）都会自动跳过；"
                   "点「忘了」= 收进生词库，换词书时仍会重新出现，直到你背会为止。")

        if not packs:
            st.info("还没有词库包。把词库包 JSON 文件放进「词库包」文件夹后，重启软件即可看到。")
        else:
            for pack in packs:
                with st.container(border=True):
                    c1, c2 = st.columns([3, 2])
                    with c1:
                        st.markdown(f"### {pack.get('label', pack.get('name', '未命名词库'))}")
                        stat = pack_recite_stats(data, pack)
                        st.caption(f"共 {stat['total']} 词 · 已背会 {stat['known']} · "
                                   f"忘过 {stat['forgot']} · 待背 {stat['pending']}")
                    with c2:
                        if st.button("开始背诵", key=f"recite_{pack['name']}"):
                            st.session_state["recite_pack"] = pack["name"]
                            st.session_state["recite_idx"] = 0
                            st.session_state["recite_collected"] = 0
                            st.rerun()
                    with st.expander("更多：批量导入 / 预览"):
                        amount = st.number_input(
                            "导入数量（0=全部）", min_value=0,
                            max_value=len(pack["words"]), value=0,
                            key=f"amt_{pack['name']}",
                        )
                        import_btn = st.button("导入到错词本", key=f"imp_{pack['name']}")
                        for it in pack["words"][:5]:
                            st.markdown(f"**{it.get('word','')}** {it.get('phonetic','')}  \n"
                                        f"{it.get('meaning_cn','')}  \n"
                                        f"*{it.get('definition_en','')[:160]}*")
                        if import_btn:
                            limit = amount if amount > 0 else None
                            added, skipped = import_pack(data, pack, limit)
                            st.success(f"已导入 {added} 个新词，跳过重复 {skipped} 个。")
                            st.rerun()

# ------------------------------ 添加单词 -----------------------------------
with tab_add:
    st.subheader("添加单词")
    mode = st.radio("选择添加方式", ["单个添加", "批量添加（只填单词）"], horizontal=True)

    if mode == "单个添加":
        with st.form("add_one"):
            n_word = st.text_input("单词 *", placeholder="例如：abandon")
            n_phonetic = st.text_input("音标（可不填）", placeholder="/əˈbændən/")
            n_meaning = st.text_input("中文释义（可不填）", placeholder="放弃；抛弃")
            n_en = st.text_area("英文解释（可不填）", height=70)
            n_phrases = st.text_area("常用词组（可不填，一行一条）", height=80)
            n_examples = st.text_area("例句（可不填，一行一条）", height=80)
            n_note = st.text_area("笔记（可不填）", height=60)
            add_one = st.form_submit_button("加入词库")
        if add_one:
            name = n_word.strip()
            if not name:
                st.warning("请先填单词。")
            elif any(w["word"].lower() == name.lower() for w in words):
                st.warning(f"「{name}」已经在词库里了。")
            else:
                data["words"].append(make_word(
                    name, n_phonetic, n_meaning, n_en,
                    n_phrases, n_examples, n_note
                ))
                save_data(data)
                st.success(f"已加入「{name}」，今天就可以复习。")
                st.rerun()
    else:
        st.caption("一行一个单词，或用逗号、空格分隔。详细信息可以之后再补。")
        bulk = st.text_area("粘贴单词列表", height=160,
                            placeholder="abandon\nbenefit\nconsider\ndeliberate")
        if st.button("批量加入"):
            names = [x.strip() for x in bulk.replace(",", "\n").split() if x.strip()]
            existing = {w["word"].lower() for w in words}
            fresh, skipped = [], []
            for name in names:
                if name.lower() in existing:
                    skipped.append(name)
                else:
                    existing.add(name.lower())
                    fresh.append(name)
            for name in fresh:
                data["words"].append(make_word(name))
            save_data(data)
            st.success(f"成功加入 {len(fresh)} 个"
                       + (f"，跳过重复 {len(skipped)} 个" if skipped else "") + "。")
            st.rerun()

# ------------------------------ 说明与数据 ---------------------------------
with tab_data:
    st.subheader("怎么用")
    st.markdown(
        "0. 打开软件先登录（第一次用点【注册新账号】），进度按账号分开保存，换人用互不影响。\n"
        "1. 去【添加单词】把生词加进来，支持一次粘贴很多个。\n"
        "2. 每天打开【今日复习】，先自己回忆，点「显示答案」对照，再选「记住了」或「忘了」。\n"
        "3. 点「记住了」后，软件按 1 → 2 → 4 → 7 → 15 → 30 → 60 → 120 天自动安排下次复习。\n"
        "4. 想看收录了哪些错词，去【我的错词】；点「查看」才展开词组和例句。"
    )

    with st.expander("想让我（AI）帮你补全单词详情？"):
        st.markdown(
            "软件运行时不会自动联网查询。你可以直接在对话里把单词发给我，"
            "比如「帮我补充 abandon、benefit 的释义、词组、例句和英文解释」，"
            "我会直接写进你本地的词库文件，你不用做任何事。\n\n"
            "如果你想自己导入，也可以把整理好的 JSON 粘贴到下面："
        )
        st.code(
            '[{"word":"abandon","phonetic":"/əˈbændən/",'
            '"meaning_cn":"放弃","definition_en":"to give up completely",'
            '"phrases":["abandon oneself to 沉溺于"],'
            '"examples":["He abandoned the plan."]}]',
            language="json",
        )
        pack_text = st.text_area("把 JSON 粘贴到这里", height=130)
        if st.button("导入补充内容"):
            try:
                pack = json.loads(pack_text)
                added, updated = merge_pack(data, pack)
                st.success(f"导入完成：新增 {added} 个，更新 {updated} 个。")
                st.rerun()
            except Exception as exc:
                st.error(f"导入失败：{exc}。请确认粘贴的是完整的 JSON 数组。")

    with st.expander("以后想全自动查询？（现在不用管）"):
        st.markdown(
            "程序里预留了接口。将来想让软件点一下按钮就自动查词，"
            "申请一个大模型 API key（比如 DeepSeek）填在下面即可。"
            "现在留空完全不影响使用。"
        )
        s = data["settings"]
        a_base = st.text_input("接口地址（OpenAI 兼容）",
                               value=s.get("api_base", ""),
                               placeholder="https://api.deepseek.com/v1")
        a_key = st.text_input("API Key", value=s.get("api_key", ""), type="password")
        a_model = st.text_input("模型名", value=s.get("model", ""),
                                placeholder="deepseek-chat")
        if st.button("保存接口设置"):
            data["settings"] = {"api_base": a_base.strip(),
                                "api_key": a_key.strip(),
                                "model": a_model.strip()}
            save_data(data)
            st.success("已保存。")

    st.write("")
    st.subheader("账号与本机进度")
    st.caption("每个账号背到哪儿、收藏了哪些词，都单独存在自己的文件里，互不影响。")
    _store = load_users()
    _rows = ('<div class="user-row head"><div>账号</div><div>上次登录</div>'
             '<div>进度文件</div></div>')
    for _rec in _store["users"].values():
        _p = USER_DATA_DIR / _rec.get("data_file", "")
        try:
            _cnt = len(json.loads(_p.read_text(encoding="utf-8")).get("words", []))
            _cnt = f"{_cnt} 词"
        except Exception:
            _cnt = "—"
        _rows += (f'<div class="user-row"><div>'
                  f'{esc(_rec.get("display", _rec["name"]))}'
                  f'<span class="acct-meta"> · {esc(_rec["name"])} · {_cnt}</span></div>'
                  f'<div>{esc(_rec.get("last_login") or "从未登录")}</div>'
                  f'<div>{esc(_rec.get("data_file", ""))}</div></div>')
    st.html(_rows)

    _sw1, _sw2 = st.columns([1, 3])
    with _sw1:
        if st.button("切换账号", key="switch_acct"):
            end_session()
            st.rerun()
    with _sw2:
        st.caption("切换后回到登录页，用另一个账号登进来，进度会自动换成那个人的。")

    st.write("")
    st.subheader("备份与恢复")
    st.caption("这里导出的是当前登录账号的数据。建议偶尔导出一份，换电脑时可以导回来。")
    st.download_button(
        f"导出「{user.get('display', user['name'])}」的全部数据",
        data=json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"),
        file_name=f"vocab_backup_{_slug(user['name'])}.json",
        mime="application/json",
    )
    backup = st.file_uploader("导入备份文件（会覆盖当前账号的数据）", type=["json"])
    if backup is not None:
        if st.button("确认覆盖导入"):
            try:
                incoming = json.loads(backup.getvalue().decode("utf-8"))
                if not isinstance(incoming, dict) or "words" not in incoming:
                    raise ValueError("不是有效的生词本备份文件")
                save_data(incoming)
                st.success("导入成功")
                st.rerun()
            except Exception as exc:
                st.error(f"导入失败：{exc}")

st.html(f'<div class="footer-note">单词记 · {esc(user.get("display", user["name"]))}'
        ' 的词本 · 数据只保存在本机</div>')
