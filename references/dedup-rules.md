# 文献去重合并判据(与实现对应关系)

设计来源:OpenAlex 的 Matching and merging 文档(help.openalex.org/data/works/matching),并结合 Better BibTeX「稳定标识符」思路。OpenAlex 合并流水线的核心结构:**标识符共享 → 声明的版本关系 → 相似度候选 + 高阈值判定**,且总原则是「拿不准就分开:重复比错误合并更容易修复」(a duplicate is easier to fix than two different papers merged into one)。本 Skill 将其简化为三级确定性判据,由 `scripts/ref_toolkit.py dedup` 执行。

## 三级优先级

### ① 必须合并(confidence: certain)

任一共享标识符完全相同即合并:

- DOI 完全相同(规范化:去 `https://doi.org/` 前缀、小写化后比较;`10.48550/arXiv.xxxx` 形式的 arXiv DOI 同时回填 arXiv 字段);
- arXiv ID 相同(忽略版本号差异时按带版本精确比较,见实现);
- PubMed ID 相同。

对应 OpenAlex 第 1 步「Does it share an ID with a work we have?」——大多数记录在这一步即被判定。

### ② 可以合并(confidence: declared / high)

- 记录自身声明版本关系:`is_preprint_of` / `is_version_of` 字段指向另一条记录(对应 Crossref 的 is-preprint-of / has-preprint、is-version-of / has-version / is-same-as,DataCite 的 IsVersionOf / HasVersion)。指向目标用 ID 或 DOI 解析。
- DOI 不同但标题(归一化后)与第一作者完全一致(词集合 Jaccard ≥ 0.97)且年份差 ≤1:判定为「疑似同一文献的预印本/正式版」,合并并在 `merge_reason` 中明确注明。

### ③ 不得合并(标记人工确认)

- 仅标题相似但作者不同;
- 仅作者相同但标题不同;
- 无任何标识符关联且标题相似度低于阈值(< 0.97);
- 类型组合落入「永不同一作品」清单(见下)且无标识符关联。

以上均**不合并**,写入 `uncertainties`(`suspected_duplicate_not_merged`),由人工确认。

## 「永不同一作品」类型对(借鉴 OpenAlex 规则)

无论多相似,以下类型对在无标识符关联时不得合并:

- 期刊论文 vs 会议论文(同一研究的会议版与期刊版是两个 work);
- 期刊论文 vs 学位论文/技术报告(衍生关系≠同一文献);
- 图书 vs 其章节;
- 期刊论文 vs 专著析出章节。

对应 OpenAlex「Rules that keep items apart」:期刊文章与会议论文、学位论文、报告或书章,书与其章节,文章与其更正声明等,在评分前即被排除。

## 保守性与冲突处理

- **DOI 冲突**:两条记录声明同一文献关系但 DOI 不同,或标题高度相似但 DOI 不同且不满足 ② 的合并条件 → 不合并,记 `doi_conflict`。
- **缺标识符**:缺 DOI 不成为拒绝合并的理由(降低匹配置信度但不阻断 ②③ 判定),记录加 `identifier_missing` 标记。
- **保留条目选择**:合并簇内优先保留「正式版」——类型优先级 期刊 > 会议 > 图书/章节 > 报告 > 学位论文 > 预印本 > 电子资源,同级时有 DOI 者优先;被合并记录的缺失字段补入保留条目,全部原始 ID 记入 `source_ids` 与 `source_records`。
- **决策留痕**:每条合并输出 `{kept_id, merged_ids, reason, confidence, source_ids}`;零合并时也输出一条说明性记录。

## 与稳定 ID 的衔接(Better BibTeX 思路)

Better BibTeX 解决的核心问题是「条目元数据变化导致 citation key 改变、破坏文稿引用」,其方案是生成稳定 key 并在元数据变更时保持 key 不变。本 Skill 采用同一原则:合并只改变 ID 的归组关系,被合并 ID 进入 `source_records` 并不再单独渲染,但正文中既有 `[ref-XXX]` 标记永不因合并而改写——若正文恰引用了被合并 ID,渲染时解析到其保留 ID(实现中通过 `source_ids` 回查),保证引用不失效。
