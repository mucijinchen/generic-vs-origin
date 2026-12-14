# 2026-12-14 数据复核

基于 4736c08 的 615 条药品和 278 条工具耗材。两个 TSV 文件按页面顺序列出修订后的全部条目。更新日期指编辑日期，不能据此推断产品在售。

## 药品

[美国 FDA Orange Book 数据包](https://www.fda.gov/media/76860/download) 内 products.txt 标记日期为 2026-12-11。ZIP 的 SHA-256 为 `6fcd9fda20cbfde1f089722b80e90cb1b5ff57d772685205c68b16eef9f920da`。

以英文商品名忽略大小写精确匹配 Appl_Type=N 且 RLD=Yes 的记录。604 条中 308 条有同名候选，296 条待核。同名可能对应多种剂型。清单保留申请号、成分及给药途径，包含历史产品。未匹配不能推断无原研或未上市。中国批准文号、国内厂商、原研历史及在售状态仍需核查。美国申请人并不必然是原始研发方。

- 按成分与剂型处理 8 组重复 ID，其中卡巴拉汀、多奈哌齐、美金刚分别保留两种剂型。另合并环孢素口服、骨化三醇、乙酰半胱氨酸、氨溴索、他克莫司软膏、加巴喷丁、恩他卡朋、度洛西汀的重叠记录。旧名称可搜索。去掉“某药企”等无明确厂家信息的示例。空白表示缺少具体示例。
- 核对 Aristada 207533、Abilify Maintena Kit 202971、Adlarity 212304 和 Namenda XR 022525。区分口服与外用、眼用制剂。新增 Journavx 219209 和 Cotellic 206192，保留英文通用名。
- 国内数据待按国家药监局的批准文号、剂型、上市许可持有人核验。不可依据本站自行替换药品。

## 工具耗材

278 条原记录未发现相同 ID 或完全相同名称。区分金属膨胀螺栓与塑料胀塞，保留用途不同的往复锯条。移除胀塞和玻璃吸盘的固定承重折算。新增带侧护防冲击眼镜。

9 条的部分安全要求对照了美国 OSHA 职业安全条款，详见 tools.tsv。其余 270 条未逐项核实。美国条款仅作安全参考，不证明中国合规性、品牌优劣、价格或使用寿命。原有品牌比较和购买建议仍缺少同规格实测。

- [眼面防护 1910.133](https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.133)
- [手部防护 1910.138](https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.138)
- [便携式砂轮 1910.243](https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.243)
- [电气设备与测试仪器 1910.334](https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.334)

## 复测

在仓库根目录执行 `python3 audit/check.py`。附加本地 FDA ZIP 路径可重新生成 drugs.tsv，新版数据可能产生差异。安装 Python Playwright 与 Chromium 后运行 `python3 audit/smoke.py`，测试从本地文件模拟网页响应。
