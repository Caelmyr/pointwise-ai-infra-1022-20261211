# CueYard 对齐字幕交接

## 本地运行

使用 Python 3.11 标准库。

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m cueyard demo
PYTHONPATH=src python3 -m cueyard bench --cues 600 --rounds 5
PYTHONPATH=src python3 -m cueyard fuzz --rounds 30 --seed 30
```

## 工作流

`run` 后接受动作名和 JSON 文件，省略文件时从标准输入读 JSON。`--db` 在子命令前指定数据库。`samples/full.json` 可直接用于 `wire-encode`。`wire-inspect` 接受 `wire-encode` 的输出并标出原字节位置。`new-upload`、`append`、`inspect`、`publish` 供景别编辑从上传生成字幕版。读者用 `register-reader` 和 `take` 领取选定轨的字幕。

`serve` 提供 `/healthz`、`/routes` 及 `POST /action/<动作>`，输入和响应与本地动作一致。字段和二进制封装见 `docs/SPEC.md`。

## 可选容器

```sh
docker compose up --build -d
curl http://localhost:21299/healthz
docker compose down
```
