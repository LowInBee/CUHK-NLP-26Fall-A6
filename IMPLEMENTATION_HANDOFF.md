# A6 实现交接说明

本文是交给下一位模型的编码规格。请严格按本文实现最小可复现 harness，不要先做训练、Web UI、数据库、Kaggle submission 或额外的抽象层。

项目规划来源：[project_plan_A6.md](D:/shares/NLP/FinalProject/project_plan_A6.md)

## 1. 必须遵守的边界

1. 生产代码放在 `src/a6_scaling/`。
2. 所有测试、smoke test、mock API、开发题、测试夹具、试跑脚本、测试说明都放在 `demo/`；根目录不能新增 `tests/`、`test_*.py` 或临时测试脚本。
3. 原始调用日志、试验结果和图表放在 `artifacts/`；这些文件默认由 `.gitignore` 忽略，只有脱敏示例可以提交。
4. API key 只从环境变量读取，禁止写入代码、配置文件、日志、manifest 或异常堆栈。
5. 原始 `api_calls.jsonl` 只追加，不覆盖；汇总表和图必须能从原始日志重新生成。
6. 不设置客户端 `max_tokens`，不截断模型可见回答；解析失败按错误记录，不自动重生成。
7. 只有能确认未执行/未计费的网络/传输失败或服务拒绝最多自动重试一次；结果未知的请求先人工核账，不静默重发。解析错误、答案错误和验证器误选不重试。
8. 每个调用都要有稳定的 `call_id`，每个题目×方法×重复轮都要有稳定的 `trial_id`，支持中断后继续。
9. 默认使用 Python 3.11+、标准库、`openai` 兼容客户端和 `matplotlib`；CSV 使用标准库处理，pytest 仅为开发依赖，没有必要不添加依赖。
10. 所有时间统一保存为 UTC ISO 8601；延迟使用 `time.monotonic()` 测量。

## 2. 目标目录结构

实现完成后目录应接近下面的形状。不要为了“未来扩展”增加空模块。

```text
FinalProject/
├─ project_plan_A6.md
├─ IMPLEMENTATION_HANDOFF.md
├─ README.md
├─ pyproject.toml
├─ .gitignore
├─ configs/
│  ├─ dev.toml
│  ├─ pilot.toml
│  └─ main.toml
├─ data/
│  ├─ README.md
│  ├─ raw/                 # 手工放入或下载的数据；不提交受限数据
│  └─ frozen/
│     ├─ questions.jsonl
│     ├─ answers.jsonl
│     ├─ dataset_manifest.json
│     └─ price_snapshot.json # 人工核验官方价格后维护；freeze-data 不改此文件
├─ src/
│  └─ a6_scaling/
│     ├─ __init__.py
│     ├─ cli.py             # 唯一命令行入口
│     ├─ config.py          # TOML/环境变量/默认值
│     ├─ schemas.py         # dataclass 数据契约
│     ├─ datasets.py        # 题目加载、冻结、校验
│     ├─ prompts.py         # 版本化提示模板和 hash
│     ├─ client.py          # DeepSeek OpenAI-compatible API
│     ├─ budget.py          # 价格快照、费用、熔断
│     ├─ runner.py          # 逐题执行和断点续跑
│     ├─ strategies.py      # 五个实验条件的 solver/verifier 调用编排
│     ├─ parsing.py          # 最终答案提取与规范化
│     ├─ scoring.py          # exact match/等价性检查
│     ├─ aggregation.py      # 投票、结果级/步骤级验证
│     ├─ logging_io.py       # JSONL append-only、manifest、CSV
│     ├─ stats.py            # 准确率、bootstrap、P50/P95、Pareto
│     └─ plots.py            # 固定口径的两张主图和表格
├─ demo/                     # 所有测试及试跑内容只能放这里
│  ├─ README.md
│  ├─ tests/
│  │  ├─ test_parsing.py
│  │  ├─ test_aggregation.py
│  │  ├─ test_budget.py
│  │  ├─ test_resume.py
│  │  └─ test_scoring.py
│  ├─ fixtures/
│  │  ├─ questions.jsonl
│  │  ├─ fake_responses.jsonl
│  │  └─ price_snapshot.json
│  ├─ mock_api/
│  │  └─ fake_client.py
│  └─ run_smoke.ps1
├─ artifacts/
│  ├─ runs/
│  │  └─ <run_id>/
│  │     ├─ run_manifest.json
│  │     ├─ status.json
│  │     ├─ api_calls.jsonl
│  │     ├─ run_events.jsonl
│  │     ├─ trials.csv
│  │     ├─ metrics.json
│  │     └─ plots/
│  └─ examples/              # 可提交的脱敏示例
└─ reports/
   └─ .gitkeep
```

`data/`、`artifacts/`、`reports/` 不是测试目录；它们只存输入和产物。所有测试代码与测试夹具必须在 `demo/` 内。

`.gitignore` 至少忽略 `.venv/`、Python bytecode、`artifacts/runs/`、`demo/.cache/`、`demo/.tmp/` 和本地密钥文件；不要忽略可提交的脱敏 fixture 或 `artifacts/examples/`。

## 2.1 实现裁决

以下规则优先于任何示例中的省略写法：

| 事项 | 唯一约定 |
|---|---|
| `strategies.py` | 文件位于 `src/a6_scaling/`，负责五个条件的 solver/verifier 调用编排；目录树注释与第 5 节保持一致。 |
| `price_snapshot.json` | `freeze-data` 不生成、不下载、不修改价格快照；真实运行前由操作者核价后维护 `data/frozen/price_snapshot.json`，开发 smoke 使用 `demo/fixtures/price_snapshot.json`。 |
| `mock_api` | `dev.toml` 必须显式为 `true`，使用本地 fake client 且零网络；`pilot.toml`/`main.toml` 必须显式为 `false`，使用固定 DeepSeek 官方 endpoint。缺失字段直接报错。 |
| `active_calls` | `status.json` 初始必须有 `active_calls: []`；发请求前写入 `requesting`，明确响应落盘后移除；无终态日志的活动项改为 `unknown_outcome`，不得自动重发。 |
| `run` 与 `resume` | `run` 只创建新 run，目录存在即拒绝且没有 `--resume`；`resume` 是唯一续跑入口，只读该 run 的 manifest 配置，不接受新配置覆盖。 |

## 3. 配置与环境变量

程序不得从配置文件读取 API key；只从当前进程环境读取 `DEEPSEEK_API_KEY`，不加载 `.env` 文件。其他运行参数不接受任意环境变量覆盖，避免同一配置产生未记录差异。真实 API 命令缺少 key 时必须在首个请求前失败并给出明确提示；mock 命令不读取或要求 key。

### `configs/dev.toml`

必须显式设置 `[api].mock_api = true`，只使用 `demo/fixtures/questions.jsonl`，1--2 道题，所有五个条件各跑一轮，不需要 API key，不产生真实费用。mock 模式使用本地 fake client/fixture，不发出网络请求，也不能回退到真实 API。
必须显式设置 `[run].output_root = "demo/.tmp/runs"`，`[budget].price_snapshot = "demo/fixtures/price_snapshot.json"`；mock 的结果成本固定为 0，不参与正式费用估算。
`demo/fixtures/price_snapshot.json` 使用与正式价格快照相同的字段结构，单价使用字符串 `"0"`，并标记 `"source": "mock"`。
`demo/run_smoke.ps1` 必须复用此配置，不另建 smoke 配置文件，避免配置漂移。

### `configs/pilot.toml`

必须显式设置 `[api].mock_api = false`，使用真实 API 和冻结数据，只配置第 1 周选定的 4--6 个代表题 ID、五个条件和 1 轮；不得通过截断单次输出控制成本。
必须显式设置 `[run].output_root = "artifacts/runs"`；`[budget].price_snapshot` 指向人工核验后保存的 `data/frozen/price_snapshot.json`。
其余字段与 `main.toml` 相同，但 `repetitions = 1` 且 `[dataset].question_ids` 必须列出 4--6 道题。

pilot 的关键字段必须实际写在文件中，不依赖默认值：

```toml
[dataset]
question_ids = ["pilot-q01", "pilot-q02", "pilot-q03", "pilot-q04"]

[run]
repetitions = 1
output_root = "artifacts/runs"

[api]
mock_api = false
base_url = "https://api.deepseek.com"

[budget]
price_snapshot = "data/frozen/price_snapshot.json"
```

### `configs/main.toml`

至少包含：

```toml
[dataset]
source = "aimo3" # or "math500_plus_aimo_reference"
question_file = "data/frozen/questions.jsonl"
answer_file = "data/frozen/answers.jsonl"
split = "main"
question_ids = [] # empty means every ID in the frozen manifest

[run]
repetitions = 3
conditions = ["direct_low", "direct_high", "self_consistency_3", "outcome_verifier", "step_verifier"]
max_concurrency = 3
retry_transport_once = true
output_root = "artifacts/runs"

[api]
mock_api = false
model = "deepseek-flash"
base_url = "https://api.deepseek.com"
top_p = 1.0
timeout_seconds = 180

[api.reasoning_effort]
direct_low = "low"
direct_high = "high"
self_consistency_3 = "high"
outcome_verifier = "high"
step_verifier = "high"

[budget]
hard_limit_cny = 100
pause_at_cny = 80
no_new_batch_at_cny = 90
price_snapshot = "data/frozen/price_snapshot.json"

[scoring]
answer_format = "integer"
invalid_is_wrong = true
```

若使用 MATH-500，必须把数据集写成独立 source，并分别报告 MATH-500 与 AIMO reference，不要混成一个 accuracy。

`pilot.toml` 和 `main.toml` 都必须在 `[api]` 中显式写 `mock_api = false`；缺失时校验失败，不设隐式默认值。`dev.toml` 必须显式设为 `true`，并供 smoke test 复用。所有配置都必须显式写 `[run].output_root` 和 `[budget].price_snapshot`，不推断路径：真实运行使用 `artifacts/runs` 与人工价格快照；开发/烟测使用 `demo/.tmp/runs` 与 fixture 价格快照。

所有 TOML 中的相对路径都以 `pyproject.toml` 所在目录为基准，不随当前工作目录变化。`pilot.toml` 的 `[dataset].question_ids` 必须列出 4--6 个 ID；`main.toml` 中该字段省略或设为空数组，表示使用冻结清单中的全部主集题目。`dev.toml` 必须列出 fixture 中 1--2 个题目 ID。

`mock_api=true` 时使用本地 fake client/fixture 并忽略 `base_url`，不得建立任何网络连接；`mock_api=false` 时固定使用 `https://api.deepseek.com`，不支持代理或其他 endpoint。pilot/main 不得包含 mock 专用配置字段。

## 4. 核心数据契约

在 `schemas.py` 使用 `dataclasses`，字段名固定，允许额外字段但不能删除下列字段。

### `Question`

```text
dataset, question_id, statement, gold_answer, answer_type, source_file_sha256
```

### `CallRecord`

每个实际调用尝试（包括真实 HTTP 重试和 mock 调用）对应 `artifacts/runs/<run_id>/api_calls.jsonl` 一行；不同尝试不得合并：

```text
run_id, call_id, trial_id, dataset, question_id, method, repetition,
candidate_id, role, started_at_utc, ended_at_utc, latency_ms,
transport, attempt_index, retry_of_call_id, request_id, response_id, http_status, finish_reason,
request_model, response_model, system_fingerprint,
reasoning_effort, top_p, prompt_version, prompt_sha256,
input_tokens, output_tokens, cached_input_tokens, reasoning_tokens,
usage_raw, price_snapshot_id, input_cost_cny, output_cost_cny,
total_cost_cny, error_type, error_message,
visible_response_text, reasoning_content_saved
```

每个 `call_id` 唯一对应一次尝试；`transport` 取 `deepseek_http` 或 `mock`。真实请求首次 `attempt_index=0`、`retry_of_call_id=null`；允许的自动重试使用新 `call_id`、`attempt_index=1`，并将前一 `call_id` 写入 `retry_of_call_id`。mock 调用也写入同一 JSONL 以验证日志/评分链路，但费用恒为 0，不计入真实 API 账单。

`reasoning_content_saved` 必须是布尔值或 token 计数，不能保存独立的 `reasoning_content` 原文。异常消息要脱敏，不能包含 API key。

### `TrialResult`

对应 `trials.csv` 的一行，粒度为题目×方法×重复轮：

```text
run_id, trial_id, dataset, question_id, method, repetition,
candidate_ids, selected_candidate_id, candidate_answers,
selected_answer_raw, selected_answer_normalized,
trial_status, parse_status, is_correct, call_ids, end_to_end_latency_ms,
input_tokens, output_tokens, total_cost_cny, failure_category
```

`trial_status` 表示执行完整性（`pending`/`running`/`completed`/`failed`/`unknown_outcome`）；`parse_status` 表示答案能否解析。解析失败仍可为 `trial_status=completed`，但按错误计分。

### `run_manifest.json`

必须记录：

```text
run_id, created_at_utc, git_commit_or_null,
dataset_files_and_sha256, question_ids,
prompt_versions_and_sha256, model_parameters,
price_snapshot, scoring_definition, bootstrap_definition,
conditions, repetitions, concurrency, code_version,
effective_config_without_secrets, config_sha256,
status, completed_trials, total_trials, total_cost_cny,
unknown_cost_cny, unknown_cost_resolved
```

## 5. 模块职责与实现要求

### `config.py`

- 使用 Python 3.11 `tomllib` 读取 TOML；不对实验参数做环境变量覆盖，仅从当前进程读取 API key。
- 校验模型、题目文件、预算和条件名称。
- `[api].mock_api` 必须是显式布尔字段，无默认值；`true` 只能使用本地 fake client，`false` 才允许真实 API。只有真实 API 模式要求 `DEEPSEEK_API_KEY`。
- `[run].output_root` 与 `[budget].price_snapshot` 必须显式配置；未配置时校验失败。
- `mock_api=true` 时只用本地 fake client/fixture，绝不创建网络连接；`mock_api=false` 时固定使用 `https://api.deepseek.com`，不允许代理或替换 endpoint。
- `config.py` 只暴露 `mock_api` 字段，client 实现选择由 `client.py` 的 `build_client(config)` 统一完成
- 所有配置中的相对路径以项目根目录（`pyproject.toml` 所在目录）为基准。配置必须在 manifest 中以不含密钥的完整有效配置形式保存，`resume` 按此恢复，且核对其 hash。
- 在运行开始时打印“脱敏后的有效配置”，不打印 key。

### `datasets.py`

- 读取 JSONL/CSV，输出 `Question`。
- `freeze-data` 命令只负责冻结题目数据，不下载数据、不改价格快照。调用格式为 `freeze-data --config configs/main.toml --input-questions <path> --input-answers <path>`；输入文件由操作者按已确认的数据源规则准备，命令输出到配置中 `question_file`、`answer_file` 指定的位置，并生成 `data/frozen/dataset_manifest.json` 和 SHA-256。
- 任一目标文件已存在且内容不同就拒绝覆盖；需先人工备份并显式加 `--force`。`--force` 仅覆盖本次明确指定的冻结题目、答案和 dataset manifest，不涉及价格快照。
- `data/frozen/price_snapshot.json` 由操作者在调用真实 API 前核验 DeepSeek 官方价格后手工创建/更新；JSON 字段固定为 `snapshot_id`、`source`、`captured_at_utc`、`currency`、`uncached_input_cny_per_million_tokens`、`cached_input_cny_per_million_tokens`、`output_cny_per_million_tokens`。单价必须是十进制字符串，单位为 CNY/百万 tokens，不设默认价格。开发 fixture 也使用相同 schema、单价 `"0"`、`source="mock"`。每个 run 都把价格快照内容和 SHA-256 固定写入 manifest。

价格快照最小示例（数值仅示范格式；正式运行前必须由操作者重新核验并替换）：

```json
{
  "snapshot_id": "deepseek-pricing-2026-11-12",
  "source": "DeepSeek official pricing page, verified by operator",
  "captured_at_utc": "2026-11-12T00:00:00Z",
  "currency": "CNY",
  "uncached_input_cny_per_million_tokens": "2",
  "cached_input_cny_per_million_tokens": "0.2",
  "output_cny_per_million_tokens": "8"
}
```
- `validate-config` 在真实 API 模式下校验价格快照存在、字段完整、金额非负和币种为 CNY；在 mock 模式下只验证 fixture 价格快照格式；不联网抓取价格。
- 检查题目 ID 唯一、答案存在、文件 hash 稳定。
- 绝不从 Kaggle private/test 或评分 API 获取隐藏答案。

### `prompts.py`

固定五类模板：

```text
solver_low
solver_high
solver_candidate
outcome_verifier
step_verifier
```

每个模板有显式版本号，如 `solver_high_v1`。模板渲染结果要有 hash；答案格式要求模型最后输出一个明确的 `FINAL_ANSWER: ...` 行。验证器只能返回候选 ID、简短判据和置信度，不可看到标准答案。

### `client.py`

- 对外提供唯一的 client 接口，供 `runner.py`、`strategies.py` 和 verifier 编排调用；业务层不得直接 import 真实 client 或 fake client。
- 实现 `build_client(config)` 作为唯一切换点：返回 `DeepSeekClient` 或 `FakeClient`，其余模块只接收返回对象，不做条件分支或动态 import。
- `mock_api=false` 时，接口内部使用 OpenAI-compatible client 调用 DeepSeek；`mock_api=true` 时，接口内部加载 `demo/mock_api/fake_client.py` 作为替代实现。两种实现都返回相同的规范化响应对象，至少包含可见文本、finish reason、usage、请求/响应 ID、模型字段和延迟信息。
- fake client 不启动 HTTP server、不建立网络连接；它从 `demo/fixtures/fake_responses.jsonl` 按 `question_id`、method/role、candidate_id 和 repetition 提供确定性响应，并模拟成功、明确失败和可控中断场景。
- 显式传 `model`、`messages`、`reasoning_effort`、`top_p=1.0`、`timeout`。
- 不传 `max_tokens`。
- 记录响应中的 model、request/response ID、system fingerprint、finish reason 和 usage 原始字段。
- 只有能确认未执行/未计费的连接失败或服务拒绝，最多自动重试一次；每次尝试使用新 `call_id`，并与原请求关联。HTTP 429/5xx 只有在响应明确表明未执行、未计费时才可重试。
- 请求超时、请求体发送后断连，或 5xx 无法确认是否执行/计费时，标记 `unknown_outcome` 并暂停，不自动重试。
- 解析错误不在这里重试。

### `budget.py`

- 从价格快照计算输入、输出和总费用；所有金额用 `Decimal`，最终保留至少 6 位小数。
- 价格快照分别保存缓存/未缓存输入单价和输出单价；输入费用按 `(input_tokens - cached_input_tokens) × 未缓存单价 + cached_input_tokens × 缓存单价` 计算，再加输出费用。
- 每次 API 响应后立即追加日志并更新累计费用。
- 累计已确认费用 `>= 80` 且 `< 90`：停止派发新请求，等待当前已发请求落盘后将 run 置为 `paused_budget`，只有 `resume --confirm-budget` 可继续；`>= 90`：禁止任何新 API 请求；`>= 100`：标记硬预算失败，不得继续。
- 达到阈值时已在途请求不可保证撤回；停止派发并等待其返回/核账，费用可能越过阈值。按项目规划保留 CNY 10 安全余量；任何情况下硬上限按已知和未决费用之和判断。

### `strategies.py`

五个条件的唯一行为定义：

1. `direct_low`：一次 low solver，提交其最终答案。
2. `direct_high`：一次 high solver，提交其最终答案。
3. `self_consistency_3`：三次独立 high solver；对规范化答案做多数投票，平票按候选 ID 字典序确定。
4. `outcome_verifier`：复用同组三个候选，只把题目与最终答案交给 verifier，选择候选。
5. `step_verifier`：复用同组三个候选，把题目、最终答案和可见步骤交给 verifier，选择候选。

验证器调用必须单独记录 `role=verifier` 和费用；共享候选池在实际 API 总账中只记一次。方法对比表中的“完整方法成本”按独立运行口径计算：`self_consistency_3` 为三次候选生成，两个 verifier 条件为相同三次候选生成加各自一次验证调用。项目实际总支出按真实 API 请求去重计费，共享候选只算一次；不能把各方法的完整成本相加后当成账单总额。

### `parsing.py`

- 从 `FINAL_ANSWER:` 行提取答案；没有该行时使用明确、有限的 fallback。
- 返回 `raw_answer`、`normalized_answer`、`parse_status`。
- 空值、多答案、截断、无法解析均为 `parse_status=invalid`。
- 不做模型式“猜答案”，不自动补全。

### `scoring.py`

- AIMO 整数答案严格规范化后精确匹配。
- MATH-500 使用冻结的答案提取/等价性检查逻辑。
- MATH-500 的等价性不可用字符串相等冒充；若实际启用 MATH 替代集，选用并 pin 一个经过 fixture 验证的数学答案 evaluator，并把版本记入 manifest。
- 无法解析、格式错误和 `finish_reason` 表明截断按错误计。
- 单独输出解析失败率，不把解析失败静默丢弃。

### `logging_io.py`

- `append_call(record)` 使用追加写入，并在写入后 flush。
- 发请求前先将 `call_id` 和当前活动请求写入 `status.json`，原子替换状态文件；明确响应返回后先追加调用日志，再清除活动请求并更新 trial 状态。结果未知时保留活动项并置为 `unknown_outcome`，直到人工核账。
- `api_calls.jsonl` 只记录实际 API 请求或 mock 调用及其明确响应/错误，不记录人工处置决定；通过 `transport` 区分两者。
- `run_events.jsonl` 追加记录预算确认、未知请求 skip/retry、暂停/恢复/中断等事件。每行至少包含 `run_id`、`event_id`、`event_type`、`at_utc`、`trial_id`、`call_id`、`resolved_cost_cny`、`operator_decision` 和说明。未知请求选择 retry 时，新请求使用新 `call_id`，事件关联旧 `call_id`。
- 两个 JSONL 均为 append-only；每行可独立解析，损坏时报告行号，不静默覆盖。
- `write_trials_csv` 只能由日志和中间状态重建。
- `write_manifest` 每次状态变化更新 `status`、完成数和累计费用，但不覆盖 `api_calls.jsonl`。

### `runner.py`

执行顺序：

1. 读取并校验配置、数据和价格快照。
2. 创建 `<output_root>/<run_id>/`；用原子目录创建防止重复并发启动。目标目录已存在即拒绝，不清理、不覆盖。
3. 生成完整 trial 清单（题目×方法×重复轮）。
4. 读取已有 `status.json` 和调用日志，跳过已完成且校验通过的 API call/trial。
5. 按批次执行；每个批次完成后 flush 日志、更新状态、核对预算。
6. 所有 trial 完成后生成汇总、CI 和图表。

并发只用于独立 solver 候选；同一题的 verifier 必须等三个候选完成。每个候选请求状态逐个持久化；部分完成的候选组保留已知候选，只补发缺失调用。发生进程中断时，不把“已发出但没有响应”的 trial 标记为完成。

### `aggregation.py`

- 规范化答案后投票，不对原文字符串投票。
- 平票、候选缺失、验证器输出非法都使用确定性失败路径并写入 `failure_category`。
- 验证器输出需校验候选 ID 是否属于当前候选集合。

### `stats.py` 与 `plots.py`

固定生成：

1. 成本-准确率 Pareto 图：x=`CNY/题`，y=`exact-match accuracy`。
2. 延迟-准确率图：x=`P50 秒/题`，y 同上。
3. `metrics.json` 和可读汇总 CSV：P50/P95、输入/输出 token、CNY/题、各重复轮准确率、解析失败率。

bootstrap 以 `question_id` 为簇，保留该题所有重复轮和方法的配对关系，默认 10,000 次、固定 seed，并把算法写入 manifest。Pareto 只按点估计判定，不能根据 CI 选择前沿。

## 6. CLI 设计

唯一入口：`python -m a6_scaling.cli <command>`。

```text
freeze-data --config configs/main.toml --input-questions <path> --input-answers <path>
validate-config --config configs/main.toml
run --config configs/dev.toml --run-id dev-001
run --config configs/pilot.toml --run-id pilot-YYYYMMDD
run --config configs/main.toml --run-id main-YYYYMMDD
resume --run-dir artifacts/runs/<run_id>
resume --run-dir artifacts/runs/<run_id> --confirm-budget
resume --run-dir artifacts/runs/<run_id> --resolve-unknown skip --resolved-cost-cny <decimal>
resume --run-dir artifacts/runs/<run_id> --resolve-unknown retry --resolved-cost-cny <decimal> --accept-duplicate-charge-risk
score --run-dir artifacts/runs/<run_id>
plot --run-dir artifacts/runs/<run_id>
status --run-dir artifacts/runs/<run_id>
```

命令要求：

- `run`：只启动新运行；目标 `run_id` 目录只要已存在就拒绝运行。该命令不接受 `--resume` 参数，也不覆盖旧产物。
- `resume`：唯一的续跑入口，从该 run 的 `run_manifest.json` 恢复保存的有效配置、数据版本和提示词版本，只执行未完成工作；API key 仍从当前进程环境变量取得。续跑不接受另一个配置文件覆盖既有 run。需要改变配置时必须创建新 `run_id`。
- `resume --confirm-budget`：仅当累计费用 `>= 80` 且 `< 90` CNY、run 状态为 `paused_budget` 时允许。追加操作者确认事件后继续当前 run；累计费用达到 `>= 90` CNY 时禁止新 API 调用，无 override。
- `resume --resolve-unknown skip --resolved-cost-cny <decimal>`：核对服务端后将未知请求按失败跳过，并录入已确认费用；若确认未计费则填 `0`。服务端无法核实是否计费时不得继续。
- `resume --resolve-unknown retry --resolved-cost-cny <decimal> --accept-duplicate-charge-risk`：录入原请求已确认费用，明确接受重复计费风险后使用新 `call_id` 重试。费用无法核实时不得继续，以免越过预算。
- 未知请求处置仅在存在 `unknown_outcome` 时可用，一次处置一个 call；费用必须是非负十进制数。无待处置请求时传该参数应报错。所有决定写入 `run_events.jsonl`。
- `score`：不调用 API，只从 `api_calls.jsonl` 与 `run_events.jsonl` 重建 `trials.csv`、`metrics.json`。若存在未决 `unknown_cost`，拒绝生成正式费用/成本前沿结果，并报告暂停原因；解析成绩可单独重建，但不能标记为最终结果。
- `plot`：不调用 API，只从 `metrics.json` 重绘；若 metrics 标记存在未决费用，图表必须显示 `cost unresolved`，不得绘制正式 Pareto 前沿。
- `status`：显示完成/总数、费用、最后成功 trial、最后错误和是否触发熔断。

## 7. 测试与 smoke 规范

所有测试内容只能位于 `demo/`。

### 必须覆盖的测试

- `test_parsing.py`：标准答案、额外文字、缺失 `FINAL_ANSWER`、多答案、截断。
- `test_aggregation.py`：多数投票、平票、非法 verifier 选择、候选缺失。
- `test_budget.py`：80/90/100 CNY 三个阈值，Decimal 费用和单次重试。
- `test_resume.py`：中断后只补跑未完成 trial，重复执行不产生重复完成记录。
- `test_scoring.py`：AIMO 整数、MATH 等价性、invalid 算错。

### smoke test

`demo/run_smoke.ps1` 必须：

1. 使用 mock API，不访问真实网络。
2. 将临时输出放到 `demo/.tmp/smoke-*`。
3. 跑 2 道 fixture 题、五个条件、1 轮。
4. 检查 `api_calls.jsonl`、`run_events.jsonl`、CSV、manifest、metrics 和两张图存在。
5. 将临时产物留在 `demo/.tmp/`（该目录必须 gitignore），不能污染仓库根目录。
6. 复用 `configs/dev.toml` 启动；脚本不得自行启动或连接外部网络服务。

`pyproject.toml` 要把 pytest 缓存目录固定为 `demo/.cache/pytest`；测试临时文件也必须放在 `demo/.tmp/`。

```toml
[tool.pytest.ini_options]
testpaths = ["demo/tests"]
cache_dir = "demo/.cache/pytest"
addopts = "--basetemp=demo/.tmp/pytest"
```

建议运行：

```powershell
python -m pytest demo/tests
powershell -ExecutionPolicy Bypass -File demo/run_smoke.ps1
```

如果不想引入 pytest，可以用 `unittest`；但不要把测试迁回根目录。

## 8. 运行手册

### 8.1 干净环境安装

PowerShell：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
$secret = Read-Host "DeepSeek API key" -AsSecureString
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret
```

检查安装：

```powershell
python -m a6_scaling.cli validate-config --config configs/dev.toml
powershell -ExecutionPolicy Bypass -File demo/run_smoke.ps1
```

### 8.2 第一次真实运行

1. 先核对 DeepSeek 当前价格，并保存价格快照到 `data/frozen/price_snapshot.json`。
2. 使用已准备的原始题目/答案文件冻结到 `data/frozen/`，检查 hash 和使用条款：

```powershell
python -m a6_scaling.cli freeze-data --config configs/main.toml --input-questions <questions-path> --input-answers <answers-path>
```

`freeze-data` 不抓取数据，也不更新价格快照；该文件须在第 1 步核价后由操作者维护。
3. 在 `configs/pilot.toml` 指定 4--6 道代表题，运行完整五条件试跑：

```powershell
python -m a6_scaling.cli run --config configs/pilot.toml --run-id pilot-YYYYMMDD
```

4. 查看费用和延迟：

```powershell
python -m a6_scaling.cli status --run-dir artifacts/runs/pilot-YYYYMMDD
python -m a6_scaling.cli score --run-dir artifacts/runs/pilot-YYYYMMDD
python -m a6_scaling.cli plot --run-dir artifacts/runs/pilot-YYYYMMDD
```

5. 只有实测外推低于预算，才扩大到冻结主集。正式运行必须使用新的 `run_id`，不要在 pilot 目录中追加主实验。

### 8.3 运行中断与断点恢复

每个 run 目录有 `status.json`：

```json
{
  "run_id": "main-20261120",
  "status": "running",
  "completed_trials": 18,
  "total_trials": 750,
  "total_cost_cny": "12.345678",
  "unknown_cost_cny": "0",
  "unknown_cost_resolved": true,
  "last_completed_trial_id": "...",
  "active_calls": [],
  "last_error": null,
  "updated_at_utc": "..."
}
```

`status.json` 初始化时必须包含示例中的全部字段。`status` 仅允许 `created`、`running`、`paused_budget`、`paused_unknown_outcome`、`interrupted`、`completed`、`failed`；`completed_trials` 是已完成 trial 数，`total_trials` 是题目×方法×重复轮总数，`total_cost_cny` 是已确认并去重的实际成本，来源为调用日志与已确认的费用处置事件，`unknown_cost_cny` 是未核清的费用，`unknown_cost_resolved` 仅在没有未决请求时为 `true`。

新 run 的初始值固定为：`status="created"`、`completed_trials=0`、`total_cost_cny="0"`、`unknown_cost_cny="0"`、`unknown_cost_resolved=true`、`active_calls=[]`、`last_completed_trial_id=null`、`last_error=null`；生成完整 trial 清单后再写入真实 `total_trials`。

`active_calls` 始终是数组；并发请求时每个元素一条，字段固定为 `call_id`、`trial_id`、`candidate_id`（无候选编号时为 `null`）、`started_at_utc` 和 `state`。发送请求前先原子写入 `state="requesting"`；明确响应写入 `api_calls.jsonl` 后移除对应元素。启动时若发现遗留 `requesting` 元素且无终态调用日志，将其改为 `state="unknown_outcome"` 并暂停，不自动重发。人工处置的核账费用和决定写入 `run_events.jsonl`，更新 `unknown_cost_cny` 后才解除暂停。

恢复步骤：

```powershell
python -m a6_scaling.cli status --run-dir artifacts/runs/main-20261120
python -m a6_scaling.cli resume --run-dir artifacts/runs/main-20261120
```

按 `Ctrl+C` 主动停止时，程序先停止派发新调用，等待或取消可安全取消的请求，将已知响应落盘并更新状态，再退出。若进程被强制结束、机器断电或终端关闭，重启后先运行 `status`；如有未知结果，按下面的人工核账流程处置后再 `resume`。

恢复语义：

- `status.json` 在发请求前记录 `active_calls`；明确响应写入调用日志后才清除此项并更新 trial 状态；未知结果保留为 `unknown_outcome`，直到人工处置。
- 调用日志完整且 `trial_status=completed` 时跳过；部分完成的三候选组复用已记录候选，只补缺失调用。
- `active_calls` 中没有对应终态日志的 `call_id` 标记为 `unknown_outcome` 并暂停自动执行。请求可能已被服务端处理并计费，不能静默重发。
- 人工核对服务端用量/请求记录后，按 CLI 章节要求显式选择 skip 或 retry，并输入已确认费用；retry 还必须显式接受重复计费风险。未核清费用则保持暂停。
- 选择 skip 后，追加处置事件、把已确认费用并入 `total_cost_cny`、将该调用关联 trial 标记为 `failed`，再移除 active 项。选择 retry 时也先记旧调用已确认费用并移除旧 active 项，再发起一个关联旧 `call_id` 的新调用。两种选择都不删除或重写 `api_calls.jsonl`。
- 恢复绝不删除或重写 `api_calls.jsonl`；处置记录只追加到 `run_events.jsonl`。
- 若旧 run 已达到 CNY 90，恢复命令只允许 `score`、`plot`、`status`。不能通过改配置、确认参数或重启同一 run 绕过；只有在评估范围经项目负责人批准调整后，显式创建新配置、新 `run_id` 并在 manifest 记录与旧 run 的关系，才视为新的独立批次。

### 8.4 常见故障排查

| 症状 | 检查 | 处理 |
|---|---|---|
| `DEEPSEEK_API_KEY` 缺失 | 环境变量是否在当前 PowerShell 会话 | 重新设置环境变量；不要写入 `.env` 后假设程序会自动加载 |
| 401/403 | key、base URL、账户权限 | 检查官方 endpoint 和账户，不要重试超过一次 |
| 429 | 返回头和 `api_calls.jsonl` | 等待后恢复；降低并发到 1--2，记录限流 |
| 429/5xx/明确拒绝 | `error_type`、HTTP 状态、请求 ID | 只有响应能确认未执行且未计费时才自动重试一次；否则按未知结果暂停 |
| 超时、请求结果未知 | `active_calls` 与服务端 usage/request 记录 | 先核账，再按 CLI 章节的 skip 或 retry 命令提供已确认费用；默认不重复发送 |
| JSONL 某行损坏 | 报错行号、文件备份 | 复制原文件后人工修复该行；禁止整体重写 |
| `finish_reason=length` | 响应 usage 和可见文本 | 按 invalid/wrong 计入；不要加 `max_tokens` 重生成 |
| 答案解析率异常低 | prompt hash、模板版本、原始响应 | 先在 `demo/fixtures` 复现；修复模板后新建 run，不修改旧日志 |
| 费用超过预期 | usage 原始字段、价格快照、共享候选计费 | 停止新批次；核对是否重复调用或价格版本变化 |
| 图表缺失 | 是否先执行 `score` | 先 score，再 plot；plot 不应调用 API |
| 数据 hash 变化 | `run_manifest.json` 和冻结文件 | 停止运行，恢复正确冻结文件；不要在同一 run 混用版本 |
| 进程被终止 | `status.json` 和最后一条调用 | 先检查是否有 `unknown_outcome`；普通中断直接 `resume`，结果未知先人工处置；不要删除 run 目录 |

### 8.5 彻底恢复策略

如果 run 目录本身损坏：

1. 将目录复制为只读备份，例如 `artifacts/runs/main-20261120-corrupt-backup/`。
2. 从 `api_calls.jsonl` 逐行重建已完成的调用索引。
3. 使用原 `run_manifest.json` 的题目、模板 hash、参数和价格快照新建 `recovered-<date>` run。
4. 先执行 `score`/`status` 验证重建结果，再决定是否补跑缺失 trial。
5. 不把恢复后的结果与原 run 直接覆盖合并；报告中保留两个 run_id 的关系。

## 9. 交付验收清单

下一模型完成代码后，必须逐项确认：

- [ ] `python -m a6_scaling.cli validate-config --config configs/dev.toml` 成功。
- [ ] `demo/run_smoke.ps1` 在无 API key、无网络条件下成功。
- [ ] `python -m pytest demo/tests` 成功，且根目录没有 `tests/` 或测试脚本。
- [ ] 真实 API 调用不传 `max_tokens`。
- [ ] 每条 API 调用有完整费用、延迟、usage、模型和 prompt hash。
- [ ] `reasoning_content` 原文没有进入日志。
- [ ] 中断后 `resume` 只补跑未完成 trial。
- [ ] `score` 和 `plot` 不调用 API。
- [ ] 80/90/100 CNY 熔断行为有测试。
- [ ] AIMO 与 MATH 替代方案不会混合汇报。
- [ ] 从 `api_calls.jsonl` 可以重新生成 `trials.csv`、`metrics.json` 和两张图。
- [ ] README 至少包含安装、试跑、正式运行、恢复和故障排查命令。

## 10. 给下一模型的实现顺序

按以下顺序写代码，任何一步失败先修复再继续：

1. 创建 `pyproject.toml`、`src/`、`demo/`、`configs/`、`artifacts/` 和 `.gitignore`。
2. 实现 `schemas.py`、`logging_io.py`、`config.py`，先让 fixture 数据能读写。
3. 实现 `parsing.py`、`scoring.py`、`aggregation.py`，先完成 `demo/tests/`。
4. 实现 `prompts.py` 和 mock API，用 smoke test 跑通五个条件。
5. 实现 `client.py`、`budget.py`，加入真实 API 但默认不启动。
6. 实现 `runner.py` 的状态机、追加日志和 `resume`。
7. 实现 `stats.py`、`plots.py`、`score` 和 `plot` 命令。
8. 最后补齐 `README.md`，运行所有 demo 测试，再做 4--6 题 pilot。

不要在没有 smoke test、日志契约和 resume 逻辑的情况下直接跑完整题集。
