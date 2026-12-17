"""Tier-0 Local Fuzzy File & Folder Finder + Interactive macOS Finder Picker ($0, <100ms).

Solves the real everyday user pain point:
  "I roughly remember a file/folder's topic or keywords, find it fast and pop open
   a Finder window where I can preview/click/pick it myself."

How it works (0 screenshots, 0 VLM visual turns):
1. Detects fuzzy local file/folder lookup requests (Chinese & English) while never
   interfering with web/browser tasks.
2. Runs a fast bounded local scan of Desktop / Downloads / Documents (plus optional
   macOS Spotlight `mdfind` fallback for deeper folders) with bilingual multi-token
   fuzzy scoring (exact tokens, Chinese character bigrams, location hints, file-type
   hints, and recency tie-breaking).
3. Opens a ready-to-click macOS Finder window:
   - Single clear folder match -> opens that folder directly in Finder (`open <dir>`).
   - Single clear file match -> reveals & highlights it in Finder (`open -R <file>`).
   - Multiple fuzzy matches (or explicit "let me pick") -> creates a clean Finder
     picker folder (`~/Library/Caches/Freefall/搜索结果/`) of numbered symlinks pointing
     to the real files/folders and opens it in Finder so the user can Spacebar-QuickLook
     or double-click any candidate immediately (without ever moving/modifying real files).
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Iterable, Sequence


DEFAULT_PICKER_DIR = Path.home() / "Library" / "Caches" / "Freefall" / "搜索结果"

_WEB_SIGNAL_RE = re.compile(
    r"(https?://|github\.com|youtube\.com|google\s+chrome|\bchrome\b|\bsafari\b|浏览器|网页|标签页|网站|热榜|视频)",
    re.I,
)
_FIND_VERB_RE = re.compile(
    r"(找|搜|查一下|查下|查找|定位|在哪|哪里|\bfind\b|\bsearch\b|\blocate\b|\breveal\b)",
    re.I,
)
_CREATE_OR_WRITE_RE = re.compile(
    r"(新建|创建|写一|写段|写篇|撰写|打字|新增|\bcreate\s+a?\s*new\b|\bwrite\s+a\b|\bcompose\b)",
    re.I,
)
_OPEN_LOCAL_DIR_RE = re.compile(
    r"(打开.{0,12}(桌面|下载|文档|访达|文件夹|目录)|open\s+[\"']?~/|open\s+.*(folder|directory|desktop|downloads))",
    re.I,
)
_LOCAL_TARGET_RE = re.compile(
    r"(文件夹|目录|文件|桌面|下载|文档|访达|表格|发票|报销|合同|报价|照片|图片|截图|资料|压缩包|"
    r"\bfolder\b|\bdirectory\b|\bfile\b|\bdesktop\b|\bdownloads?\b|\bdocuments?\b|\bfinder\b|"
    r"\bpdf\b|\bxlsx?\b|\bdocx?\b|\bpptx?\b|\bcsv\b|\bzip\b|\bexcel\b|\bword\b)",
    re.I,
)
_PICKER_HINT_RE = re.compile(
    r"(让我(点选|选|挑|看)|给我(选|挑)|点选|候选|列表|窗口让我|let\s+me\s+(pick|choose|select)|picker)",
    re.I,
)
_FOLLOWUP_ACTION_RE = re.compile(
    r"(备忘录|计算器|发邮件|发给|发送|回复|微信|钉钉|编辑|修改|删除|重命名|上传|总结内容|读取里面|统计里面|"
    r"\bnotes\b|\bcalculator\b|\bemail\b|\bsend\b|\breply\b|\bedit\b|\bdelete\b|\brename\b|\bupload\b|\bsummarize\b)",
    re.I,
)

_SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    ".Trash", "Library", ".cache", ".npm", ".cargo", "build", "dist",
}

_CN_STOPWORDS = {
    "帮我", "请帮", "请问", "一下", "一个", "那个", "这个", "关于", "有关", "相关",
    "里面", "上面", "桌面", "桌上", "下载", "文档", "电脑", "本地", "访达",
    "文件", "文件夹", "目录", "资料", "东西", "窗口", "并且", "然后", "顺便",
    "找到", "找出", "寻找", "搜索", "查找", "打开", "定位", "显示", "出来",
    "让我", "给我", "可以", "能够", "点选", "选择", "挑选", "一下", "比较", "模糊",
    "最近", "最新", "刚刚", "昨天", "今天", "所有", "全部", "所有",
}
_EN_STOPWORDS = {
    "find", "search", "locate", "open", "show", "reveal", "me", "my", "the", "a", "an",
    "on", "in", "at", "of", "for", "about", "with", "and", "then", "please", "help",
    "desktop", "downloads", "download", "documents", "document", "finder", "local",
    "file", "files", "folder", "folders", "dir", "directory", "window", "let", "pick",
    "choose", "select", "recent", "latest",
}

_EXT_HINTS: list[tuple[re.Pattern[str], set[str]]] = [
    (re.compile(r"(表格|\bexcel\b|\bxlsx?\b|\bcsv\b)", re.I), {".xlsx", ".xls", ".csv", ".numbers"}),
    (re.compile(r"(\bpdf\b|发票|合同)", re.I), {".pdf"}),
    (re.compile(r"(\bword\b|\bdocx?\b)", re.I), {".docx", ".doc", ".pages"}),
    (re.compile(r"(\bpptx?\b|幻灯片|演示)", re.I), {".pptx", ".ppt", ".key"}),
    (re.compile(r"(图片|照片|截图|\bpng\b|\bjpg\b|\bjpeg\b)", re.I), {".png", ".jpg", ".jpeg", ".webp", ".heic"}),
    (re.compile(r"(视频|录屏|\bmp4\b|\bmov\b)", re.I), {".mp4", ".mov", ".mkv"}),
    (re.compile(r"(压缩包|\bzip\b)", re.I), {".zip", ".rar", ".7z", ".tar", ".gz"}),
]


@dataclass
class FileMatch:
    path: Path
    is_dir: bool
    score: float
    mtime: float
    matched_tokens: list[str]

    @property
    def kind(self) -> str:
        return "folder" if self.is_dir else "file"

    @property
    def short_label(self) -> str:
        home = str(Path.home())
        p = str(self.path)
        if p.startswith(home):
            p = "~" + p[len(home) :]
        return f"[{'文件夹' if self.is_dir else '文件'}] {self.path.name} ({p})"


def is_local_file_find_request(task: str) -> bool:
    """True when the user is asking to locate/open an existing local macOS file or folder."""
    t = (task or "").strip()
    if len(t) < 4:
        return False
    if _WEB_SIGNAL_RE.search(t):
        return False
    if _CREATE_OR_WRITE_RE.search(t):
        return False
    if _FIND_VERB_RE.search(t) and _LOCAL_TARGET_RE.search(t):
        return True
    return bool(_OPEN_LOCAL_DIR_RE.search(t) and _LOCAL_TARGET_RE.search(t))


def has_followup_beyond_open(task: str) -> bool:
    """True if the task asks for additional cross-app work after locating/opening the file."""
    return bool(_FOLLOWUP_ACTION_RE.search(task or ""))


def wants_picker_window(task: str) -> bool:
    return bool(_PICKER_HINT_RE.search(task or ""))


def extract_query_tokens(query: str) -> list[str]:
    """Extract informative EN/alphanumeric words and Chinese phrases/bigrams from a fuzzy description."""
    q = (query or "").strip()
    tokens: list[str] = []

    def _add(tok: str) -> None:
        t = tok.strip().lower()
        if not t or t in _EN_STOPWORDS or t in _CN_STOPWORDS:
            return
        if len(t) < 2:
            return
        if t not in tokens:
            tokens.append(t)

    # 1. English / alphanumeric tokens (e.g. expo, 2026, invoice, q4, pdf)
    for m in re.findall(r"[A-Za-z0-9][A-Za-z0-9_\-]{1,}", q):
        _add(m)

    # 2. Chinese segments split around stopwords and punctuation
    cn_clean = q
    for sw in sorted(_CN_STOPWORDS, key=len, reverse=True):
        cn_clean = cn_clean.replace(sw, " ")
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", cn_clean):
        if len(seg) <= 4:
            _add(seg)
        else:
            # Also add whole phrase and 2-char bigrams for fuzzy matching (e.g. "德国报销" -> "德国", "报销")
            _add(seg)
            for i in range(0, len(seg) - 1):
                bg = seg[i : i + 2]
                if bg not in _CN_STOPWORDS:
                    _add(bg)
        if len(seg) in (3, 4):
            for i in range(0, len(seg) - 1):
                bg = seg[i : i + 2]
                if bg not in _CN_STOPWORDS:
                    _add(bg)

    return tokens[:16]


def _location_roots(query: str, roots: Sequence[Path] | None = None) -> tuple[list[Path], set[Path]]:
    home = Path.home()
    if roots is not None:
        base = [Path(r) for r in roots if Path(r).exists()]
        return base, set()
    desktop = home / "Desktop"
    downloads = home / "Downloads"
    documents = home / "Documents"
    all_roots = [p for p in (desktop, downloads, documents) if p.exists()]
    boosted: set[Path] = set()
    q_low = (query or "").lower()
    if any(k in q_low for k in ("桌面", "桌上", "desktop")):
        if desktop.exists():
            boosted.add(desktop)
    if any(k in q_low for k in ("下载", "downloads", "download")):
        if downloads.exists():
            boosted.add(downloads)
    if any(k in q_low for k in ("文档", "documents")):
        if documents.exists():
            boosted.add(documents)
    # Put boosted roots first so fast scan prioritizes them.
    ordered = [r for r in all_roots if r in boosted] + [r for r in all_roots if r not in boosted]
    return ordered, boosted


def _score_candidate(
    path: Path,
    *,
    is_dir: bool,
    mtime: float,
    tokens: Sequence[str],
    query: str,
    boosted_roots: set[Path],
    now: float,
) -> FileMatch | None:
    name_low = path.name.lower()
    parent_low = str(path.parent).lower()
    matched: list[str] = []
    score = 0.0

    for tok in tokens:
        if tok in name_low:
            matched.append(tok)
            # Longer / ASCII proper-noun tokens carry stronger discriminative weight
            w = 4.0 if re.match(r"^[a-z0-9_\-]+$", tok) else (3.0 if len(tok) >= 3 else 2.2)
            score += w
        elif tok in parent_low:
            matched.append(tok)
            score += 0.9

    if not matched:
        return None

    # Multi-token synergy bonus (e.g. matching BOTH "expo" and "报销" and "欧洲")
    if len(matched) >= 2:
        score += 2.5 * (len(matched) - 1)

    q_low = (query or "").lower()
    # Folder vs file preference
    wants_folder = bool(re.search(r"(文件夹|目录|\bfolder\b|\bdirectory\b)", q_low))
    if wants_folder and is_dir:
        score += 3.0
    elif not wants_folder and not is_dir:
        score += 0.4

    # Extension hint boost
    ext = path.suffix.lower()
    for pat, exts in _EXT_HINTS:
        if pat.search(q_low) and ext in exts:
            score += 2.5

    # Location boost (e.g. Desktop when user said "桌面")
    for br in boosted_roots:
        try:
            path.relative_to(br)
            score += 2.0
            # Direct child of Desktop gets an extra small bump
            if path.parent == br:
                score += 1.0
            break
        except ValueError:
            pass

    # Mild recency tie-breaker (stronger when user says "最近/最新/刚刚")
    age_days = max(0.0, (now - mtime) / 86400.0)
    recency_scale = 2.0 if re.search(r"(最近|最新|刚刚|\brecent\b|\blatest\b)", q_low) else 0.5
    score += recency_scale / (1.0 + age_days / 14.0)

    return FileMatch(path=path, is_dir=is_dir, score=round(score, 3), mtime=mtime, matched_tokens=matched)


def _spotlight_fallback(tokens: Sequence[str], roots: Sequence[Path], *, limit: int = 120) -> list[Path]:
    """Use macOS `mdfind` for fast full-home Spotlight hits (covers deep & historical folders in <150ms)."""
    if sys.platform != "darwin" or not tokens:
        return []
    # Pick the strongest 1-2 tokens for Spotlight query
    strong = sorted(tokens, key=lambda t: (bool(re.match(r"^[a-z0-9_\-]+$", t)), len(t)), reverse=True)[:2]
    found: list[Path] = []
    seen: set[str] = set()
    skip_substrings = ("/Library/", "/.git/", "/node_modules/", "/.venv", "/.Trash/", "/__pycache__/", "/.cache/")
    for tok in strong:
        safe_tok = tok.replace('"', "").replace("\\", "").strip()
        if len(safe_tok) < 2:
            continue
        cmd = ["mdfind", "-onlyin", str(Path.home()), "-name", safe_tok]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=1.8, check=False)
        except Exception:
            continue
        for line in (out.stdout or "").splitlines():
            p = line.strip()
            if not p or p in seen:
                continue
            if any(s in p for s in skip_substrings):
                continue
            seen.add(p)
            path = Path(p)
            if path.exists():
                found.append(path)
                if len(found) >= limit:
                    return found
    return found


def search_local_files(
    query: str,
    *,
    roots: Sequence[Path] | None = None,
    max_depth: int = 5,
    max_results: int = 30,
    use_spotlight: bool = True,
) -> list[FileMatch]:
    """Fast (~100ms) fuzzy search merging Desktop/Downloads/Documents walk + macOS Spotlight across all history."""
    tokens = extract_query_tokens(query)
    if not tokens:
        return []
    scan_roots, boosted = _location_roots(query, roots)
    now = time.time()
    seen_paths: set[Path] = set()
    scored: list[FileMatch] = []
    scanned = 0
    max_scan = 12000

    for root in scan_roots:
        root_depth = len(root.parts)
        for cur_dir, dirnames, filenames in os.walk(root, topdown=True):
            cur_p = Path(cur_dir)
            depth = len(cur_p.parts) - root_depth
            # Prune hidden/noisy dirs and respect depth cap
            dirnames[:] = [
                d for d in dirnames
                if not d.startswith(".") and d not in _SKIP_DIRS and not d.endswith(".app")
            ]
            if depth >= max_depth:
                dirnames[:] = []

            entries: list[tuple[Path, bool]] = [(cur_p / d, True) for d in dirnames]
            entries.extend((cur_p / f, False) for f in filenames if not f.startswith("."))

            for cand, is_dir in entries:
                scanned += 1
                if scanned > max_scan:
                    break
                if cand in seen_paths:
                    continue
                try:
                    st = cand.stat()
                except OSError:
                    continue
                m = _score_candidate(
                    cand,
                    is_dir=is_dir,
                    mtime=st.st_mtime,
                    tokens=tokens,
                    query=query,
                    boosted_roots=boosted,
                    now=now,
                )
                if m is not None:
                    seen_paths.add(cand)
                    scored.append(m)
            if scanned > max_scan:
                break

    if use_spotlight and roots is None:
        for cand in _spotlight_fallback(tokens, scan_roots, limit=max(80, max_results * 4)):
            if cand in seen_paths:
                continue
            try:
                st = cand.stat()
                is_dir = cand.is_dir()
            except OSError:
                continue
            m = _score_candidate(
                cand,
                is_dir=is_dir,
                mtime=st.st_mtime,
                tokens=tokens,
                query=query,
                boosted_roots=boosted,
                now=now,
            )
            if m is not None:
                seen_paths.add(cand)
                scored.append(m)

    scored.sort(key=lambda m: (m.score, m.mtime), reverse=True)
    return scored[:max_results]


def populate_picker_folder(
    matches: Sequence[FileMatch], picker_dir: Path = DEFAULT_PICKER_DIR, *, max_items: int = 30
) -> Path:
    """Create a clean Finder window folder populated ONLY with date-tagged symlinks to matched real files/folders."""
    picker_dir.mkdir(parents=True, exist_ok=True)
    # Remove ONLY previous symlinks inside the cache picker dir (never touch real user files!).
    for old in list(picker_dir.iterdir()):
        try:
            if old.is_symlink():
                old.unlink()
        except OSError:
            pass
    for idx, m in enumerate(matches[:max_items], 1):
        safe_name = m.path.name.replace("/", "_")
        try:
            date_tag = time.strftime("%Y-%m-%d", time.localtime(m.mtime))
        except Exception:
            date_tag = "0000-00-00"
        link_name = f"{idx:02d}_{date_tag}_{safe_name}"
        link_path = picker_dir / link_name
        if link_path.exists() or link_path.is_symlink():
            try:
                link_path.unlink()
            except OSError:
                continue
        try:
            link_path.symlink_to(m.path)
        except OSError:
            continue
    return picker_dir


def open_matches_in_finder(
    matches: Sequence[FileMatch],
    *,
    force_picker: bool = False,
    picker_dir: Path = DEFAULT_PICKER_DIR,
    execute: bool = True,
) -> tuple[str, Path | None]:
    """Open the best match directly, reveal a single file, or open a multi-choice Finder Picker window.

    Returns (mode, opened_path):
      mode in {"open_folder", "reveal_file", "picker_window", "none"}
    """
    if not matches:
        return "none", None

    top = matches[0]
    ambiguous = len(matches) >= 2 and (matches[1].score >= top.score * 0.72)
    use_picker = bool(len(matches) >= 2 and (force_picker or ambiguous))

    if use_picker:
        pdir = populate_picker_folder(matches, picker_dir=picker_dir)
        if execute and sys.platform == "darwin":
            subprocess.run(["open", str(pdir)], check=False)
        return "picker_window", pdir

    if top.is_dir:
        if execute and sys.platform == "darwin":
            subprocess.run(["open", str(top.path)], check=False)
        return "open_folder", top.path

    # Single file match -> reveal & highlight it inside its real parent Finder window so user can preview/click!
    if execute and sys.platform == "darwin":
        subprocess.run(["open", "-R", str(top.path)], check=False)
    return "reveal_file", top.path
