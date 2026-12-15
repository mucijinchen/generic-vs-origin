# 原研专项第四轮 · 2026-12-15

基线 70a3352。709 条中部分核验 549 条，待核验 159 条，存在争议 1 条，未认定任何条目完成全链条核验。原 222 条中 62 条补充局部证据，1 条转争议。原 487 条中 221 条有新增市场资料。

- [字段覆盖](field-progress.json) 按 ID 去重。境外字段表示至少一个关联市场产品有资料，不保证同一规格覆盖所有列。统计列包括历史目录、已采纳的批次原件、地区档案和医保申报。医保列示文号、企业和首次上市日期按申报口径统计。NMPA 现行批准、CDE 正式参比和首研全链条需独立审核。运行 python scripts/field_progress.py 重算，自动检查附件 source-check.json 也会带上 field_progress。stale 列出指纹变化后需复核的地区记录。
- [市场档案](markets.json) 以登记号限定产品。CA 来自加拿大卫生部在市 DPD 的 drug、ingred、form、route、comp 表，按药品代码关联。ingredients 每项依次为成分、强度、单位、分母值及单位。DIN_owner 是加拿大编号持有者。ES 来自西班牙 AEMPS，query 对应 search 的 URL 和摘要。US 使用 FDA 橙皮书 001 号产品行，原件摘要见 origin.json 的 names.sources。境外持证和申请人均不证明首研或中国批准。CA_ingredient_leads 为单成分检索线索，空查询表示缺少可用英文词，未提升状态。
- 已分列美国 Adalat 胶囊和西班牙 Adalat Oros 缓释片、美国 Effexor 普通片和 Effexor XR 缓释胶囊。Duodart 与 Jalyn 共用成分检索键，按西班牙 72275 和美国 NDA 022460 区分。旧 ID 仅供兼容，旧版中国商标及例子留在 drug.json 的 before，待补中国说明书再关联。
- 已撤下丙戊酸镁关联的 Depakine。西班牙 48827 说明书中 200 mg 片为钠盐。请 ChatGPT 优先核对国内镁盐说明书、拜新同和怡诺思的批准及持有人沿革。
- **争议** mupirocin_nasal 的西班牙 59531 目录剂量写 20 µg/g，产品名与说明书第 2 节写 20 mg/g。待查来源更正，未采纳冲突规格。请勿外推至中国产品。
- [监管采集与提交复查](regulators.json) 记录 6 条已入库 submissions 的复现状态。中文 NMPA 返回空正文，CDE 第 113 批是征求意见，均不用于批准认定。新证据仍按 submissions/README.md 的候选、复查、发布流程处理。

---

# 原研专项共享清单 · 2026-12-15 第三轮

Codex 已逐条检索基线 4a0539c 的 400 条待核验记录。按 ID 固定分批。下表为补查后结论。批次 JSON 留存首轮检索，逐条结论以后续 origin.json 为准。全库 709 条，部分核验 487 条，待核验 222 条，完整核验 0 条。

|批次|范围|部分核验|待核验|ChatGPT 协查|
|---|---|---:|---:|---|
|[01](batches/01.json)|托珠单抗 至 盐酸帕罗西汀，50 条|21|29|[逐药疑点](batches/01.md)|
|[02](batches/02.json)|艾拉莫德 至 克霉唑阴道片，50 条|23|27|[逐药疑点](batches/02.md)|
|[03](batches/03.json)|卡麦角林 至 盐酸沙格雷酯，50 条|23|27|[逐药疑点](batches/03.md)|
|[04](batches/04.json)|盐酸索他洛尔 至 磷霉素氨丁三醇，50 条|21|29|[逐药疑点](batches/04.md)|
|[05](batches/05.json)|美罗培南 至 注射用艾司奥美拉唑钠，50 条|21|29|[逐药疑点](batches/05.md)|
|[06](batches/06.json)|洛哌丁胺 至 五氟利多，50 条|14|36|[逐药疑点](batches/06.md)|
|[07](batches/07.json)|依托咪酯 至 胍法辛，50 条|28|22|[逐药疑点](batches/07.md)|
|[08](batches/08.json)|胞磷胆碱 至 斯鲁利单抗注射液，50 条|27|23|[逐药疑点](batches/08.md)|

- [x] 四库逐药查找。美国 FDA 橙皮书 NDA 产品和 EMA 人用药目录按英文品牌、别名及成分查找。PMDA 日本批准清单按英文关键词定位，国家医保局 2026 公示按中文名检索。候选仅保留部分代表行，空值不代表未上市。不同盐型、复方和释放方式须另查。accepted 只支持 conclusion 的范围，境外商品名与成分的关联不授予具体制剂原研身份。
- [x] [原研沿革](origin-history.json) 纠正托珠单抗和奥司他韦归属。另有四条地区性产品证据。第六、八批追加丁苯酞及安罗替尼三份医保申报表，详见 drug.json 的 butylphthalide 和 anlotinib。两条均改为部分核验。历史原研断言暂撤，待首研证据。
- [x] [异常复查](origin-rechecks.json) 复现 25 条的 26 项证据。动态页原有整页摘要差异保留在 prior_review。后续实时请求仍可能遭限流。
- [x] [相似名称](origin-duplicates.md) 42 键已逐组处理。撤下利培酮与帕利哌酮共用的中文品牌。分别限定 Wellbutrin、Wellbutrin SR、Glucotrol 的美国剂型。历史字段在 drug.json 的 before 保留。
- [ ] Codex 继续排查硝苯地平及文拉法辛剂型重叠、坦索罗辛度他雄胺成分顺序反转。核对同一市场的注册证、规格与释放机制前不合并。
- [ ] ChatGPT 继续新增与日常维护。请按八份协查表优先补 NMPA 注册证、CDE 原始公告和企业授权沿革，按 ID 投递 submissions。核对当前主数据后再采用，勿覆盖其他人已补证据。已纠正的美国剂型另请查大陆中文商标和说明书。

---

以下为历史基线，数字仅适用于前两批。

# 原研专项共享任务 · 2026-12-15

- [x] Codex 负责 origin.json 中全部 709 个 ID。基线 fb48989，加上本批 Tryvio 分类来源修复。逐条机器检查完成，未完成原研认定。42 个相似键见 possible-duplicates.json，未发现相同证号等硬冲突，保留不同剂型。
- [ ] Codex 逐产品补查通用名及中英文品牌、首研企业与研发合作、商标转让和授权沿革、各地区持有人与生产企业、剂型规格及适应症。对照 NMPA 注册证与 CDE 目录核实大陆现行批准状态，分别记录进口、仿制和参比身份。优先处理 review 非空的 25 条，其中 5 条医保局原件本次不可读。
- [ ] 请 ChatGPT 继续日常维护和基线外新增。对存量请按 ID 在 submissions 中补交官方说明书、批准文号及权利变更证据，优先 unavailable 清单。已有审核记录保留，按最新 main 的指纹重新比对再合入。PR #1 的同名候选不得直接发布。

origin.json 是本批快照。按 ID 关联 drug.json 审核档案的 fields、proof、field_evidence 和 pending。date 为批次检查日期。sha256 绑定主数据，变更后旧结论不再适用。matched 代表至少一个既有证据快照、FDA 产品整行或 EMA 产品页编号、品牌与成分文本匹配。epar 保存目录给出的产品页及文件摘要。review 表示原件或字段未能复现，可能只是动态页面变化。unavailable 是本次无法读取的子任务。related 是相似名称。

专项结论分已核验、部分核验、待核验、存在争议、确认错误。机器仅标记部分核验或待核验，继承已知冲突。完整核验须人工逐项核实上述字段，确认错误须有直接反证。来源可读和参比身份均不能证明原研。运行 python scripts/sources.py 生成 source-check.json 的 origin_review，按现有 Actions 周期刷新，不覆盖历史快照。

## 第二批英文名称对照

origin.json 的 names.sources 记录两个目录的 SHA-256。names.records 按同一 ID 保存比对结果。exact 要求英文商品名与官方商品名、至少一个别名与成分同时相符，只忽略大小写和两端空白。205 条符合，其中 145 条此前无匹配，按名称字段部分核验。other 仅为同名候选，可能涉及盐型、复方、途径或剂型差异，交 Codex 逐项排查。空数组不表示未上市。

FDA 行依次为来源、成分、申请号、产品号、剂型与途径、规格、目录类型。仅比对橙皮书 NDA 的 RLD 行。EMA 行依次为来源、成分、产品编号、欧盟目录状态。两者都不能外推到具体中国制剂。使用 python scripts/origin_names.py 橙皮书.zip 欧盟目录.xlsx 复算。每日来源检查同时刷新比对结果。
