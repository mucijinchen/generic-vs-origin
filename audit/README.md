# 维护约定

data/drug.json 与 data/tools.json 为主数据。缺失或空字段一律表示未知，禁止解释为未批准或未销售。历史 origin_brand、origin_company 等保留兼容名称，不单独证明原研身份。us_record 是美国原始行，Applicant_Full_Name 为申请人，DF;Route 为剂型和途径，Strength 为所列规格。新增国内信息分别记录 cn_approval、cn_reference、cn_sale、cn_holder、cn_manufacturer、generics、biosimilars 及各自证据。不得根据商品名补齐这些字段。

从最新 main 执行 python3 scripts/build.py --check，确认页面与主数据一致。执行 python3 scripts/sources.py 检查来源并生成 source-check.json。访问成功不代表事实通过。按分类轮换人工查对候选和风险项，90 天、来源异常或字段变化时重新核实。新增或修改时同步 audit/{drug,tools}.json 的差异、字段、实际查阅日期、原始资料、待核事项和指纹。指纹为 UTF-8、按键排序、紧凑 JSON 的 SHA-256。Git 历史保存历版。

执行 python3 scripts/build.py 更新嵌入数据及待核清单，python3 scripts/smoke.py 测试页面。需 Python 3.12、Playwright、Chromium 与 Node。仅快进推送 main，由 Pages 根目录发布。用 python3 scripts/online.py 逐页比对。自动检索不授予医学核验状态。

## 预审发布

仅受信任 main 的定时和手动事件启用 publish-reviewed，PR 不持有写权限。发现结果只存在只读检查任务的附件中，网页文字不能直接触发出版。维护者逐项阅读原件后才能将候选作为 audit/approved/drug 或 tools 下的独立 JSON 清单提交 main，参照 cn_ciclo_eye.json。decision 为 approved，base 为原记录指纹（新增为 null），reviewed_hash 绑定 row、evidence、base。校验和防止意外漂移，不是独立签名。能写 main 的维护者是信任边界。历史已经发布的清单不应复用，删除产品时同时归档相应清单。

脚本只接收有证据字段、摘录、原件 SHA-256、日期和白名单来源的清单。证据超过 90 天、下载失败、内容变化、基线不符或身份冲突时跳过。相似但不同的剂型需审查 possible-duplicates.json，逐项解决，不能靠商品名合并。自动发现不具备医学判断能力。发布前运行结构校验、测试及非快进保护，提交后检查 Pages。手动运行 Actions → Catalog checks → Run workflow。依赖公开数据、OpenPyXL、Poppler 和 Playwright，无付费 AI 接口或额外密钥。
