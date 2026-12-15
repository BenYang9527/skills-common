#!/usr/bin/env python3
"""检查 Markdown 表格、本地图片和指定流程图；可选使用 mmdc 解析 Mermaid。"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit

FENCE = re.compile(r'^\s{0,3}(`{3,}|~{3,})\s*([^\s`]*)?.*$')
HEADING = re.compile(r'^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$')
IMAGE = re.compile(r'!\[[^\]]*\]\(\s*(<[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)')
IMAGE_REFERENCE = re.compile(r'!\[([^\]]+)\](?:\[([^\]]*)\])?(?!\()')
REFERENCE = re.compile(r'^\s{0,3}\[([^\]]+)\]:\s*(<[^>]+>|\S+)')
SEPARATOR = re.compile(r'^:?-+:?$')


def visible_text(line: str, in_comment: bool, keep_code: bool = False) -> tuple[str, bool]:
    """排除 HTML 注释及行内代码；多行 HTML 注释跨行保留状态。"""
    result = []
    i = 0
    while i < len(line):
        if in_comment:
            end = line.find('-->', i)
            if end < 0:
                return ''.join(result), True
            i, in_comment = end + 3, False
        elif line.startswith('<!--', i):
            i, in_comment = i + 4, True
        elif line[i] == '`':
            end = i
            while end < len(line) and line[end] == '`':
                end += 1
            ticks = line[i:end]
            closing = line.find(ticks, end)
            if closing < 0:
                result.append(ticks)
                i = end
            else:
                result.append(line[i:closing + len(ticks)] if keep_code else ' ')
                i = closing + len(ticks)
        elif line[i] == '\\' and i + 1 < len(line):
            result.append(line[i:i + 2] if keep_code else ' ')
            i += 2
        else:
            result.append(line[i])
            i += 1
    return ''.join(result), in_comment


def normalized_label(label: str) -> str:
    return ' '.join(label.split()).casefold()


def check_image(path: Path, no: int, target: str, errors: list[str]) -> None:
    target = target.strip('<>')
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return
    img = Path(unquote(parsed.path))
    if not img.is_absolute():
        img = path.parent / img
    if not img.is_file():
        errors.append(f'{no}: 本地图片不存在: {target}')


def cells(line: str) -> list[str]:
    """按未转义、非行内代码内的管道符划分 GFM 表格行。"""
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    parts, buf = [], []
    code_ticks, i = 0, 0
    while i < len(s):
        char = s[i]
        if char == '\\' and i + 1 < len(s):
            buf.extend((char, s[i + 1]))
            i += 2
            continue
        if char == '`':
            j = i
            while j < len(s) and s[j] == '`':
                j += 1
            count = j - i
            if not code_ticks:
                code_ticks = count
            elif count == code_ticks:
                code_ticks = 0
            buf.append(s[i:j])
            i = j
            continue
        if char == '|' and not code_ticks:
            parts.append(''.join(buf).strip())
            buf = []
        else:
            buf.append(char)
        i += 1
    parts.append(''.join(buf).strip())
    return parts


def is_sequence(body: str) -> bool:
    """忽略 Mermaid 配置前言和注释，识别时序图。"""
    body = re.sub(r'(?s)^\s*---\s*\n.*?\n---\s*\n', '', body, count=1)
    body = re.sub(r'(?s)%%\{.*?\}%%', '', body)
    return bool(re.match(r'^(?:\s*%%[^\n]*\n)*\s*sequenceDiagram\b', body))


def check_sequence_numbers(svg: Path) -> str | None:
    """按 mmdc 输出的消息箭头计数，换行不另算一步。"""
    try:
        tree = ET.parse(svg)
    except (ET.ParseError, OSError) as exc:
        return f'无法读取时序图序号: {exc}'
    # mmdc 按每条消息的文字、箭头、自动编号排列。只看首行，避免把换行说明算成下一步。
    labels: list[str] = []
    automatic: list[str] = []
    first_line = ''
    for node in tree.iter():
        classes = node.get('class', '').split()
        if any(c.startswith('messageLine') for c in classes):
            labels.append(first_line)
            first_line = ''
        elif node.tag.endswith('}text'):
            if 'sequenceNumber' in classes:
                automatic.append(''.join(node.itertext()).strip())
            elif 'messageText' in classes and not first_line:
                first_line = ''.join(node.itertext()).strip()
    if not labels:
        return '无法识别时序图消息，需核对渲染结果和序号'

    prefix = re.compile(r'^(\d+[A-Z]?(?:[.-]\d+)*)(?=\s|[.、：:])')
    manual = [match[1] if (match := prefix.match(label)) else '' for label in labels]
    if automatic:
        if len(automatic) != len(labels) or len(set(automatic)) != len(labels):
            return '自动序号缺失或重复，请检查 autonumber 是否覆盖所有消息'
        # 正文可能以 200 OK 等数值开头，只在首项与对应自动序号相同时判为重复。
        if any(a == m for a, m in zip(automatic, manual)):
            return '时序图同时出现自动和手写序号，请只保留一种'
    else:
        if not all(manual) or len(set(manual)) != len(labels):
            return '消息序号缺失或重复，建议在首条消息前使用 autonumber'
        if all(n.isdigit() for n in manual) and manual != [str(i) for i in range(1, len(labels) + 1)]:
            return '普通数字序号应从 1 开始连续递增'
    return None


def check(path: Path, required_headings: list[str], required_sequences: list[str],
          mermaid_cli: str | None, require_mermaid_parse: bool,
          require_numbered_sequences: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    notes: list[str] = []
    lines = path.read_text(encoding='utf-8').splitlines()
    plain: list[tuple[int, str]] = []
    headings: list[tuple[int, int, str]] = []
    diagrams: list[tuple[int, str]] = []
    image_references: list[tuple[int, str, bool]] = []
    definitions: dict[str, str] = {}
    fence = None
    in_comment = False
    fence_line = 0
    fence_kind = ''
    body: list[str] = []
    for no, line in enumerate(lines, 1):
        if fence:
            if re.match(r'^\s{0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*$', line):
                if fence_kind == 'mermaid':
                    diagrams.append((fence_line, '\n'.join(body)))
                fence = None
            elif fence_kind == 'mermaid':
                body.append(line)
            continue
        match = FENCE.match(line) if not in_comment else None
        if match:
            fence, fence_kind, fence_line, body = match.group(1), match.group(2) or '', no, []
            continue
        plain_line, _ = visible_text(line, in_comment, keep_code=True)
        visible, in_comment = visible_text(line, in_comment)
        plain.append((no, plain_line))
        match = HEADING.match(visible)
        if match:
            headings.append((no, len(match.group(1)), match.group(2)))
        definition = REFERENCE.match(visible)
        if definition:
            definitions.setdefault(normalized_label(definition.group(1)), definition.group(2))
        for match in IMAGE.finditer(visible):
            check_image(path, no, match.group(1), errors)
        for match in IMAGE_REFERENCE.finditer(visible):
            label, explicit = match.group(2), match.group(2) is not None
            image_references.append((no, normalized_label(label or match.group(1)), explicit))
    for no, label, explicit in image_references:
        if label in definitions:
            check_image(path, no, definitions[label], errors)
        elif explicit:
            errors.append(f'{no}: 引用式图片未找到定义: [{label}]')
    if fence:
        errors.append(f'{fence_line}: 代码围栏未闭合')

    # GFM 管道表：只有识别到表头 + 分隔行后才检查连续数据行。
    i = 0
    while i + 1 < len(plain):
        no, header = plain[i]
        sep_no, separator = plain[i + 1]
        if sep_no != no + 1 or '|' not in header or '|' not in separator:
            i += 1
            continue
        sep = cells(separator)
        if not sep or not all(SEPARATOR.fullmatch(c) for c in sep):
            i += 1
            continue
        width = len(cells(header))
        if len(sep) != width:
            errors.append(f'{sep_no}: 表头 {width} 列，分隔行 {len(sep)} 列')
        j = i + 2
        while j < len(plain) and plain[j][0] == plain[j - 1][0] + 1 and '|' in plain[j][1] and plain[j][1].strip():
            row_no, row = plain[j]
            row_width = len(cells(row))
            if row_width != width:
                errors.append(f'{row_no}: 表头 {width} 列，该行 {row_width} 列')
            j += 1
        i = j

    for required, sequence_only in [(name, False) for name in required_headings] + [(name, True) for name in required_sequences]:
        matches = [(i, item) for i, item in enumerate(headings) if item[2] == required]
        if len(matches) != 1:
            errors.append(f'指定章节 {required!r} 出现 {len(matches)} 次，应恰好一次')
            continue
        i, (start, depth, _) = matches[0]
        end = next((line for line, level, _ in headings[i + 1:] if level <= depth), len(lines) + 1)
        found = [body for line, body in diagrams if start < line < end]
        if sequence_only:
            found = [body for body in found if is_sequence(body)]
        if not found:
            kind = 'Mermaid 时序图' if sequence_only else 'Mermaid 图'
            errors.append(f'{start}: 指定章节 {required!r} 缺少 {kind}')

    cli = shutil.which(mermaid_cli) if mermaid_cli else shutil.which('mmdc')
    if mermaid_cli and not cli:
        errors.append(f'找不到 Mermaid 解析器: {mermaid_cli}')
    if diagrams and not cli:
        note = '未执行 Mermaid 语法解析：未找到 mmdc；可用 --mermaid-cli 指定路径'
        need_numbers = require_numbered_sequences and any(is_sequence(body) for _, body in diagrams)
        (errors if require_mermaid_parse or need_numbers else notes).append(note)
    if cli:
        for line, diagram in diagrams:
            with tempfile.TemporaryDirectory(prefix='td-doc-mermaid-') as tmp:
                inp, out = Path(tmp) / 'diagram.mmd', Path(tmp) / 'diagram.svg'
                inp.write_text(diagram + '\n', encoding='utf-8')
                try:
                    result = subprocess.run([cli, '-i', str(inp), '-o', str(out)], capture_output=True, text=True, timeout=60)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    errors.append(f'{line}: Mermaid 解析器运行失败: {exc}')
                    continue
                if result.returncode:
                    detail = (result.stderr or result.stdout).strip()
                    errors.append(f'{line}: Mermaid 解析失败: {detail[:1500]}')
                elif require_numbered_sequences and is_sequence(diagram):
                    problem = check_sequence_numbers(out)
                    if problem:
                        errors.append(f'{line}: {problem}')
    return errors, notes


def main() -> int:
    parser = argparse.ArgumentParser(description='检查文档结构；不能判断事实、图意或图片视觉质量')
    parser.add_argument('document', type=Path)
    parser.add_argument('--require-diagram', action='append', default=[], metavar='标题', help='指定必须含 Mermaid 图的标题，可重复')
    parser.add_argument('--require-sequence', action='append', default=[], metavar='标题', help='指定必须含 Mermaid 时序图的标题，可重复')
    parser.add_argument('--mermaid-cli', metavar='路径', help='Mermaid CLI（mmdc）路径；不指定时查找 PATH')
    parser.add_argument('--require-mermaid-parse', action='store_true', help='存在 Mermaid 图时要求实际运行 mmdc')
    parser.add_argument('--require-numbered-sequences', action='store_true',
                        help='用 mmdc 检查每张 Mermaid 时序图是否有消息序号')
    args = parser.parse_args()
    try:
        errors, notes = check(args.document, args.require_diagram, args.require_sequence, args.mermaid_cli, args.require_mermaid_parse,
                              args.require_numbered_sequences)
    except OSError as exc:
        print(f'无法读取文档: {exc}', file=sys.stderr)
        return 2
    for item in notes:
        print(f'提示: {item}')
    for item in errors:
        print(f'错误: {item}', file=sys.stderr)
    if not errors:
        print('结构检查通过；事实、图意和图片视觉质量仍需审阅')
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
