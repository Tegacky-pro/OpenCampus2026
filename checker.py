#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
大学オープンキャンパス情報 自動更新チェッカー
使い方: python3 checker.py
必要: pip3 install -r requirements.txt
"""

import hashlib
import json
import os
import re
import smtplib
import subprocess
from datetime import datetime
from email.mime.text import MIMEText
from pathlib import Path
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup

# === パス設定 ===
SCRIPT_DIR = Path(__file__).parent.resolve()
HTML_FILE  = SCRIPT_DIR / "opencampus2026_rikei.html"
HASH_FILE  = SCRIPT_DIR / ".url_hashes.json"
LOG_FILE   = SCRIPT_DIR / "update_log.txt"
ENV_FILE   = SCRIPT_DIR / ".env"

# === 監視対象大学 ===
UNIVERSITIES: Dict[str, str] = {
    "東京大学":     "https://www.u-tokyo.ac.jp/ja/admissions/undergraduate/d04_02.html",
    "京都大学":     "https://www.kyoto-u.ac.jp/ja/admissions/about/open",
    "北海道大学":   "https://www.hokudai.ac.jp/admission/events/oc/",
    "東北大学":     "https://admissions.tohoku.ac.jp/ja/events/opencampus/",
    "名古屋大学":   "https://nuoc.adm.nagoya-u.ac.jp/",
    "大阪大学":     "https://www.oc.icho.osaka-u.ac.jp/",
    "九州大学":     "https://www.kyushu-u.ac.jp/ja/admission/opencampus/",
    "横浜国立大学": "https://www.ynu.ac.jp/exam/ynu/opencampus.html",
    "筑波大学":     "https://ac.tsukuba.ac.jp/opencampus-2026summer/",
    "早稲田大学":   "https://www.waseda.jp/inst/admission/visiting/opencampus/",
    "慶應義塾大学": "https://www.keio.ac.jp/ja/admissions/faculty/OC/",
    "上智大学":     "https://adm.sophia.ac.jp/jpn/news/gakubu_ad/sophia-open-campus-2026_news/",
    "東京理科大学": "https://www.tus.ac.jp/admissions/university/visittus/opencampus/",
    "明治大学":     "https://www.meiji.ac.jp/exam/event/opencampus/index.html",
    "青山学院大学": "https://www.aoyama.ac.jp/admission/undergraduate/open_campus/open_campus.html",
    "立教大学":     "https://www.rikkyo.ac.jp/admissions/visit/opencampus/index.html",
    "中央大学":     "https://www.chuo-u.ac.jp/connect/event/opencampus2026.html",
    "法政大学":     "https://nyushi.hosei.ac.jp/event/oc/",
}

BADGE_HTML  = '<span class="oc-update-badge" style="color:#e74c3c;font-weight:bold;font-size:0.85em;margin-left:8px;">🆕 更新あり・要確認</span>'
BADGE_CLASS = "oc-update-badge"


def load_env():
    """環境変数を .env ファイルから読み込む"""
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                os.environ.setdefault(key.strip(), val.strip())


def log(message: str):
    """標準出力とログファイルに書き込む"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {message}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def fetch_page_hash(url: str) -> Optional[str]:
    """URLのページ本文をハッシュ化して返す（失敗時は None）"""
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; OC-Checker/1.0)"}
        resp = requests.get(url, headers=headers, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        # 動的に変わりやすい要素を除去して本文のみ比較
        for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
    except Exception as e:
        log(f"  [取得エラー] {e}")
        return None


def load_hashes() -> Dict[str, str]:
    if HASH_FILE.exists():
        try:
            return json.loads(HASH_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_hashes(hashes: Dict[str, str]):
    HASH_FILE.write_text(json.dumps(hashes, ensure_ascii=False, indent=2), encoding="utf-8")


def update_html(updated_universities: List[str]):
    """HTMLにバッジ追加＋フッター日付を更新する"""
    if not HTML_FILE.exists():
        log(f"[警告] HTMLファイルが見つかりません: {HTML_FILE}")
        return

    content = HTML_FILE.read_text(encoding="utf-8")
    soup = BeautifulSoup(content, "html.parser")

    # 既存バッジを全削除（重複防止）
    for badge in soup.find_all(class_=BADGE_CLASS):
        badge.decompose()

    # 詳細テーブルの td.td-u に大学名でバッジを追加
    for univ_name in updated_universities:
        matched = False
        for td in soup.find_all("td", class_="td-u"):
            if univ_name in td.get_text():
                new_badge = BeautifulSoup(BADGE_HTML, "html.parser")
                td.append(new_badge)
                matched = True
        if not matched:
            log(f"  [警告] '{univ_name}' のHTML要素が見つかりませんでした")

    # フッターの最終確認日を更新（例: 最終確認日：2026年6月6日）
    now_str = datetime.now().strftime("%Y年%m月%d日 %H:%M")
    footer = soup.find("footer")
    if footer:
        for text_node in footer.find_all(string=lambda t: t and "最終確認日" in t):
            new_text = re.sub(
                r"最終確認日：\d{4}年\d{1,2}月\d{1,2}日",
                f"最終確認日：{now_str}",
                str(text_node)
            )
            if new_text != str(text_node):
                text_node.replace_with(new_text)
                break

    HTML_FILE.write_text(str(soup), encoding="utf-8")
    log(f"HTML更新完了（バッジ追加: {len(updated_universities)}校）")


def git_push() -> bool:
    """変更を git commit → push する"""
    try:
        now_str  = datetime.now().strftime("%Y-%m-%d %H:%M")
        targets  = [HTML_FILE.name, LOG_FILE.name, HASH_FILE.name]

        # 変更がなければコミットをスキップ
        status = subprocess.run(
            ["git", "status", "--porcelain"] + targets,
            cwd=SCRIPT_DIR, capture_output=True, text=True
        )
        if not status.stdout.strip():
            log("Git: 変更なし（コミットをスキップ）")
            return True

        for cmd in [
            ["git", "add"] + targets,
            ["git", "commit", "-m", f"自動更新 {now_str}"],
            ["git", "push", "origin", "main"],
        ]:
            result = subprocess.run(cmd, cwd=SCRIPT_DIR, capture_output=True, text=True)
            if result.returncode != 0:
                log(f"[Gitエラー] {result.stderr.strip()}")
                return False

        log("GitHub Pagesへのプッシュ完了")
        return True
    except Exception as e:
        log(f"[Gitエラー] {e}")
        return False


def send_notification(updated_universities: List[str]):
    """更新があった場合に通知を送る（Gmail または Slack）"""
    if not updated_universities:
        return

    method  = os.environ.get("OC_NOTIFY", "none")
    subject = f"【OC更新】{len(updated_universities)}校のページが変更されました"
    body = (
        "以下の大学のオープンキャンパスページで変更を検知しました。\n"
        "内容を確認してHTMLを手動で更新してください。\n\n"
        "更新校:\n" + "\n".join(f"  ・{u}" for u in updated_universities) + "\n\n"
        f"公開URL: https://tegacky-pro.github.io/oc2026/opencampus2026_rikei.html\n"
        f"実行日時: {datetime.now().strftime('%Y年%m月%d日 %H:%M')}\n"
    )

    if method == "gmail":
        gmail_from = os.environ.get("OC_GMAIL_FROM", "")
        gmail_to   = os.environ.get("OC_GMAIL_TO", "")
        gmail_pass = os.environ.get("OC_GMAIL_PASSWORD", "")
        if not all([gmail_from, gmail_to, gmail_pass]):
            log("[通知エラー] Gmailの設定が不完全です（.env を確認）")
            return
        try:
            msg = MIMEText(body, "plain", "utf-8")
            msg["Subject"] = subject
            msg["From"]    = gmail_from
            msg["To"]      = gmail_to
            with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
                smtp.login(gmail_from, gmail_pass)
                smtp.send_message(msg)
            log("メール通知を送信しました")
        except Exception as e:
            log(f"[メール送信エラー] {e}")

    elif method == "slack":
        webhook = os.environ.get("OC_SLACK_WEBHOOK", "")
        if not webhook:
            log("[通知エラー] OC_SLACK_WEBHOOK が未設定です")
            return
        try:
            requests.post(webhook, json={"text": f"*{subject}*\n{body}"}, timeout=10)
            log("Slack通知を送信しました")
        except Exception as e:
            log(f"[Slack通知エラー] {e}")

    else:
        log("通知: 未設定（.env の OC_NOTIFY を gmail または slack に変更してください）")


def main():
    load_env()
    log("=" * 52)
    log("オープンキャンパス情報チェック 開始")

    old_hashes: Dict[str, str] = load_hashes()
    new_hashes: Dict[str, str] = {}
    updated_universities: List[str] = []
    error_count = 0

    for univ_name, url in UNIVERSITIES.items():
        log(f"チェック中: {univ_name}")
        current_hash = fetch_page_hash(url)

        if current_hash is None:
            # エラー時は前回値をそのまま保持
            new_hashes[univ_name] = old_hashes.get(univ_name, "")
            error_count += 1
            continue

        new_hashes[univ_name] = current_hash
        old_hash = old_hashes.get(univ_name, "")

        if not old_hash:
            log("  → 初回登録（ベースライン保存）")
        elif current_hash != old_hash:
            log("  → ★★★ 更新を検知 ★★★")
            updated_universities.append(univ_name)
        else:
            log("  → 変化なし")

    save_hashes(new_hashes)

    log(f"\n結果: 更新検知={len(updated_universities)}校 / エラー={error_count}校")

    update_html(updated_universities)
    git_push()

    if updated_universities:
        send_notification(updated_universities)

    log("チェック完了")
    log("=" * 52 + "\n")


if __name__ == "__main__":
    main()
