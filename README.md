# ref-citation-manager 使用与方法说明

## 1. 用途与适用场景

面向科研稿件的参考文献与引用管理,聚焦**编号连锁更新 + 文献去重合并**:

- 稿件插入/删除/调序引用后,正文编号与文末文献表双向同步(GB/T 7714 顺序编码制);
- 同一文献以 arXiv 预印本与期刊正式版、不同数据库导出字段差异等形式重复入库时,按可解释判据合并并留痕;
- BibTeX / RIS / JSON 文献库转 GB/T 7714-2015 或 APA 7th 格式;
- 校验正文引用与文末列表一致性(悬空引用、未引用条目、缺字段、未解析占位符)。

**不适用**:逐段翻译、PDF 结构化笔记、无引用管理需求的自由写作。

## 2. 依赖与安装

- 唯一依赖:Python ≥ 3.8 标准库(`scripts/ref_toolkit.py` 单文件,无第三方包)。
- 可选联网核验:Semantic Scholar Graph API / Crossref / arXiv API(curl 即可),离线或限流时自动降级。
- 无需安装,将 `skill/` 目录整体拷贝后即可调用;路径示例以 `<SKILL>` 指代该目录。

## 3. 输入与输出

**输入**:稿件(Markdown/纯文本;docx 先解包提取 `word/document.xml` 文本,pdf 用 pdftotext)+ 文献库(`.json` / `.bib` / `.ris`)。

**输出**(`run` 子命令,写入 `--outdir`):

| 文件 | 内容 |
|---|---|
| `manuscript.md` | 渲染后稿件全文(顺序编码制下引用标记为 [1]、[1,3]、[2-4]) |
| `reference_list.txt` | 文末文献表,按正文首现顺序 |
| `result.json` | 结构化结果:case_id、manuscript、reference_list(id/formatted/source_records/flags)、changes(type/detail/reason)、merge_decisions(kept_id/merged_ids/reason/confidence/source_ids)、status、uncertainties |

## 4. 调用步骤

```bash
# 全流程:载入 → 去重 → (正文标记改写) → 编号重排 → 渲染 → 校验
python3 <SKILL>/scripts/ref_toolkit.py run \
  --library library.json --manuscript draft.md \
  --style gbt7714 --scheme numeric \
  --case-id <案例ID> --access-date 2026-12-07 --outdir out/

# 分步调用(调试/复核用)
python3 <SKILL>/scripts/ref_toolkit.py load    --library library.json      # 规范化+稳定 ID
python3 <SKILL>/scripts/ref_toolkit.py dedup   --library library.json      # 去重决策+redirect
python3 <SKILL>/scripts/ref_toolkit.py format  --library library.json --style apa7
python3 <SKILL>/scripts/ref_toolkit.py renumber --library library.json --manuscript draft.md
python3 <SKILL>/scripts/ref_toolkit.py check   --library library.json --manuscript draft.md
```

正文引用标记约定:处理过程中写 `[ref-XXX]`(稳定 ID);无法确定来源的论断句插 `[?]`(脚本自动生成 `unresolved_citation` 并降级 status);`--access-date` 为电子资源补 `[引用日期]`。

## 5. 关键方法

- **稳定标识符**:ID 按入库顺序分配、终身不变;删除仅标记 `removed`;数字编号只在最终渲染时按正文首现顺序生成一次(借鉴 Better BibTeX 稳定 key 思路)。
- **三级去重判据**(借鉴 OpenAlex matching 文档):① 共享 DOI/arXiv/PubMed 必合并;② 声明版本关系或「题名+第一作者一致且年份差 ≤1」可合并;③ 仅标题相似不合并、标记人工确认;「永不同一作品」类型对(期刊 vs 会议、期刊 vs 学位论文、图书 vs 章节)无标识符关联时排除。
- **类型纠正**:刊名含 arXiv 或 DOI 为 `10.48550/arXiv.*` 的记录按预印本 `[EB/OL]` 处理,不误作期刊。
- **格式实现**:GB/T 7714-2015 依据随附标准 PDF 的 OCR 全文(著录格式 4.1–4.6、著者规则 8.1、类型代码附录 B、标注法第 10 章);APA 7th 依据 KCL 指南示例。

## 6. 失败处理与自查

| 情形 | 行为 | 退出码 |
|---|---|---|
| 正常 | status=ok | 0 |
| 悬空引用/DOI 冲突/[?] 占位符 | status=partial,逐条记 uncertainties,不伪造条目 | 1(仅 check/run 遇 dangling) |
| 文献库缺失/损坏/格式不支持 | status=error,保留部分结果 | 2 |
| 在线核验 429/超时 | 记 verification_unavailable,继续 | 0 |

自查:查看 `result.json` 的 `status` 与 `uncertainties`;`changes` 逐条对应每处改动;`merge_decisions` 逐条对应合并依据。

## 7. 限制

- 标题相似度为词集合 Jaccard(合并阈值 0.97、候选阈值 0.85);跨语种题名翻译对不自动合并。
- 顺序编码制下文末列表仅含正文实际引用条目;未引用条目录 `uncited_reference`。
- 复合名(如 Yi-Ping Phoebe)缩写取每个名部分首字母(CHEN YPP),与 GB/T 8.1.1 不冲突但非唯一形式。
- 引用插入的论断句识别由调用方(Agent/人工)按 SKILL.md 规则 2 完成,脚本负责其后全部确定性处理。
