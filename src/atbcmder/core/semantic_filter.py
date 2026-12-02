"""Natural-language Spotlight filtering with rule and optional AI parsing."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QThread, Signal

from .config import Config
from .i18n import safe_tr, tr
from .llm_config import LlmConfig


class SemanticFilterError(RuntimeError):
    pass


_AI_PROVIDER_DEFAULTS = {
    "gemini": ("gemini-3.1-flash-lite", "https://generativelanguage.googleapis.com/v1beta"),
    "openai": ("gpt-4.1-mini", "https://api.openai.com/v1"),
    "deepseek": ("deepseek-chat", "https://api.deepseek.com/v1"),
    "github": ("gpt-4.1-mini", "https://models.github.ai/inference"),
    "groq": ("llama-3.3-70b-versatile", "https://api.groq.com/openai/v1"),
    "openrouter": ("deepseek/deepseek-chat", "https://openrouter.ai/api/v1"),
    "custom": ("", ""),
}


def configured_ai_providers(config: LlmConfig | Config | None = None) -> tuple[str, ...]:
    cfg = config or LlmConfig()
    if not cfg.get("semantic_filter", "ai_enabled", default=True):
        return ()
    configured: list[str] = []
    for provider, (default_model, default_url) in _AI_PROVIDER_DEFAULTS.items():
        api_key = os.environ.get(f"ATBCMDER_{provider.upper()}_API_KEY", "") or str(
            cfg.get("semantic_filter", f"{provider}_api_key", default="")
        )
        model = str(cfg.get("semantic_filter", f"{provider}_model", default=default_model))
        base_url = str(
            cfg.get("semantic_filter", f"{provider}_base_url", default=default_url)
        )
        if api_key.strip() and model.strip() and base_url.strip():
            configured.append(provider)
    return tuple(configured)


@dataclass(frozen=True)
class SemanticIntent:
    original_text: str
    text: str
    query: str
    global_scope: bool = False
    force_ai: bool = False
    group_by: str = ""
    matched_terms: tuple[str, ...] = field(default_factory=tuple)
    operation: str = "filter"
    target_type: str = "all"
    recursive_scope: bool = False

    @property
    def needs_ai(self) -> bool:
        return self.force_ai or not self.query


@dataclass(frozen=True)
class SemanticSearchResult:
    intent: SemanticIntent
    query: str
    paths: tuple[str, ...]
    used_ai: bool


_TYPE_CONDITIONS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("pdf", "pdf文件", "pdf 文件", "pdfs"), 'kMDItemContentTypeTree == "com.adobe.pdf"'),
    (("视频", "影片", "video", "movie", "videos", "movies"), 'kMDItemContentTypeTree == "public.movie"'),
    (("图片", "图像", "照片", "image", "photo", "images", "photos"), 'kMDItemContentTypeTree == "public.image"'),
    (("音频", "音乐", "audio", "music", "audios"), 'kMDItemContentTypeTree == "public.audio"'),
    (("代码", "源码", "source code", "code"), 'kMDItemContentTypeTree == "public.source-code"'),
    (("文档", "document", "documents", "docs"), 'kMDItemContentTypeTree == "public.content"'),
)

_EXTENSIONS = {
    "md", "markdown", "py", "swift", "js", "ts", "tsx", "jsx", "json",
    "yaml", "yml", "toml", "log", "txt", "csv", "doc", "docx", "xls",
    "xlsx", "ppt", "pptx", "zip", "7z", "tar", "gz", "rar",
    "png", "jpg", "jpeg", "gif", "bmp", "svg", "webp", "icns", "ico",
    "mp3", "wav", "flac", "aac", "ogg", "m4a",
    "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm",
    "pdf", "sh", "bat", "exe", "app", "dmg", "iso", "bin",
    "html", "htm", "css", "xml", "sql", "db", "sqlite",
    "java", "c", "cpp", "h", "hpp", "cs", "go", "rs", "php", "rb",
}

_SEMANTIC_HINT_RE = re.compile(
    r"(?:今天|昨天|近\s*\d+\s*(?:小时|天)|大于|小于|超过|至少|至多|"
    r"大文件|包含|内容|视频|影片|图片|图像|照片|音频|音乐|代码|源码|文档|"
    r"today|yesterday|last\s+\d+\s+(?:hours?|days?)|contains?|"
    r"larger\s+than|smaller\s+than|\b(?:pdfs?|videos?|movies?|images?|photos?|audios?|docs?|code)\b|"
    r"[<>]=?\s*\d+(?:\.\d+)?\s*(?:kb?|mb?|gb?|tb?)\b|/group\s+by)",
    re.IGNORECASE,
)


def _quoted(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def looks_like_semantic_filter(text: str) -> bool:
    stripped = text.strip()
    return bool(stripped.startswith(("?", "//")) or _SEMANTIC_HINT_RE.search(stripped))


class RuleBasedSemanticParser:
    def parse(self, text: str) -> SemanticIntent:
        original = text
        value = text.strip()
        global_scope = value.startswith("//")
        if global_scope:
            value = value[2:].lstrip()
        elif value.startswith("/"):
            value = value[1:].lstrip()

        force_ai = value.startswith("?")
        if force_ai:
            value = value[1:].lstrip()

        if re.search(r"(?:clear selection|取消全部选择|清除选择)", value, re.IGNORECASE):
            operation = "selection_clear"
        elif re.search(r"(?:select all visible|全选当前结果|选择所有可见项目)", value, re.IGNORECASE):
            operation = "select_all"
        elif re.search(r"(?:invert selection|反选|反向选择)", value, re.IGNORECASE):
            operation = "selection_invert"
        elif re.search(r"(?:add select|add to selection|追加选择|再选择)", value, re.IGNORECASE):
            operation = "select_add"
        elif re.search(r"(?:取消选择|取消选中|取消标记|\bdeselect\b|\bunselect\b|\bunmark\b)", value, re.IGNORECASE):
            operation = "deselect"
        elif re.search(r"(?:(?:请)?选择|选中|标记|\bselect\b|\bmark\b)", value, re.IGNORECASE):
            operation = "select"
        elif re.search(r"(?:clear filter|reset filter|清除过滤|恢复显示)", value, re.IGNORECASE):
            operation = "filter_clear"
        elif re.search(r"(?:\bhide\b|\bexclude\b|隐藏|排除)", value, re.IGNORECASE):
            operation = "filter_exclude"
        elif re.search(r"(?:reset sort|恢复默认排序)", value, re.IGNORECASE):
            operation = "sort_reset"
        elif re.search(r"(?:\bsort\b|order by|排序|排列)", value, re.IGNORECASE):
            operation = "sort"
        elif re.search(r"(?:clear grouping|清除分组|取消分组)", value, re.IGNORECASE):
            operation = "group_clear"
        elif re.search(r"(?:group by|分组|按组显示)", value, re.IGNORECASE):
            operation = "group"
        elif re.search(r"(?:calculate statistics|statistics|calculate|count|统计|计算|计数)", value, re.IGNORECASE):
            operation = "stats"
        else:
            operation = "filter"

        recursive_pattern = r"(?:\brecursive\b|including subdirectories|including subfolders|递归|包含子目录|包括子目录|包括子文件夹|遞迴|包含子目錄|包括子目錄|包括子資料夾)"
        recursive_scope = bool(re.search(recursive_pattern, value, re.IGNORECASE))
        type_value = re.sub(recursive_pattern, "", value, flags=re.IGNORECASE)

        if re.search(r"(?:文件夹|目录|folders?|directories)", type_value, re.IGNORECASE):
            target_type = "directories"
        elif re.search(r"(?:文件|files?)", type_value, re.IGNORECASE):
            target_type = "files"
        else:
            target_type = "all"

        group_by = ""
        group_match = re.search(
            r"(?:/group\s+by\s+(date|type|ext)|按(?:日期|类型|扩展名)分组)",
            value,
            re.IGNORECASE,
        )
        if group_match:
            token = (group_match.group(1) or group_match.group(0)).lower()
            if "date" in token or "日期" in token:
                group_by = "date"
            elif "ext" in token or "扩展" in token:
                group_by = "ext"
            else:
                group_by = "type"
            value = value[:group_match.start()] + value[group_match.end():]

        conditions: list[str] = []
        matched: list[str] = []
        lowered = value.lower()

        if target_type == "files":
            conditions.append('kMDItemContentType != "public.folder"')
            matched.append("files")
        elif target_type == "directories":
            conditions.append('kMDItemContentType == "public.folder"')
            matched.append("directories")

        if re.search(r"(?:今天|\btoday\b|近\s*24\s*小时)", value, re.IGNORECASE):
            conditions.append("kMDItemContentModificationDate >= $time.today")
            matched.append("today")
        elif re.search(r"(?:昨天|\byesterday\b)", value, re.IGNORECASE):
            conditions.extend((
                "kMDItemContentModificationDate >= $time.yesterday",
                "kMDItemContentModificationDate < $time.today",
            ))
            matched.append("yesterday")
        else:
            recent = re.search(
                r"(?:近|过去|last\s+)(\d+)\s*(小时|天|hours?|days?)",
                value,
                re.IGNORECASE,
            )
            if recent:
                amount = int(recent.group(1))
                unit = recent.group(2).lower()
                seconds = amount * (3600 if unit in ("小时", "hour", "hours") else 86400)
                conditions.append(f"kMDItemContentModificationDate >= $time.now(-{seconds})")
                matched.append("recent")

        size_match = re.search(
            r"(?P<op>>=|<=|>|<|大于|超过|至少|小于|不到|至多|larger\s+than|smaller\s+than)"
            r"\s*(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>kb?|mb?|gb?|tb?)(?![a-z])",
            value,
            re.IGNORECASE,
        )
        if size_match:
            raw_op = size_match.group("op").lower()
            op_map = {
                "大于": ">", "超过": ">", "larger than": ">", "至少": ">=",
                "小于": "<", "不到": "<", "smaller than": "<", "至多": "<=",
            }
            op = op_map.get(raw_op, raw_op)
            multipliers = {
                "k": 1000, "kb": 1000, "m": 1_000_000, "mb": 1_000_000,
                "g": 1_000_000_000, "gb": 1_000_000_000,
                "t": 1_000_000_000_000, "tb": 1_000_000_000_000,
            }
            size = int(float(size_match.group("num")) * multipliers[size_match.group("unit").lower()])
            conditions.append(f"kMDItemFSSize {op} {size}")
            matched.append("size")
        elif re.search(r"(?:大文件|large\s+files?)", value, re.IGNORECASE):
            conditions.append("kMDItemFSSize > 100000000")
            matched.append("large-file")

        content_patterns = (
            r"(?:内容)?包含\s*[\"'“](.+?)[\"'”]",
            r"(?:contains?|content\s+(?:is|has))\s*[\"'](.+?)[\"']",
            r"内容(?:是|有)\s*[\"'“](.+?)[\"'”]",
        )
        for pattern in content_patterns:
            content_match = re.search(pattern, value, re.IGNORECASE)
            if content_match:
                conditions.append(
                    f"kMDItemTextContent == {_quoted('*' + content_match.group(1).strip() + '*')}cd"
                )
                matched.append("content")
                break

        for keywords, condition in _TYPE_CONDITIONS:
            if any(
                (keyword in value if any(ord(ch) > 127 for ch in keyword)
                 else re.search(rf"\b{re.escape(keyword)}\b", lowered))
                for keyword in keywords
            ):
                if condition not in conditions:
                    conditions.append(condition)
                    matched.append(keywords[0])

        ext_pattern = r"(?:\.|^|[^a-zA-Z0-9_])(" + "|".join(sorted(_EXTENSIONS, key=len, reverse=True)) + r")\s*(?:文件|files?)?\b"
        extension_match = re.search(ext_pattern, lowered)
        if extension_match:
            extension = "md" if extension_match.group(1) == "markdown" else extension_match.group(1)
            ext_condition = f"kMDItemFSName == {_quoted('*.' + extension)}cd"
            if ext_condition not in conditions:
                conditions.append(ext_condition)
                matched.append("extension")

        query = " && ".join(f"({condition})" for condition in conditions)
        return SemanticIntent(
            original_text=original,
            text=value.strip(),
            query=query,
            global_scope=global_scope,
            force_ai=force_ai,
            group_by=group_by,
            matched_terms=tuple(matched),
            operation=operation,
            target_type=target_type,
            recursive_scope=recursive_scope,
        )


@dataclass(frozen=True)
class AIProviderSettings:
    provider: str
    model: str
    api_key: str
    base_url: str
    timeout_seconds: int = 20

    @classmethod
    def from_config(cls, config: LlmConfig | Config | None = None) -> "AIProviderSettings":
        cfg = config or LlmConfig()
        provider = str(cfg.get("semantic_filter", "provider", default="gemini")).lower()
        env_name = f"ATBCMDER_{provider.upper()}_API_KEY"
        api_key = os.environ.get(env_name, "") or str(
            cfg.get("semantic_filter", f"{provider}_api_key", default="")
        )
        default_model, default_url = _AI_PROVIDER_DEFAULTS.get(
            provider, _AI_PROVIDER_DEFAULTS["gemini"]
        )
        return cls(
            provider=provider,
            model=str(cfg.get("semantic_filter", f"{provider}_model", default=default_model)),
            api_key=api_key,
            base_url=str(cfg.get("semantic_filter", f"{provider}_base_url", default=default_url)),
            timeout_seconds=int(cfg.get("semantic_filter", "ai_timeout_seconds", default=20)),
        )


class SemanticAIClient:
    def __init__(self, settings: AIProviderSettings) -> None:
        self.settings = settings

    def translate(self, text: str) -> str:
        if not self.settings.api_key:
            raise SemanticFilterError(
                safe_tr("No API key configured for %s", self.settings.provider.title())
            )
        prompt = self._prompt(text)
        if self.settings.provider == "gemini":
            response_text = self._call_gemini(prompt)
        else:
            response_text = self._call_openai_compatible(prompt)
        return self._extract_query(response_text)

    @staticmethod
    def _prompt(text: str) -> str:
        return (
            "Translate the user's file-search intent into one macOS Spotlight metadata query. "
            "Return JSON only as {\"query\":\"...\"}. Never include mdfind, -onlyin, shell syntax, "
            "paths, explanations, or markdown. Use kMDItemFSName, kMDItemTextContent, "
            "kMDItemFSSize, kMDItemContentModificationDate, kMDItemContentTypeTree and valid "
            "Spotlight $time values. Preserve literal user search terms. User intent: " + text
        )

    def _call_gemini(self, prompt: str) -> str:
        model = urllib.parse.quote(self.settings.model, safe="")
        url = f"{self.settings.base_url.rstrip('/')}/models/{model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        data = self._post_json(url, payload, {"x-goog-api-key": self.settings.api_key})
        try:
            return str(data["candidates"][0]["content"]["parts"][0]["text"])
        except (KeyError, IndexError, TypeError) as exc:
            raise SemanticFilterError(tr("Gemini returned an unexpected response")) from exc

    def _call_openai_compatible(self, prompt: str) -> str:
        base_url = self.settings.base_url.rstrip("/")
        url = (
            base_url
            if base_url.endswith("/chat/completions")
            else f"{base_url}/chat/completions"
        )
        payload = {
            "model": self.settings.model,
            "temperature": 0,
            "messages": [{"role": "user", "content": prompt}],
        }
        data = self._post_json(
            url,
            payload,
            {"Authorization": f"Bearer {self.settings.api_key}"},
        )
        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise SemanticFilterError(tr("AI provider returned an unexpected response")) from exc

    def _post_json(self, url: str, payload: dict[str, object], headers: dict[str, str]) -> dict[str, object]:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", **headers},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.timeout_seconds) as response:
                parsed = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", "")
            except (json.JSONDecodeError, AttributeError):
                detail = ""
            message = safe_tr("AI request failed with HTTP %s", exc.code)
            raise SemanticFilterError(f"{message}: {detail}" if detail else message) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            reason = exc.reason if hasattr(exc, "reason") else exc
            raise SemanticFilterError(safe_tr("AI request failed: %s", reason)) from exc
        except json.JSONDecodeError as exc:
            raise SemanticFilterError(tr("AI provider returned invalid JSON")) from exc
        if not isinstance(parsed, dict):
            raise SemanticFilterError(tr("AI provider returned an unexpected response"))
        return parsed

    @staticmethod
    def _extract_query(response_text: str) -> str:
        cleaned = response_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
        try:
            value = json.loads(cleaned)
            query = value.get("query", "") if isinstance(value, dict) else ""
        except json.JSONDecodeError:
            query = ""
        if not isinstance(query, str) or not query.strip():
            raise SemanticFilterError(tr("AI response did not contain a Spotlight query"))
        query = query.strip()
        if len(query) > 4096 or "\0" in query or "\n" in query:
            raise SemanticFilterError(tr("AI returned an invalid Spotlight query"))
        if re.search(r"(?:^|\s)(?:mdfind|-onlyin)(?:\s|$)", query, re.IGNORECASE):
            raise SemanticFilterError(tr("AI returned a command instead of a Spotlight query"))
        return query


class MDFindRunner:
    def __init__(self, executable: str = "mdfind", platform_name: str | None = None) -> None:
        self.executable = executable
        self.platform_name = platform_name or sys.platform

    def search(
        self,
        query: str,
        scope: str | None,
        *,
        timeout_seconds: int = 30,
        max_results: int = 5000,
        cancelled: Callable[[], bool] | None = None,
    ) -> list[str]:
        if self.platform_name != "darwin":
            raise SemanticFilterError(tr("Semantic Filter requires macOS Spotlight (mdfind)"))
        args = [self.executable]
        if scope:
            from ..utils.path_utils import expand_user
            scope_path = str(Path(expand_user(scope)).resolve())
            if not os.path.isdir(scope_path):
                raise SemanticFilterError(
                    safe_tr("Search scope is not a directory: %s", scope)
                )
            args.extend(("-onlyin", scope_path))
        args.append(query)
        try:
            process = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except (FileNotFoundError, OSError) as exc:
            raise SemanticFilterError(tr("mdfind is not available on this Mac")) from exc

        # Stream stdout on a helper thread so a huge result set is never buffered
        # whole; the subprocess is stopped as soon as max_results paths arrive.
        results: list[str] = []
        seen: set[str] = set()
        limit_hit = threading.Event()
        reader_done = threading.Event()

        def _collect(lines) -> None:
            for raw_path in lines:
                path = raw_path.strip()
                if path and os.path.isabs(path) and path not in seen:
                    seen.add(path)
                    results.append(path)
                    if max_results > 0 and len(results) >= max_results:
                        limit_hit.set()
                        return

        def _reader() -> None:
            try:
                if process.stdout is not None:
                    _collect(process.stdout)
            except (OSError, ValueError):
                pass  # pipe closed underneath us by kill()
            finally:
                reader_done.set()

        reader = threading.Thread(target=_reader, name="mdfind-reader", daemon=True)
        reader.start()

        def _stop() -> None:
            process.kill()
            reader.join(timeout=1.0)  # kill() closes the pipe, so the reader exits
            process.communicate()

        deadline = time.monotonic() + timeout_seconds
        while True:
            if cancelled and cancelled():
                _stop()
                raise SemanticFilterError(tr("Search cancelled"))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _stop()
                raise SemanticFilterError(tr("mdfind timed out"))
            if reader_done.wait(min(0.1, remaining)):
                break

        if limit_hit.is_set():
            _stop()
            return results

        try:
            stdout, stderr = process.communicate(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            _stop()
            raise SemanticFilterError(tr("mdfind timed out")) from None
        if process.returncode != 0:
            raise SemanticFilterError(
                (stderr or "").strip() or safe_tr("mdfind exited with code %d", process.returncode)
            )
        if stdout:  # normally empty: the reader drained the pipe
            _collect(stdout.splitlines())
        return results


def fallback_text_query(text: str) -> str:
    term = text.strip().strip("\"'“”")
    if not term:
        raise SemanticFilterError(tr("Enter a file-search description"))
    wildcard = _quoted(f"*{term}*")
    return f"(kMDItemFSName == {wildcard}cd) || (kMDItemTextContent == {wildcard}cd)"


class SemanticSearchWorker(QThread):
    search_completed = Signal(object)
    search_failed = Signal(str)

    def __init__(
        self,
        text: str,
        scope: str,
        config: Config | None = None,
        parent: QObject | None = None,
        *,
        parser: RuleBasedSemanticParser | None = None,
        runner: MDFindRunner | None = None,
        ai_client: SemanticAIClient | None = None,
    ) -> None:
        super().__init__(parent)
        self.text = text
        self.scope = scope
        self.config = config or Config()
        self.parser = parser or RuleBasedSemanticParser()
        self.runner = runner or MDFindRunner()
        self.ai_client = ai_client

    def run(self) -> None:
        try:
            intent = self.parser.parse(self.text)
            query = intent.query
            used_ai = False
            llm_cfg = LlmConfig()
            ai_enabled = bool(llm_cfg.get("ai_enabled", default=True))
            if intent.force_ai:
                if not ai_enabled:
                    raise SemanticFilterError(tr("AI assistance is disabled in Semantic Filter settings"))
                client = self.ai_client or SemanticAIClient(
                    AIProviderSettings.from_config(llm_cfg)
                )
                query = client.translate(intent.text)
                used_ai = True
            elif not query:
                settings = AIProviderSettings.from_config(llm_cfg)
                if ai_enabled and settings.api_key and len(intent.text.split()) > 1:
                    client = self.ai_client or SemanticAIClient(settings)
                    query = client.translate(intent.text)
                    used_ai = True
                else:
                    query = fallback_text_query(intent.text)

            paths = self.runner.search(
                query,
                None if intent.global_scope else self.scope,
                timeout_seconds=int(
                    self.config.get("semantic_filter", "mdfind_timeout_seconds", default=30)
                ),
                max_results=int(self.config.get("semantic_filter", "max_results", default=5000)),
                cancelled=self.isInterruptionRequested,
            )
            if not self.isInterruptionRequested():
                self.search_completed.emit(
                    SemanticSearchResult(intent, query, tuple(paths), used_ai)
                )
        except SemanticFilterError as exc:
            if not self.isInterruptionRequested():
                self.search_failed.emit(str(exc))
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.search_failed.emit(safe_tr("Semantic filter failed: %s", exc))
