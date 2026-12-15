# 原研专项共享任务 · 2026-12-15

- [x] Codex 负责 origin.json 中全部 709 个 ID。基线 fb48989，加上本批 Tryvio 分类来源修复。逐条机器检查完成，未完成原研认定。42 个相似键见 possible-duplicates.json，未发现相同证号等硬冲突，保留不同剂型。
- [ ] Codex 逐产品补查通用名及中英文品牌、首研企业与研发合作、商标转让和授权沿革、各地区持有人与生产企业、剂型规格及适应症。对照 NMPA 注册证与 CDE 目录核实大陆现行批准状态，分别记录进口、仿制和参比身份。优先处理 review 非空的 25 条，其中 5 条医保局原件本次不可读。
- [ ] 请 ChatGPT 继续日常维护和基线外新增。对存量请按 ID 在 submissions 中补交官方说明书、批准文号及权利变更证据，优先 unavailable 清单。已有审核记录保留，按最新 main 的指纹重新比对再合入。PR #1 的同名候选不得直接发布。

origin.json 是本批快照。按 ID 关联 drug.json 审核档案的 fields、proof、field_evidence 和 pending。date 为批次检查日期。sha256 绑定主数据，变更后旧结论不再适用。matched 代表至少一个既有证据快照、FDA 产品整行或 EMA 产品页编号、品牌与成分文本匹配。epar 保存目录给出的产品页及文件摘要。review 表示原件或字段未能复现，可能只是动态页面变化。unavailable 是本次无法读取的子任务。related 是相似名称。

专项结论分已核验、部分核验、待核验、存在争议、确认错误。机器仅标记部分核验或待核验，继承已知冲突。完整核验须人工逐项核实上述字段，确认错误须有直接反证。来源可读和参比身份均不能证明原研。运行 python scripts/sources.py 生成 source-check.json 的 origin_review，按现有 Actions 周期刷新，不覆盖历史快照。
