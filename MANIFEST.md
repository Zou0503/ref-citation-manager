# 提交清单(Writing 04|参考文献与引用管理,challenge product-arena-03-429cc14d)

打包日期:2026-12-07。Skill 名称:`ref-citation-manager`。

## 目录结构与赛题交付要求对照

| 赛题要求材料 | 本包位置 | 说明 |
|---|---|---|
| Skill 本体(SKILL.md + 规则/流程) | `skill/SKILL.md` | 稳定标识符、引用插入、三级去重、编号连锁更新、输出结构、异常处理 |
| 运行必需的脚本与资源 | `skill/scripts/ref_toolkit.py`;`skill/references/`(GB/T 7714 规则摘录、去重判据、格式映射) | 纯 Python ≥3.8 标准库,无第三方依赖,无路径硬编码;子命令 load/dedup/format/renumber/check/run |
| 使用与方法说明 | `USAGE.md` | 调用步骤、输入输出、关键方法、适用场景、限制、失败处理与自查 |
| 最小调用示例 | `skill/examples/`(demo_library.json、demo_manuscript.md、demo_result_excerpt.json) | 全部为虚构文献,示意输出已标注为示例 |
| 测试证据(非正式案例,供复核) | `test-evidence/` | 6 篇真实论文 + 讲稿 docx 的测试报告与产物,见下 |
| 会话轨迹 | `arena03-session-trace.json` | 本会话开发—测试—修复全过程的工作记录 |

## test-evidence 内容

- `测试对比报告.md` — 测试设计、6 组用例结果、与赛题四维要求(挂得对/编得顺/收得净/对得上)及输出契约的逐项对比、5 处不符合项与修复记录、遗留限制;
- `test_library.json` — 测试文献库(9 条记录,元数据取自 PDF 原文并经 arXiv API 核验);
- `jianggao2_result.json` / `jianggao2_manuscript.md` / `jianggao2_reference_list.txt` — 真实讲稿全流程产物。

## 合规声明

- Skill 包内不含任何真实论文的标题、作者或引用内容;示例文献完全虚构(真实数据仅存在于 test-evidence,属测试证据而非 Skill 资源);
- 无预写答案:编号、元数据、合并决策全部在运行时由输入文件计算产生;
- 资源规模:skill/ 共 8 个 UTF-8 文本文件,65,875 字节,符合 ≤50 文件、单文件 ≤500 KB、总量 ≤2 MB 约束,无符号链接;
- `skill/SKILL.md` 含合法 name/description YAML frontmatter。
