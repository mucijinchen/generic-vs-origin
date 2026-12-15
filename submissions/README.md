# ChatGPT 日常维护

只需可读写仓库、创建及合并 PR 的 GitHub 会话。无需 Mac、额外服务或个人密钥。定时任务由 GitHub 执行，医学判断由审阅者负责。GitHub Actions 不会主动登录 ChatGPT。

1. 从最新 main 建分支。复制 [候选模板](template.json.example) 中需要的行，保存为 submissions/年月日-批次.json 数组，使用唯一小写英文、数字和下划线 ID。先提交 candidate，开 PR。历史记录使用现有 ID。先搜索通用名、品牌、英文成分、别名、剂型、盐型和文号，检查是否已有同一产品。
2. 在 Catalog checks → validate 查看原件复核摘要，或下载 preview 中的 candidate-evidence.json。核对原文件的身份、地区、字段上下文和日期。摘要被截断时读取附件。base 为旧记录指纹，新增为 null。获取不到原文或存在冲突就保留 candidate。不要用日志、哈希或测试代替原文判断。
3. 核实后在同一 PR 把相应条目改成 reviewed，填实际审核日期 date（YYYY-MM-DD）、base 和下列字段。不要手写散列、修改主数据库或直接编辑 audit/approved。参考 [本批正式输入](pr2.json)。
   - nhsa_application 仅支持可解析且列有明确文号的 2026 公示新条目。expected 原样复制 values，另填 category（现有分类）、form（原名中的完整剂型）。逐项检查适应症对应分类、文号对应的申报主体与制剂。不能以申报表推断原研、在售、生产商或一致性评价。
   - mi_spec 传 slug、labels、expected（完整 values）、item 和 category。仅支持官网独立标签与值相邻的新型号或同名待核旧条目。确认标签与数值确实属于同一产品。不得添加性能优劣结论。
   - ema_smpc 仅支持英文 EMA 说明书中有银屑病关节炎适应症的指定注射制剂。按 pr2.json 填 brand、ingredient、holder、indication 及 presentations。每组三段依次逐字引用同一份制剂说明书的第 1、2、4.2 节。核实第 4.1 节适应症和第 7 节持证商，不跨制剂推断给药途径。欧盟上市信息不证明中国情况。
   - ema_biosimilar 适用于已有 EMA 成分档案且尚未关联类似药的参照药。核实 EPAR 明说的 reference、brand、ingredient。mitutoyo_row 仅适用于原卡尺记录及该系列厂家表，照抄公制列。
4. 检查新一轮 preview，核对生成的清单、变更前后内容和 release-result.json。只有主分支信任的审阅者应合并。合并后 validate 检测 submissions 变动，publish-reviewed 重新下载、验证并尝试提交。也可在 Actions 手动运行，或等待每日 UTC 02:10。候选不会直接发布。已合并的正式输入保持不变，旧记录指纹变化必须重新审核。已生成正式清单的同 ID 再次修订需要维护者复核版本迁移。
5. 检查 review-decisions、自动提交和 Pages 部署 SHA。skipped、blocked、superseded 均不可计为新增。来源短时不可读可重跑，实质变化需复核。线上搜索新型号、商品名或文号后再报告。未支持的来源格式、域名或复杂变更交由开发人员适配，不要放宽门槛。

模板中的示例产品已收录，仅用于演示读取原件。新提交请更换为实际待核产品。

## PR #2 复核范围

原稿 audit/chatgpt-review-20261214.json 保持候选身份。本轮另查 EMA 英文产品说明书，限定展示 Cosentyx 两种 150 mg 制剂与 Stelara 130 mg、45 mg 制剂。未将 EPAR 编号、全规格、临床互换或中国批准纳入发布范围。Benepali 按 EMA 明示关系关联 Enbrel。三丰官网通过 override.js 从 pim.mitutoyo.com 载入表格，按 Order No. 与列头定位。另复读 Renvela 与 Renagel 的 EPAR，分别为碳酸盐与盐酸盐，与现有修订一致，不新增。
