# ClaimCheck · 结论核验

**80% to 84% is an increase of 4 percentage points, or 5% relative to the baseline.** ClaimCheck catches the difference by recalculating structured numerical claims against experimental CSV summaries. It runs locally with the Python standard library. No packages, accounts or internet connection are required.

**准确率从 80% 升至 84%，增加了 4 个百分点，相对增幅为 5%。** ClaimCheck 根据实验 CSV 逐条复算 JSON 中的数值声明。工具只使用 Python 标准库，支持离线运行。每条结果都能追溯到匹配的 CSV 行。

[English](#english) · [中文说明](#中文说明) · [中文练习](EXERCISE.zh-CN.md) · [HTML report](examples/report.html) · [JSON report](examples/report.json)

![ClaimCheck preview](preview.png)

## Quick start · 快速运行

Run from the repository root with Python 3.9+.
请在项目根目录使用 Python 3.9 或更高版本执行。

```sh
python -B claimcheck.py examples/results.csv examples/claims.json --html report.html --json report.json
```

The synthetic example deliberately exits **1**: 3 supported, 2 contradicted and 3 unresolved. Both reports are written before exit. Open `report.html` in a browser for the offline review. The bundled copies live in `examples/`.

示例使用模拟数据，故意保留了问题。程序写出两份报告后返回 **1**，其中 3 条得到支持、2 条与数据矛盾、3 条待核实。浏览器可直接打开 `report.html`。`examples/` 中也有预先生成的报告。

```sh
python -B claimcheck.py examples/results.csv examples/claims.json
python -B claimcheck.py examples/results.csv examples/claims.json --json -
python -B -m unittest discover
```

The commands above print a human report, print JSON only, and run the tests, respectively.
三条命令分别输出文本报告、仅输出 JSON、运行全部测试。

## English

### Data contract

[results.csv](examples/results.csv) contains one summary per group, metric and experimental condition. Use UTF-8, comma separators and unique headers. A UTF-8 BOM is accepted. The four mandatory columns are `group`, `metric`, `value` and `unit`. Every extra column is a condition, including `split` below.

```csv
group,metric,value,unit,split
Baseline,accuracy,80,%,test
Candidate,accuracy,0.84,ratio,test
```

[claims.json](examples/claims.json) is a nonempty array. This claim is supported by the rows above:

```json
[
  {
    "id": "A1",
    "metric": "accuracy",
    "group": "Candidate",
    "baseline": "Baseline",
    "where": {"split": "test"},
    "kind": "relative",
    "op": "=",
    "value": 5,
    "unit": "%",
    "tolerance": 0.01
  }
]
```

| Field | Rule |
|---|---|
| `id`, `metric`, `group`, `value`, `unit` | Required. `id` is a unique string. Use a number or decimal string for `value`, without a unit suffix. |
| `where` | Optional exact string filters on condition columns. Names and values are case-sensitive. Both groups get the same filters. |
| `kind`, `baseline` | `kind` defaults to `value`. A different baseline group is required for every comparison and forbidden for `value`. |
| `op` | `=` by default. Other options: `<`, `<=`, `>`, `>=`. |
| `tolerance` | Nonnegative absolute allowance in the output unit, default `0`. Equality passes when the absolute error is at most the allowance. Inequalities do not accept a nonzero allowance. |

Each selected group needs exactly one match. The two rows must agree on **every** condition, even ones omitted from `where`. Blank values, units or conditions are incomplete evidence. CSV fields are trimmed. Remove notes and other non-condition columns before running the check.

### Calculations

Let `A` denote the target group and `B` the baseline, converted to compatible units. Negative changes mean a decrease, even when lower is better.

| `kind` | Computation | Output unit |
|---|---|---|
| `value` | A | Requested compatible unit |
| `delta` | A − B | Requested compatible unit, excluding rates and `pp` |
| `relative` | 100 × (A − B) / B, with B > 0 | `%` |
| `pp` | A in percent − B in percent | `pp`, for `%` or `ratio` inputs only |

Conversion families are `s`/`ms`/`us`, `kg`/`g`/`mg` and `%`/`ratio` where `84 %` equals `0.84 ratio`. Other units must match literally. There is no automatic unit inference. The checker uses exact fractions for decisions. A leading `~` marks a display value rounded to 16 significant digits.

### Reports and limits

The text report includes CSV line numbers. `--html PATH` creates a standalone report with filters and expandable rows. `--json PATH` writes `summary` counts and ordered `results`, each with the normalized `claim`, `status`, `reason`, `observed` and matching `evidence`. Numeric claim fields and displayed observations are strings. An unresolved observation is `null`. Output directories must already exist.

| Exit | Meaning |
|---|---|
| `0` | Every claim is `supported`. |
| `1` | At least one `contradicted` claim or unresolved result: `missing`, `ambiguous`, `unit_mismatch` or `undefined`. |
| `2` | Invalid arguments, malformed input or a file error. Check stderr. |

Only a valid, comparable measurement can contradict a claim. A missing baseline is not a measured zero. The checker does not parse manuscript prose, average replicates, assess statistical significance, detect fabricated data, or validate causal claims. It checks against supplied rows, not logical consistency between claims. The reports include the matching data, so review their contents before sharing.

## 中文说明

### 输入与匹配

[实验表](examples/results.csv)使用 UTF-8 编码和英文逗号，支持 BOM。每行表示特定组别、指标和实验条件下的一个汇总值。表头必须包含 `group`、`metric`、`value`、`unit`，其他列一律视为实验条件。程序会去除单元格两端的空白。备注列也会参与匹配，使用者应提前移除与条件无关的列。

[声明文件](examples/claims.json)使用非空 JSON 数组。每条声明都需要唯一的字符串 `id`、指标 `metric`、目标组 `group`、数值 `value` 和单位 `unit`。数值可以是数字或十进制字符串，不带单位后缀。上面的完整示例核验了测试集上相对增长 5% 的结论。

`where` 按字符串精确筛选实验条件，区分大小写。目标组和基线组共用同一组筛选条件。每组只能匹配一行，且两行的所有实验条件都要一致。程序不会从多行中挑选最有利的结果，也不会把空值视为零。

### 计算规则

`kind` 默认取 `value`，直接核对目标组的数值，此时不填 `baseline`。其他三类声明必须指定不同的基线组。程序先统一量纲，再按目标组减基线组计算变化，负数表示下降。

| 类型 | 计算方法 | 单位 |
|---|---|---|
| `delta` | 目标值减基线值 | 声明指定的可换算单位，不用于比例与百分点 |
| `relative` | 差值除以基线值再乘 100，基线必须大于零 | `%` |
| `pp` | 两个比例分别换算为百分数后相减 | `pp`，输入只能是 `%` 或 `ratio` |

程序支持三组换算：时间 `s`、`ms`、`us`，质量 `kg`、`g`、`mg`，比例 `%`、`ratio`。其他单位必须逐字相同。`op` 默认是 `=`，也支持 `<`、`<=`、`>`、`>=`。相等判断允许设置非负绝对容差 `tolerance`，默认值为 0，单位与声明一致。程序使用分数精确比较，报告中带 `~` 的数值仅在显示时舍入到 16 位有效数字。

### 报告与边界

文本报告列出原始 CSV 行号。HTML 支持筛选和展开证据。JSON 的 `summary` 汇总数量，`results` 按输入顺序列出声明、状态、原因、复算值与匹配行。数值字段以字符串呈现，无法计算时 `observed` 为 `null`。输出目录需要预先存在，报告会包含匹配的原始数据。

| 状态 | 含义 |
|---|---|
| `supported` | 可比数据满足声明 |
| `contradicted` | 可比数据不满足声明 |
| `missing` | 缺行、证据不完整，或两组条件不同 |
| `ambiguous` | 同一组匹配了多行 |
| `unit_mismatch` | 单位不兼容，或变化类型与单位不符 |
| `undefined` | 相对变化的基线为零或负数 |

全部通过时程序返回 `0`。出现矛盾或待核实项时程序返回 `1`。参数、输入格式或文件读写出错时程序返回 `2`。

工具只检查声明与所给数据的数值关系，不读取论文自然语言，不自动汇总重复实验，不判断声明之间的逻辑冲突，也不证明数据真实性、统计显著性或因果关系。使用者可以通过[中文练习](EXERCISE.zh-CN.md)学习如何区分矛盾与缺证。
