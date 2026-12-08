---
name: ref-citation-manager
description: 面向科研稿件的参考文献与引用管理工作流,聚焦「编号连锁更新 + 文献去重合并」。以稳定内部 ID(ref-XXX)管理文献条目,按 DOI/arXiv/PubMed 标识符优先、声明版本关系次之、纯标题相似保守不合并的三级判据去重,正文按论断句定位插入引用标记,支持 GB/T 7714-2015(顺序编码制/著者-出版年制)与 APA 7th 渲染,并用脚本回验编号连续性、悬空引用与缺字段。适用于「稿件插入/删除/调序引用后重排编号并同步文献表」「去重含 arXiv 预印本与期刊正式版的文献库并说明合并依据」「BibTeX/RIS/JSON 文献库转 GB/T 7714 或 APA」「校验正文引用与文末列表一致性」等任务。不用于逐段翻译文献(用 literature-translation)、从 PDF 抽取结构化笔记(用 paper-card-notes)或撰写无引用管理需求的自由文稿。
---

# 参考文献与引用管理:编号连锁更新 + 文献去重合并

## 适用范围与输入

给定一份稿件(Markdown/纯文本/docx 转出的文本)和一份文献库(JSON / BibTeX / RIS),完成:

1. 识别需要来源支撑的论断句并定位引用插入点;
2. 文献库去重合并,每条合并决策给出依据;
3. 插入/删除/调序后编号连锁更新,正文标记与文末列表双向同步;
4. 按 GB/T 7714-2015(默认顺序编码制)或 APA 7th 渲染文献表;
5. 输出结构化结果 JSON,保留每条引用与每条改动的来源记录。

输入缺稿件或缺文献库时,仍可独立完成去重+格式化(`ref_toolkit.py dedup / format`),并在结果中标注 `status: "partial"` 及缺失项。

**硬性约束**:不得凭空编造文献条目;引用编号、元数据、合并决策全部来自实际输入文件;示例中的文献必须是完全虚构的。

## 核心规则

### 规则 1:稳定标识符(内部 ID)

- 每条文献在内部使用稳定 ID,形如 `ref-001`、`ref-002`,由 `ref_toolkit.py load` 按入库顺序分配,分配后终身不变。
- 处理过程中正文引用一律写为 `[ref-XXX]`;文末列表按 ID 数值排序渲染。
- 插入新文献 → 分配下一个可用 ID;删除文献 → 该 ID 标记为 `removed`,**不重新编号已有引用**。这样插入/删除只需维护 ID 顺序,正文引用标记不失效(与 Better BibTeX「稳定 citation key,元数据变更引用不失效」同一思路)。
- 仅当任务明确要求「顺序编码制」(GB/T 7714 第 10.1 条:按正文出现先后连续编号)时,才在最后一步用 `renumber` 按正文首次出现顺序把 `[ref-XXX]` 映射为 `[1]`、`[1,3]`、`[2-4]` 等数字序号,并同步重排文末列表。中间过程永远操作稳定 ID,数字编号只在最终渲染时出现一次。

### 规则 2:引用插入与定位

- 逐句识别**需要来源支撑的论断句**:含具体数据/数值、结论性陈述、方法或概念归属(「X 提出了……」「Y 已被证明……」)的句子。
- 引用标记插在**该句句末标点之前**;一句包含多个独立论断且来源不同时,分别在各自论断后插入;多句共用一个来源时,首句插入,后续不重复堆叠。
- **禁止**在整段末尾统一加引用,禁止在图表注附近堆砌与论断无关的引用。
- 每个插入位点在 `changes` 中记录:`type: "citation_inserted"`、`detail`(插入的 ID 与所在句)、`reason`(该论断为何需要此来源)。
- 无法判断论断与库中哪条文献对应时,不猜:插入 `[?]`;`check`/`run` 自动扫描 `[?]` 占位符,逐条生成 `unresolved_citation` 不确定性(含所在句),并将 `status` 降为 `partial`。

### 规则 3:文献去重合并(三级优先级)

判据借鉴 OpenAlex 的 Matching and merging 文档:先看共享标识符,再看声明的版本关系,最后才用标题+作者相似度做候选;总原则是**「拿不准就分开」——重复比错误合并更容易修复**。

| 优先级 | 判据 | 动作 |
|---|---|---|
| ① 必须合并 | DOI 完全相同(规范化后小写比较);或 arXiv ID 相同;或 PubMed ID 相同 | 合并,`confidence: "certain"` |
| ② 可以合并 | 一条记录的 `is_preprint_of` / `is_version_of` 字段(或 Crossref/DataCite 的 is-preprint-of / IsVersionOf 等声明)指向另一条 | 合并,`confidence: "declared"` |
| ② 可以合并 | DOI 不同但标题与第一作者完全一致且年份差 ≤1 | 合并,`merge_reason` 注明「疑似同一文献的预印本/正式版,已合并」 |
| ③ 不得合并 | 仅标题相似但作者不同;仅作者相同但标题不同;无任何标识符关联且标题相似度 < 0.97 | **不合并**,写入 `uncertainties`,标记「疑似重复,未合并,需人工确认」 |
| ③ 不得合并 | 类型组合为「期刊论文 vs 会议论文」「期刊论文 vs 学位论文」「图书 vs 其章节」等(OpenAlex「永不同一作品」规则),且无标识符关联 | 不合并,记录理由 |

- 每条合并决策必须记录 `merge_reason` 与 `source_ids`(参与合并的全部原始记录 ID)。
- 合并后的保留条目:优先保留有 DOI 的正式版(期刊版优先于预印本);缺失字段从被合并记录中补全;`source_records` 保留全部来源。
- 类型纠正:刊名含 "arXiv" 或 DOI 为 `10.48550/arXiv.*` 的记录,即使上游库标为 journal,也按预印本 `[EB/OL]` 处理(纠正类型,不误作期刊论文)。
- 同一文献以中英文双语题名出现时:若有标识符关联按 ① 合并;仅双语题名翻译对应、无标识符时按 ③ 处理(不自动合并,标记人工确认)。

### 规则 4:编号连锁更新

- 插入文献:分配新 ID → 在论断句插入 `[ref-XXX]` → 文末列表按序渲染,一步完成,无需手工改动其他引用。
- 删除引用:正文移除标记,该 ID 置 `removed`,其余 ID 与编号不变。
- 调序/合并章节:正文 `[ref-XXX]` 标记不变,只按新的首次出现顺序重排数字编号。
- 顺序编码制下:同一处多篇引用在方括号内全列,序号间用「,」,连续序号用短横线连接(GB/T 7714 第 10.1.2 条);`renumber` 自动压缩连续区间。
- 更新后用 `check` 回验:正文编号连续、无悬空引用、无未被引用的库内条目。

## 工作流程(按序执行)

1. **读取输入**:读入 `case.json` / `task.md`(若平台提供)与稿件、文献库实际文件;不得依据文件名或标签猜测内容。确认目标规范(默认 GB/T 7714-2015 顺序编码制;任务指定 APA 则切 `--style apa7`)。
2. **载入与规范化**:`python3 scripts/ref_toolkit.py load --library <文献库>`,得到带稳定 ID 的规范化记录;缺 DOI 的记录加 `identifier_missing` 标记但不拒绝处理。
3. **去重合并**:`... dedup --library <文献库>`,人工复核其 `merge_decisions` 与 `uncertainties`;不确定项保持分开。
4. **来源核验**(可选但强烈建议):对每条保留记录,用 Semantic Scholar Graph API 按 DOI 或题名核验元数据:
   `curl "https://api.semanticscholar.org/graph/v1/paper/DOI:<doi>?fields=title,authors,year,venue,externalIds"`
   核验失败(网络、限流、未收录)不阻塞流程,在 `uncertainties` 中记录 `verification_unavailable`;元数据与库中记录冲突时记录 `metadata_mismatch`,以可核验来源为准并留痕。
5. **引用定位**:按规则 2 在稿件中插入 `[ref-XXX]` 标记,写回稿件文件。
6. **编号与渲染**:`... run --library <文献库> --manuscript <稿件> --style gbt7714 --scheme numeric --case-id <id> --access-date <YYYY-MM-DD> --outdir out/`,一次完成去重→重排→渲染→校验,产出 `manuscript.md`、`reference_list.txt`、`result.json`;`--access-date` 为电子资源/预印本补 GB/T 7714 要求的 `[引用日期]`,省略则不著录。
7. **交付与自查**:确认 `result.json` 含 `case_id`、`manuscript`、`reference_list`(每条含 `id`/`formatted`/`source_records`)、`changes`(type/detail/reason)、`merge_decisions`(kept_id/merged_ids/reason)、`status`、`uncertainties`;材料不足、无法判断、运行失败三类问题分别在 `uncertainties` 中区分说明,不互相掩盖。

## 输出结构(result.json)

```json
{
  "case_id": "case-xxx",
  "manuscript": "修改后的稿件全文(引用标记已按目标编号方案渲染)",
  "reference_list": [
    {"id": "ref-001", "formatted": "渲染后的条目", "source_records": ["ref-001"], "flags": []}
  ],
  "changes": [
    {"type": "citation_inserted | ref_merged | numbering_updated | ref_removed",
     "detail": "具体改动", "reason": "依据"}
  ],
  "merge_decisions": [
    {"kept_id": "ref-002", "merged_ids": ["ref-005"], "reason": "DOI 完全相同(...)",
     "confidence": "certain", "source_ids": ["ref-002", "ref-005"]}
  ],
  "status": "ok | partial | error",
  "uncertainties": [
    {"type": "identifier_missing | doi_conflict | suspected_duplicate_not_merged | dangling_citation | uncited_reference | unresolved_citation | field_missing | verification_unavailable | metadata_mismatch",
     "detail": "说明与涉及记录"}
  ]
}
```

## 异常处理

| 异常 | 处置 |
|---|---|
| 记录缺 DOI | 不拒绝合并,加 `identifier_missing` 标记 |
| 两条记录 DOI 冲突(声明同一篇但 DOI 不同) | 不合并,记 `doi_conflict` 入 `uncertainties` |
| 正文引用库中不存在的 ID | 记 `dangling_citation`,**不自动创建虚假条目**,`status` 降为 `partial` |
| 正文存在 `[?]` 占位符 | 逐条记 `unresolved_citation`(含所在句),`status` 降为 `partial` |
| 记录缺卷期页/出版者等着录项 | 记 `field_missing` 并指明 GB/T 7714 对应项目,不阻塞渲染 |
| 文献库文件缺失/损坏/格式不支持 | 报 `status: "error"` 与具体原因,保留已完成的部分结果 |
| 在线核验失败(限流、超时、未收录) | 记 `verification_unavailable`,以库内元数据为准继续 |
| 稿件格式无法解析(如二进制 docx) | 先用可用工具(pdftotext/pandoc/python-docx)转为纯文本再处理;转换失败则报 `error` 并说明 |

## 资源清单

- `scripts/ref_toolkit.py` — 纯标准库工具,子命令:`load / dedup / format / renumber / check / run`;失败以非零码退出。
- `references/gbt7714-rules.md` — GB/T 7714-2015 关键著录规则摘录(格式模板、著者规则、类型标识代码表、标注法)。
- `references/dedup-rules.md` — 去重合并判据全文与 OpenAlex 规则映射。
- `references/format-mapping.md` — BibTeX/RIS/JSON 字段到 GB/T 7714 与 APA 7th 的映射表。
- `examples/` — 完全虚构文献的最小调用示例(输入 + 调用命令 + 示意输出,标注为示例)。

## 最小调用示例(示意,文献为虚构)

```bash
# 输入:examples/demo_library.json(6 条虚构记录,含 2 组重复)、虚构稿件 demo_manuscript.md
python3 scripts/ref_toolkit.py run \
  --library examples/demo_library.json \
  --manuscript examples/demo_manuscript.md \
  --style gbt7714 --scheme numeric --case-id demo --outdir /tmp/demo_out
# 示意输出(节选):合并 ref-004→ref-002(DOI 相同)、ref-005→ref-003(arXiv 相同);
# 正文 [ref-001]→[1]、[ref-002,ref-003]→[2-3];ref-006 缺 DOI 标记 identifier_missing。
# 完整文件见 examples/demo_result_excerpt.json。
```

## 限制

- 标题相似度为词集合 Jaccard,阈值 0.97(合并)/0.85(候选);跨语种题名翻译对无法仅靠相似度识别,按「不合并+人工确认」处理。
- 不支持脚注/尾注式排版文件的直接改写;docx/PDF 稿件先转纯文本。
- 在线核验依赖外部 API 可用性(Semantic Scholar/Crossref 对共享 IP 限流常见),离线或限流环境自动降级为仅库内一致性检查并记 `verification_unavailable`。
- 顺序编码制下文末列表只含正文实际引用的条目(GB/T 7714 第 9.1 条);库中未被引用的条目在 `uncertainties` 中以 `uncited_reference` 单独列出,供人工决定去留。
