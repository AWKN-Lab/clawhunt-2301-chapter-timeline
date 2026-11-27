# ClawHunt #2301 — S5-IP-014 章节边界校准与时间轴文本生成（样品）

把模型返回的章节 start_seq / end_seq 校准为可发布的时间轴：边界吸附到分段边界、
空洞并入前一章、重叠以后一章起点为准、过短章节合并、第一章起点强制 00:00，
生成时间轴文本并写入 ip_output_versions。

## 快速开始

```bash
bash setup.sh   # 1/3 pytest，2/3 变异自证，3/3 MANIFEST 核验；全过输出 SELFTEST: PASS
```

只跑测试：`python3 -m pytest -q tests/`。只跑变异自证：`python3 scripts/mutation_check.py`。

## 转换接口（M4）

模型返回的章节是 `start_seq` / `end_seq`（秒数），`calibrate_chapters()` 接收的
是 `start` / `end`（秒数），两者由 `src/calibrate.py` 的 `convert_model_chapters()`
显式转换：`{"start_seq", "end_seq", "title", "unit"（可选）}` →
`{"start", "end", "title"}`，pipeline 在模型调用后先转换再校准。
样品边界：只覆盖秒数输入。`unit` 字段若出现，必须是秒单位（`s` / `seconds` /
`sec`）；毫秒（`ms` / `milliseconds`）或其他单位会报 `ValueError`，须先换算成秒
再传入；缺失 `start_seq` / `end_seq`、非数字、布尔值、非列表输入同样报
`ValueError`。浮点秒数截断为整秒。

## 规则（与本单范围逐条对应）

1. 边界吸附到分段边界，优先落在停顿 ≥ 0.8 秒处（`src/calibrate.py` 的 `_snap`：
   5 秒窗内先找停顿 ≥ 0.8 秒的分段边界，否则 2 秒内最近的分段边界，否则不动）。
2. 相邻章节有空洞时并入前一章，重叠时以后一章起点为准（交界统一取后一章起点）。
3. 时长小于 2 分钟的章节与相邻较短的一章合并（并列取前一章）。
4. 第一章起点强制为 00:00；末章终点强制为节目全长。
5. 时间轴文本格式「mm:ss 标题」，节目达到或超过 1 小时（时长 ≥ 3600 秒）用
   hh:mm:ss；节目恰好 3600 秒时 3600 格式化为 1:00:00，不会输出 60:00。
6. 结果写入 ip_output_versions（output_type=chapters，source=ai，记录 prompt_version）。
   模型调用失败、模型返回非法结构（缺字段、类型错、空列表、毫秒单位）或校准
   异常时，pipeline 统一捕获并标记步骤失败，不写入任何结果，不产出残缺章节。
   校准逻辑实现为纯函数（`calibrate_chapters`），便于测试。

## 文件

- `src/calibrate.py`：校准纯函数、时间轴格式化、覆盖校验、模型章节转换接口
  `convert_model_chapters()`（start_seq/end_seq 秒数 → start/end 秒数）。
- `src/store.py`：ip_output_versions 写路径（样品用 SQLite 代替 PostgreSQL 16，
  只换连接，表结构与字段口径不变）。
- `src/pipeline.py`：模型调用 → 转换 → 校准 → 校验 → 写库，非法结构与校准
  异常统一捕获、标记步骤失败、失败路径不写库。
- `src/data.py`：用例加载与批量校验。
- `data/cases.jsonl`：13 组构造的异常用例（空洞 2、重叠 2、过短 2、越界 1、
  首章起点 1、吸附 2、混合 1、过短边界 2），输出均覆盖全长且无重叠。
- `data/segments.json`：虚构节目分段夹具（1800 秒，分段边界与停顿秒数）。
- `tests/test_calibrate.py`：pytest 测试（用例全覆盖、格式边界、转换接口、
  失败不写库反例）。
- `scripts/mutation_check.py`：变异自证（11 个变异，逐个须被测试抓住）。
- `suite.yaml`：用例清单。`MANIFEST`：交付文件 SHA256 清单。

## 验收标准对照

1. 10 组构造的异常用例（空洞、重叠、过短、越界）输出均覆盖全长且无重叠（pytest）——
   本样品 13 组，`tests/test_calibrate.py` 参数化全覆盖。
2. 时间轴格式在 59:59 与 1:00:00 两侧均正确（有测试）——
   `test_format_timestamp` 覆盖 3599 → 59:59、3600 → 1:00:00 及两侧；节目恰好
   3600 秒时用 hh:mm:ss，3600 格式化为 1:00:00（`test_format_timeline_exactly_one_hour_uses_hh_mm_ss`）。
3. 模型调用失败时 ip_output_versions 不写入章节记录（有测试）——
   `test_pipeline_model_failure_writes_nothing` 与单章/空结果测试覆盖；模型返回
   非法结构（缺字段、类型错、非列表、毫秒单位）与校准异常同样标记步骤失败且
   章节记录数为 0（M6 反例测试覆盖）。

## 红线

- 只用虚构测试数据，不含任何真实个人信息、企业信息与客户名称。
- 本样品未接真实模型（以 `model_fn` 桩代替）、未接真实 PostgreSQL
  （以 SQLite 代替 ip_output_versions 表），生产接线时把模型桩换成真实模型调用、
  把 SQLite 连接换成 PostgreSQL 16 连接即可，校准逻辑与判定口径不变。

## MANIFEST 说明

MANIFEST 列出全部交付文件的 SHA256，不含 MANIFEST 自身与自测输出日志
evidence/selftest-setup-sh-*.log（后者是自测的输出文件，写入即改变自身哈希，
无法列入清单自证）。
