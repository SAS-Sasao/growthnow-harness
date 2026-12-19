#!/usr/bin/env python3
"""H5（PostToolUse: Edit|Write|MultiEdit）— 書いた YAML・Gherkin が読めるかを確かめる（止めない。結果を伝える）。"""
from _common import context, read_input, rel, root

inp = read_input()
base = root(inp)
path = (inp.get("tool_input") or {}).get("file_path", "")
r = rel(path, base) if path else None
if not r:
    raise SystemExit(0)
problem = ""
try:
    text = (base / r).read_text(encoding="utf-8")
except Exception:
    raise SystemExit(0)
if r.endswith((".yaml", ".yml")):
    try:
        import yaml
        yaml.safe_load(text)
    except ImportError:
        pass
    except Exception as e:
        problem = f"{r} の YAML が読めない: {str(e).splitlines()[0]}"
elif r.endswith(".feature"):
    if not text.lstrip().startswith("# language: ja"):
        problem = f"{r} の先頭に `# language: ja` が無い"
    else:
        try:
            from gherkin.parser import Parser
            from gherkin.token_scanner import TokenScanner
            Parser().parse(TokenScanner(text))
        except ImportError:
            pass
        except Exception as e:
            problem = f"{r} の Gherkin の構文: {' / '.join(l.strip() for l in str(e).splitlines() if l.strip())[:300]}"
if problem:
    context("PostToolUse", problem + "（hooks H5）。直してから次へ進む")
