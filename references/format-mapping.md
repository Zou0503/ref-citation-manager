# 字段映射:BibTeX / RIS / JSON → 规范化字段 → GB/T 7714-2015 / APA 7th

仅覆盖最常见的期刊论文、会议论文、预印本三类,其余类型按 ref_toolkit.py 中的 GB_TYPE_CODE 表退化处理。

## 1. 输入字段 → 规范化字段

| 规范化字段 | JSON | BibTeX | RIS |
|---|---|---|---|
| type | type / entrytype | @article→journal, @inproceedings→conference, @book→book, @phdthesis/@mastersthesis→thesis, @misc+arxiv→preprint | TY: JOUR→journal, CONF→conference, BOOK→book, THES→thesis, ELEC→electronic |
| title | title | title | TI / T1 |
| authors | authors(数组或 `;`/` and ` 分隔字符串) | author(` and ` 分隔,`Family, Given` 或 `Given Family`) | AU / A1(每行一人) |
| year | year(取前 4 位) | year | PY(取年份部分) |
| date | date | date | Y1 |
| venue(刊名/会议录名) | venue / journal / booktitle | journal;inproceedings 的 booktitle→venue 且 type=conference | JO / JF / T2 |
| volume / issue / pages | volume / issue(number) / pages | volume / number / pages | VL / IS / SP+EP(合成 `SP-EP`) |
| publisher / address | publisher / address(place) | publisher / address | PB / CY |
| doi | doi(规范化:去 `https://doi.org/` 前缀,小写) | doi | DO |
| arxiv | arxiv / eprint;doi 为 `10.48550/arXiv.*` 或 url 含 arxiv.org 时回填 | eprint | — |
| pmid | pmid | — | — |
| url | url | url | UR |
| is_preprint_of / is_version_of | is_preprint_of(is-preprint-of)/ is_version_of(is-version-of),值为目标记录 ID 或 DOI | — | — |

著者姓名解析:含逗号按「Family, Given」;西文无逗号取末词为姓;含中日韩字符按原名整体保留。

## 2. 规范化字段 → GB/T 7714-2015

| 类型 | 渲染模板 |
|---|---|
| journal | `著者. 题名[J]. 刊名, 年, 卷(期): 页码. DOI:xxx.` |
| conference | `著者. 题名[C]//会议录名. 出版地: 出版者, 年: 页码.` |
| preprint | `著者. 题名[EB/OL]. (发布日期). https://arxiv.org/abs/<id>.` |
| book | `著者. 题名[M]. 出版地: 出版者, 年: 页码.` |
| thesis | `著者. 题名[D]. 出版地: 培养单位, 年.` |
| report | `著者. 题名[R]. 出版地: 出版者, 年.` |
| patent | `专利申请者. 专利题名: 专利号[P]. 公开日期.` |
| newspaper | `著者. 题名[N]. 报纸名, YYYY-MM-DD(版次).` |
| electronic | `著者. 题名[EB/OL]. (更新日期)[引用日期]. URL.` |

著者渲染:西文 `FAMILY GN`(姓全大写,名取首字母无缩写点);中文姓名原样;>3 名取前 3 名加「, 等」/「, et al.」。

正文标注(顺序编码制,第 10.1 条):`[1]`;多篇 `[1,3]`;连续序号 `[2-4]`。

## 3. 规范化字段 → APA 7th(依据 King's College London APA 7th 指南示例)

| 类型 | 渲染模板 |
|---|---|
| journal | `Author, A. A., & Author, B. B. (Year). Title. Journal, Vol(Issue), pages. https://doi.org/xxx` |
| conference | `Author, A. A. (Year, Month d-d). Title [Paper presentation]. Conference Name, City. URL` |
| preprint | `Author, A. A. (Year). Title. arXiv. https://arxiv.org/abs/xxx` |
| book | `Author, A. A. (Year). Title. Publisher.` |

著者渲染:`Family, G. N.`;≤20 名全列、末位前加 `&`;>20 名列前 19 名 + `...` + 末位著者。正文标注:`(Author, Year)`;两名 `(A & B, Year)`;三名及以上 `(A et al., Year)`。

## 4. 中英文混排与标点注意

- GB/T 7714 著录原则上用信息资源本身的语种著录(6.1);必要时可双语著录,先原语种后其他语种。
- 著录用符号为前置符(7.1);`.`、`:`、`,`、`//`、`()`、`[]`、`/`、`-` 的用法见 gbt7714-rules.md 第 5 节。
- 页码连字符统一为半角 `-`(实现中把 `—`、`–` 归一为 `-`)。
