"""supagent 配置：模型通道管理（完全自定义，OpenAI 兼容）"""
import json
import os
from pathlib import Path


def home_dir() -> Path:
    return Path(os.environ.get("HOME", "/home/user"))


CONF_DIR = home_dir() / ".supagent"
MODELS_PATH = CONF_DIR / "models.json"
WB_MODELS_PATH = home_dir() / ".workbuddy" / "models.json"
SESSIONS_DIR = CONF_DIR / "sessions"

_KEEP = ("id", "name", "url", "apiKey", "maxInputTokens", "maxOutputTokens",
         "supportsToolCall", "supportsImages", "headers", "temperature")


def load_models() -> list:
    if not MODELS_PATH.exists():
        return []
    try:
        data = json.loads(MODELS_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        raise SystemExit(f"模型配置解析失败 {MODELS_PATH}: {e}")
    if isinstance(data, dict):
        data = data.get("models", [])
    out = []
    for m in data:
        if not m.get("id") or not m.get("url"):
            continue
        cfg = {k: m[k] for k in _KEEP if k in m}
        cfg.setdefault("name", cfg["id"])
        cfg.setdefault("maxInputTokens", 131072)
        cfg.setdefault("maxOutputTokens", 32768)
        cfg.setdefault("supportsToolCall", True)
        out.append(cfg)
    return out


def import_from_workbuddy() -> tuple:
    """从 ~/.workbuddy/models.json 一键导入既有通道（密钥只在该文件间流转，不进代码）。"""
    if not WB_MODELS_PATH.exists():
        raise SystemExit(f"未找到源配置: {WB_MODELS_PATH}")
    data = json.loads(WB_MODELS_PATH.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("models", [])
    models = []
    for m in data:
        if not m.get("id") or not m.get("url"):
            continue
        cfg = {k: m[k] for k in _KEEP if k in m}
        cfg.setdefault("name", cfg["id"])
        cfg.setdefault("maxInputTokens", 131072)
        cfg.setdefault("maxOutputTokens", 32768)
        cfg.setdefault("supportsToolCall", True)
        models.append(cfg)
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_PATH.write_text(json.dumps(models, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(MODELS_PATH, 0o600)
    return len(models), MODELS_PATH


def pick_model(models: list, query: str = None) -> dict:
    if not models:
        raise SystemExit(
            "没有可用模型通道。supagent 不内置任何模型/密钥，请自行配置：\n"
            f"  1. 复制仓库里的 models.example.json 为 {MODELS_PATH}\n"
            "  2. 填入任意 OpenAI 兼容端点（id/url/apiKey 必填，支持 function calling 的模型体验最佳）\n"
            "  3. chmod 600 ~/.supagent/models.json 保护密钥\n"
            "  4. supagent --list-models 确认")
    if not query:
        return models[0]
    q = query.strip().lower()
    for m in models:
        if m["id"].lower() == q or m["name"].lower() == q:
            return m
    for m in models:
        if q in m["name"].lower() or q in m["id"].lower():
            return m
    raise SystemExit(f"未找到匹配的模型通道: {query}\n用 --list-models 查看全部")


def list_model_lines(models: list) -> list:
    lines = []
    for i, m in enumerate(models, 1):
        tc = "FC" if m.get("supportsToolCall") else "TXT"
        lines.append(f"{i:2d}. {m['name']}  [{tc}]  {m['id']}  <- {m['url']}")
    return lines
