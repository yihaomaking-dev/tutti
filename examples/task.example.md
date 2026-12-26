# 示例任务：为分页接口补齐边界单测
种类：fix

## 背景与目标
修复分页参数 `page=0` 时未回退到第 1 页的问题，并补充正反例测试。

## 验收
- 运行 `pytest tests/test_pagination.py`，全部通过且退出码为 0。
- 覆盖 `page=0`、`page=-1`、`page=1`、`page=999` 四个用例。

## 交付
- 将十行以内结论写入 `result.md`（含验证命令与退出码）。
- 将提交说明写入 `commit-msg.md`，修改文件逐行写入 `commit-files.txt`。
