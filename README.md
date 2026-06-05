# 销售流水 CSV 导入工具

这是一个命令行小工具，用来把销售流水 CSV 导入到本地 SQLite 数据库。

## 运行导入

导入 `walkin` 流水：

```powershell
.\.venv\Scripts\python.exe import_sales.py --type=walkin --csv sample_walkin.csv --db sales.db
```

导入 `member` 流水：

```powershell
.\.venv\Scripts\python.exe import_sales.py --type=member --csv sample_member.csv --db sales.db
```

参数说明：

- `--type`：流水类型，只能是 `walkin` 或 `member`
- `--csv`：要导入的 CSV 文件路径
- `--db`：SQLite 数据库文件路径，不存在时会自动创建
