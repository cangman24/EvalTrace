# 本地演示：从退化证据到恢复记录

这个演示使用仓库已保存的开发样本，无需模型密钥、Ollama、Redis 或 Adaptive-RAG 服务。基线来自已记录的本地检索，对照是明确标注的故障注入副本。它验证工程行为，不代表线上模型准确率。

## 1. 运行并打开报告

在仓库根目录执行，Python 3.11 或更高版本即可，无需安装依赖：

```powershell
python tools/demo_diagnosis.py --directory .local/demo/diagnosis-1
```

每次换一个新目录，保留旧证据。打开生成的 `diagnosis.md` 并搜索 `r015`；`control.md` 是同一份基线与自身比较的结果；`verification.json` 是自动核验摘要。命令失败会返回非零退出码。

十五条开发样本预期为：9 条退化、3 条不变、3 条证据不足。9 条退化中召回、精排、阶段未定各 3 条。同输入对照为 15 条不变、0 条退化。

## 2. 讲清楚 r015

按报告里的顺序查看：

1. 基线首位命中金标，对照首位不再命中，所以 Hit@1 发生退化。
2. 对照精排前仍有金标，不能把它判成金标完全丢失的召回退化。
3. 两次精排前片段顺序发生变化，不能把输出变化单独归因于精排。
4. 因此结论为 `verdict=regression, stage=null`，即「已观察到退化，阶段未定」。

这项判断的入口是 [compare_case](../evaltrace/batch.py)，报告生成入口是 [render_markdown](../evaltrace/report.py)。下一步需要控制输入后复跑；单凭这份注入轨迹无法证明具体组件存在故障。

## 3. 查看中断恢复

安装第四轮依赖，再分别运行：

```powershell
python -m pip install -r requirements-round4.txt
python tools/verify_recovery.py --directory .local/demo/read-recovery-1
python tools/verify_submission_recovery.py --directory .local/demo/submission-recovery-1
```

第一项终止自己的诊断子进程：读取完成 1 次、诊断开始 2 次、诊断完成 1 次，恢复报告与直接计算一致。

第二项在本地模拟执行器受理任务后终止自己的 Worker：受理函数进入 1 次、任务 1 条、恢复时核对成功 1 次。它验证丢失回执的核对，不代表评测已完成。实验租约 0.5 秒仅用于制造中断窗口。

查看两个目录中的 `verification.json`、`events.jsonl` 和进程日志。允许只读计算重新执行，与避免重复创建任务是两个不同的保证。

## 4. GitHub 上怎么展示

[Offline acceptance 工作流](../.github/workflows/offline-acceptance.yml) 在 push、pull request 或手动触发时运行单测、诊断演示及恢复实验，使用 Windows / Python 3.12，不配置模型密钥。依赖安装需要网络；验收流程不调用模型 API。

推送后到仓库 Actions 查看实际结果，下载 `offline-evidence-windows-py312`，预览 Markdown 并核对 JSON 和事件日志。成功与失败都会尝试上传已生成证据，保存 7 天。本地通过不能替代 GitHub 托管环境的实际结果。

CI 另外检出固定版本 Adaptive-RAG 源码，验证统一调查的报告写入故障恢复，以及真实评测执行与结果消费的进程中断恢复。检出时禁用换行转换以保留已记录的数据指纹。当前系统通过脚本串联能力，尚无常驻调度服务或 Web 界面。
