# 2026-12-14 · 首批结构化维护

[原始版本](https://github.com/mucijinchen/generic-vs-origin/tree/8d230f9b8995ba669fc743faec41b73e04f2908f) 的首页计数已经过期。本次按明细更新，药品 622 → 627，工具 279 → 283。页面保留搜索、分类、分批加载和深色模式。

- 新增美国 FDA 参比记录 Airsupra、Cotellic、Daybue、Fabhalta、Filspari、Journavx、Livmarli、Orlynvah、Qalsody、Rezurock、Tryvio、Vanflyta、Voranigo、Vosevi、Welireg、Xphozah、Zokinvy。仅展示所选规格，不提供换药依据。
- 区分 Aristada 与 Abilify Maintena Kit、Prograf 与 Protopic、Neoral 胶囊与口服溶液。移除这些记录未核实的企业归属或国产示例。12 组合并见 [ID 对照](audit/merges.json)，原因是同品牌、同成分及剂型重复或包含。删除模糊厂家占位符。未核医学说明暂不展示。
- 新增 TP-Link Archer AX55 与小米 AX3000T 的标称速率对照、小米 Mesh AX3000 双包装、小米手环 9、侧护防护眼镜。未验证的性能结论、产地推荐与自测方法暂不展示，避免电气、承重等危险操作。品牌和厂商示例仍须复审。
- [逐条药品档案](audit/drug.json) · [工具档案](audit/tools.json) · [候选列表](audit/discovery.json)。候选是从 FDA 记录与 TP-Link 目录提取的初筛名称，不等于新获批成分或已上线记录。

## 核验范围

[美国橙皮书](https://www.fda.gov/media/76860/download) products.txt 中选择 RLD=Yes、Appl_Type=N、Type=RX 的具体记录，保留原行与申请号。23 条本轮指定范围核验，4 条沿用历史欧盟范围，9 条历史部分资料待复审，587 条待核，4 条来源曾不可访问需重核。完整医学核验 0。工具本轮核对 4 条。具体来源见档案。首次检查 7 个 URL 失败，重试剩 4 个，恢复访问不等于内容已核。中国批准、在售、原研历史、国产仿制以及安全通告未完成全库核实。

## 分类变动

免疫与风湿 25 → 25、其他 28 → 27、呼吸与抗过敏 45 → 43、妇科与激素 30 → 29、心血管 83 → 83、抗感染 51 → 51、抗病毒 17 → 17、泌尿与男科 29 → 28、消化系统 44 → 44、眼科与皮肤 53 → 50、神经精神 131 → 127、糖尿病 46 → 46、肿瘤靶向 22 → 22、解热镇痛抗炎 18 → 18、美国参比制剂 0 → 17

胶粘密封 37 → 37、五金工具 42 → 42、电动工具耗材 27 → 27、电子电工 37 → 37、家装五金 28 → 28、厨房用品 21 → 21、清洁洗护 20 → 20、文具办公 21 → 21、汽车养护 25 → 25、户外运动 21 → 21、网络设备 0 → 2、数码配件 0 → 1、劳保与安全防护 0 → 1
