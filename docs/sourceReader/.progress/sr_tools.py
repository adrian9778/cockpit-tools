#!/usr/bin/env python3
"""sr_tools.py — 源码文档库检索/校验工具(source-doc-4layer / refresh 规范)。

子命令:
  offset FILE SYM        输出符号定义行号(+0 行),供计算「符号+偏移」引用。
  verify DOC...          校验文档内文件路径引用,分四档报告失效。
  locate SYM...          全库定位符号定义(两遍扫描:生产树优先,tests/scripts 兜底)。
  outline FILE [--top N] 输出文件符号骨架。
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
EXTS = {'.rs', '.ts', '.tsx', '.js', '.cjs', '.py', '.go', '.css', '.json', '.toml'}
SKIP_DIRS = {'target', 'node_modules', '.git', 'dist', 'vendor', '.progress', 'build'}
# 限定扫描范围:生产树 + 少量根级文件
SCAN_ROOTS = ['src-tauri/src', 'crates', 'src', 'scripts', 'tests', 'docs', '.github']

DEF_PATTERNS = {
    '.rs': re.compile(r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?(?:fn|struct|enum|trait|mod|type|const|static)\s+(\w+)'),
    '.ts': re.compile(r'^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|interface|type|enum)\s+(\w+)'),
    '.tsx': re.compile(r'^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|interface|type|enum)\s+(\w+)'),
    '.js': re.compile(r'^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let)\s+(\w+)'),
    '.cjs': re.compile(r'^\s*(?:async\s+)?function\*?\s+(\w+)|^\s*const\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)\s*=>|function)'),
    '.py': re.compile(r'^\s*(?:async\s+def|def|class)\s+(\w+)'),
    '.go': re.compile(r'^func\s+(?:\([^)]*\)\s*)?(\w+)'),
}


def iter_repo_files():
    for root in SCAN_ROOTS:
        base = REPO / root
        if not base.exists():
            continue
        for p in base.rglob('*'):
            if not p.is_file() or p.suffix not in EXTS:
                continue
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            yield p


def resolve_multi_base(ref, doc_path=None):
    """多基址解析:仓库根、文档所在目录链、CWD 依次尝试。返回真实 Path 或 None。"""
    cands = []
    if ref.startswith(('docs/', 'src-tauri/', 'crates/', 'src/', 'scripts/', 'tests/', 'sidecars/', '.github/')):
        cands.append(REPO / ref)
    cands.append(REPO / ref)
    if doc_path:
        d = doc_path.parent
        for _ in range(4):
            cands.append(d / ref)
            d = d.parent
    for c in cands:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    # 通配/说明性形态:精确匹配不到时按后缀+basename 全库找
    hits = [p for p in iter_repo_files() if p.name == Path(ref).name]
    if len(hits) == 1:
        return hits[0]
    return None


def find_def_lines(path):
    """返回 {symbol: [line_no,...]},line_no 从 1 起。"""
    pat = DEF_PATTERNS.get(path.suffix)
    out = {}
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return out
    for i, line in enumerate(text.splitlines(), 1):
        m = pat.match(line) if pat else None
        if m:
            sym = m.group(1)
            out.setdefault(sym, []).append(i)
    return out


def cmd_offset(args):
    if len(args) < 2:
        print('usage: offset FILE SYM [SYM...]'); return 2
    ref, syms = args[0], args[1:]
    p = resolve_multi_base(ref)
    if not p:
        print(f'✗ 无法解析文件: {ref}'); return 1
    defs = find_def_lines(p)
    for s in syms:
        if s in defs:
            for ln in defs[s]:
                print(f'{p.relative_to(REPO)} · {s} +0 → 行 {ln}')
        else:
            print(f'✗ {p.relative_to(REPO)} 中未找到符号 {s}')
            return 1
    return 0


# verify:抽取 markdown 里的仓库路径引用并判失效
REF_RE = re.compile(r'`([A-Za-z0-9_][A-Za-z0-9_./@-]*(?:\.rs|\.tsx|\.ts|\.cjs|\.js|\.py|\.go|\.css|\.json|\.toml|\.sh|\.cjs))`')
NEG = re.compile(r'不存在|已删除|已移除|不存在于|不存在。|废弃|不再|示意|示例|占位|假名|非仓库|运行期配置|模板写法|通配|模式模板')

def cmd_verify(args):
    if not args:
        print('usage: verify DOC...'); return 2
    bad, explanatory, total = [], [], 0
    for doc in args:
        dp = Path(doc)
        if not dp.is_absolute():
            dp = REPO / dp
        if not dp.is_file():
            print(f'✗ 文档不存在: {doc}'); bad.append((doc, '(文档自身)')); continue
        text = dp.read_text(encoding='utf-8', errors='replace')
        for i, line in enumerate(text.splitlines(), 1):
            for m in REF_RE.finditer(line):
                ref = m.group(1); total += 1
                if NEG.search(line):
                    explanatory.append((doc, i, ref)); continue
                if resolve_multi_base(ref, dp) is None:
                    bad.append((doc, i, ref))
    print(f'引用总数: {total}')
    print(f'✗ 疑似失效: {len(bad)}')
    for item in bad:
        print('  ✗ %s:%s → %s' % item)
    print(f'· 说明性引用(同行含否定/示例词): {len(explanatory)}')
    return 0 if not bad else 1


def cmd_locate(args):
    """两遍扫描:第一遍生产树(src-tauri/src、crates、src),第二遍 tests/scripts。"""
    if not args:
        print('usage: locate SYM...'); return 2
    prod, tests = [], []
    for p in iter_repo_files():
        rel = str(p.relative_to(REPO))
        if rel.startswith(('tests/', 'scripts/')):
            tests.append(p)
        else:
            prod.append(p)
    for sym in args:
        found = []
        for scope, label in ((prod, ''), (tests, '  [tests/scripts]')):
            for p in scope:
                defs = find_def_lines(p)
                if sym in defs:
                    for ln in defs[sym]:
                        found.append(f'{p.relative_to(REPO)}:{ln}  ({sym} +0){label}')
            if found and not label:
                break  # 生产树已命中,不进 tests 兜底
        if found:
            for f in found[:8]:
                print(f)
        else:
            print(f'✗ 未找到: {sym}')
    return 0


def cmd_outline(args):
    top = 200
    if '--top' in args:
        i = args.index('--top'); top = int(args[i + 1]); args = args[:i] + args[i + 2:]
    if not args:
        print('usage: outline FILE [--top N]'); return 2
    p = resolve_multi_base(args[0])
    if not p:
        print(f'✗ 无法解析: {args[0]}'); return 1
    defs = find_def_lines(p)
    print(f'# {p.relative_to(REPO)} 符号骨架(top {top})')
    for sym, lns in sorted(defs.items(), key=lambda kv: kv[1][0])[:top]:
        print(f'  +{lns[0]}  {sym}')
    return 0


def main():
    cmds = {'offset': cmd_offset, 'verify': cmd_verify, 'locate': cmd_locate, 'outline': cmd_outline}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        print(__doc__); return 2
    return cmds[sys.argv[1]](sys.argv[2:]) or 0


if __name__ == '__main__':
    sys.exit(main())
