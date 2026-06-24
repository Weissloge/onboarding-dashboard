#!/usr/bin/env python3
"""列出资讯源按关注领域分组；生成 docs/INTEL_SOURCES_REGISTRY.md。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import intel_focus_areas  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="资讯源 · 领域清单")
    p.add_argument("--list-areas", action="store_true", help="列出所有领域 id 与中文名")
    p.add_argument("--area", metavar="ID", help="只输出某一领域下的源")
    p.add_argument("--json", action="store_true", help="JSON 输出（供脚本/Agent 检索）")
    p.add_argument(
        "--write",
        nargs="?",
        const=str(ROOT / "docs" / "INTEL_SOURCES_REGISTRY.md"),
        metavar="PATH",
        help="写入 Markdown 清单（默认 docs/INTEL_SOURCES_REGISTRY.md）",
    )
    p.add_argument("--validate", action="store_true", help="校验 catalog 与 focus_areas 是否同步")
    args = p.parse_args()

    if args.validate:
        errs = intel_focus_areas.validate_mapping()
        if errs:
            for e in errs:
                print(e, file=sys.stderr)
            return 1
        print("OK: catalog 与 focus_areas 一致")
        return 0

    if args.write:
        path = Path(args.write)
        path.write_text(intel_focus_areas.registry_markdown(), encoding="utf-8")
        print(f"Wrote {path}")
        return 0

    if args.list_areas:
        if args.json:
            print(json.dumps(intel_focus_areas.FOCUS_AREA_META, ensure_ascii=False, indent=2))
        else:
            for aid, meta in intel_focus_areas.FOCUS_AREA_META.items():
                n = len(intel_focus_areas.sources_for_area(aid))
                print(f"{aid}\t{meta['label']}\t({n} 源)")
        return 0

    if args.area:
        if args.area not in intel_focus_areas.FOCUS_AREA_META:
            print(f"未知领域: {args.area}", file=sys.stderr)
            print("可用:", ", ".join(intel_focus_areas.list_focus_area_ids()), file=sys.stderr)
            return 2
        summary = intel_focus_areas.registry_summary()
        block = summary["focus_areas"][args.area]
        if args.json:
            print(json.dumps(block, ensure_ascii=False, indent=2))
        else:
            print(f"# {block['label']} ({args.area})")
            print(block["description"])
            print()
            for s in block["sources"]:
                print(f"  {s['id']}\t{s['name']}\t{s['source_type']}\t{s.get('homepage') or ''}")
        return 0

    # 默认：打印全文 markdown 到 stdout
    print(intel_focus_areas.registry_markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
