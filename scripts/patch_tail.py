#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""方案 B（兜底）：update_node.py 末尾调用一次，对已生成的 HTML 原地注入。

用法（在 update_node.py 生成 vixfutures.html 之后加）：
    import sys
    sys.path.insert(0, r'D:\\Github\\VixFutures\\scripts')
    from patch_tail import apply
    apply()          # 自动搜索 vixfutures.html
    # 或 apply(r'D:\\xxx\\vixfutures.html') 指定输出路径

设计原则：
- 幂等：已注入则原样返回，每天重复执行不会重复插入徽章。
- 静默失败：注入失败只写日志，不影响 update_node.py 主流程与退出码。
- 零依赖：只用标准库，Python 3.8+。
"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    from inject_borameter import inject_borameter
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from inject_borameter import inject_borameter


def find_output(explicit: str | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    roots = [Path(r"D:\Github\VixFutures"), Path(__file__).resolve().parent.parent]
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for p in root.rglob("vixfutures.html"):
            if p not in seen:
                seen.add(p)
                return p
    return None


def apply(output_html: str | None = None) -> bool:
    try:
        path = find_output(output_html)
        if path is None:
            print("[borameter] vixfutures.html not found; skip")
            return False
        html = path.read_text(encoding="utf-8")
        out = inject_borameter(html)
        if out != html:
            path.write_text(out, encoding="utf-8")
            print(f"[borameter] injected -> {path}")
        else:
            print(f"[borameter] already injected -> {path}")
        return True
    except Exception as exc:
        print(f"[borameter] inject failed (main flow unaffected): {exc}")
        return False


if __name__ == "__main__":
    apply(sys.argv[1] if len(sys.argv) > 1 else None)
