"""黑盒验证文档检查的可观察行为。"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'check_document.py'


class CheckDocumentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'diagram.png').write_bytes(b'fixture')

    def run_check(self, content, *args):
        doc = self.root / 'doc.md'
        doc.write_text(content, encoding='utf-8')
        return subprocess.run([sys.executable, str(SCRIPT), str(doc), *args], text=True, capture_output=True)

    def test_valid_table_image_and_diagram(self):
        result = self.run_check('''# 主要流程
| 接口 | 请求 | 响应 |
| --- | --- | --- |
| Call | `A | B` | ok \\| yes |
![图片](diagram.png)
## 免审批
```mermaid
sequenceDiagram
 A->>B: call
```
''', '--require-diagram', '主要流程')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('图片视觉质量仍需审阅', result.stdout)

    def test_table_with_wrong_columns_fails(self):
        result = self.run_check('| 接口 | 请求 | 响应 |\n| --- | --- | --- |\n| A | B |\n')
        self.assertEqual(result.returncode, 1)
        self.assertIn('该行 2 列', result.stderr)

    def test_missing_local_image_fails_and_remote_skips(self):
        result = self.run_check('![本地](missing.png)\n![远程](https://example.com/p.png)\n')
        self.assertEqual(result.returncode, 1)
        self.assertIn('missing.png', result.stderr)
        self.assertNotIn('example.com', result.stderr)

    def test_diagram_belongs_to_requested_heading(self):
        result = self.run_check('''## 甲流程
只有说明
## 乙流程
```mermaid
sequenceDiagram
 A->>B: call
```
''', '--require-diagram', '甲流程')
        self.assertEqual(result.returncode, 1)
        self.assertIn('缺少 Mermaid 图', result.stderr)

    def test_state_diagram_does_not_satisfy_sequence_requirement(self):
        result = self.run_check('## 流程\n```mermaid\nstateDiagram-v2\n A --> B\n```\n', '--require-sequence', '流程')
        self.assertEqual(result.returncode, 1)
        self.assertIn('缺少 Mermaid 时序图', result.stderr)

    def test_images_in_inline_code_and_html_comments_are_ignored(self):
        result = self.run_check("`![示例](missing-code.png)`\n<!-- ![示例](missing-comment.png) -->\n<!--\n![示例](missing-multiline.png)\n-->\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_tables_inside_html_comments_are_ignored(self):
        result = self.run_check("<!--\n| a | b |\n| - | - |\n| x | y | z |\n-->\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reference_images_check_targets(self):
        result = self.run_check("![图][schema]\n\n[schema]: missing-image.png\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn('missing-image.png', result.stderr)
        undefined = self.run_check("![图][no-definition]\n")
        self.assertEqual(undefined.returncode, 1)
        self.assertIn('引用式图片未找到定义', undefined.stderr)
        valid = self.run_check("![图][schema]\n![图][]\n![logo]\n\n[schema]: diagram.png\n[图]: diagram.png\n[logo]: diagram.png\n")
        self.assertEqual(valid.returncode, 0, valid.stderr)

    def test_short_table_separator_still_checks_column_count(self):
        result = self.run_check("| 接口 | 请求 | 响应 |\n| - | - | - |\n| A | B |\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn('该行 2 列', result.stderr)

    def test_sequence_diagram_allows_leading_comment(self):
        result = self.run_check("## 流程\n```mermaid\n%% 描述\n\nsequenceDiagram\n A->>B: call\n```\n", '--require-sequence', '流程')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_number_check_does_not_require_cli_for_other_diagrams(self):
        result = self.run_check('```mermaid\nstateDiagram-v2\n [*] --> ok\n```\n',
                                '--require-numbered-sequences')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_number_check_fails_closed_without_cli(self):
        doc = self.root / 'doc.md'
        doc.write_text('```mermaid\nsequenceDiagram\n autonumber\n A->>B: 发送\n```\n', encoding='utf-8')
        result = subprocess.run([sys.executable, str(SCRIPT), str(doc), '--require-numbered-sequences'],
                                env={**os.environ, 'PATH': '/nonexistent'}, text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('未找到 mmdc', result.stderr)

    @unittest.skipUnless(os.environ.get('TEST_MMDC'), '设置 TEST_MMDC 验证实际时序图编号')
    def test_numbered_sequence_output(self):
        for prefix, call, reply, ok in [
            ('autonumber', '请求<br/>第二行', '200 OK', True),
            ('', '1 请求', '2 返回', True),
            ('', '5B 调用', '5B-1 回调', True),
            ('', '请求', '返回', False),
            ('', '1 请求', '返回', False),
            ('', '1 请求', '1 返回', False),
            ('autonumber', '1 请求', '2 返回', False),
            ('autonumber', '1 请求', '返回', False),
            ('autonumber', '202 Accepted', '200 OK', True),
            ('', '1 请求<br/>2 补充', '返回', False),
            ('', '1 请求', '3 返回', False),
        ]:
            with self.subTest(call=call, reply=reply, prefix=prefix):
                block = f'```mermaid\n%% 说明\nsequenceDiagram\n {prefix}\n A->>B: {call}\n B-->>A: {reply}\n```\n'
                result = self.run_check(block, '--require-numbered-sequences',
                                        '--mermaid-cli', os.environ['TEST_MMDC'])
                self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
                if not ok:
                    self.assertIn('序号', result.stderr)

    def test_unclosed_code_fence_fails(self):
        result = self.run_check('```mermaid\nsequenceDiagram\n A->>B: call\n')
        self.assertEqual(result.returncode, 1)
        self.assertIn('代码围栏未闭合', result.stderr)

    def test_mermaid_parse_required_without_cli_fails(self):
        env = os.environ.copy()
        env['PATH'] = '/usr/bin:/bin'
        doc = self.root / 'doc.md'
        doc.write_text('```mermaid\nsequenceDiagram\n A->>B: call\n```\n', encoding='utf-8')
        result = subprocess.run([sys.executable, str(SCRIPT), str(doc), '--require-mermaid-parse'], text=True, capture_output=True, env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn('未执行 Mermaid 语法解析', result.stderr)

    @unittest.skipUnless(os.environ.get('TEST_MMDC'), '设置 TEST_MMDC 运行真实 Mermaid 解析器测试')
    def test_real_mermaid_parser_rejects_invalid_syntax(self):
        result = self.run_check('```mermaid\nsequenceDiagram\n nonsense !!!\n```\n', '--mermaid-cli', os.environ['TEST_MMDC'], '--require-mermaid-parse')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Mermaid 解析失败', result.stderr)
        valid = self.run_check('## 流程\n```mermaid\n%% 说明\n\nsequenceDiagram\n A->>B: call\n```\n', '--require-sequence', '流程', '--mermaid-cli', os.environ['TEST_MMDC'], '--require-mermaid-parse')
        self.assertEqual(valid.returncode, 0, valid.stderr)


if __name__ == '__main__':
    unittest.main()
