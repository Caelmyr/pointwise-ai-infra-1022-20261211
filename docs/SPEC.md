# 接入契约

帧按 `8 十六进制位|轨名:JSON\n` 编码，CRC32 覆盖分隔符 `|` 后及换行前的字节，JSON 用 UTF-8。`wire-encode` 采用含 `frames` 的输入。每组事件有 `track`, `event`, `payload`。

- `open` 可带 `depends` 依赖列表。
- `cue` 包含 `cue`, `start_ms`, `end_ms`, `text`。
- `end` 可带预期 `cues` 数量。

`new-upload` 输入 `spool`, `owner`, `tracks`。`append` 输入 `spool`, `owner`, `offset`, `base64`。`inspect` 输入上传标识和 `owner`。`publish` 增加 `edition`，可选期望 `checksum`。`register-reader` 输入 `reader`, `edition`, `tracks`；`take` 需要 `reader`, `request`，可带 `limit` 和原文 `offset`。

`export` 输入 `edition`, `track`，可用 `begin_ms`, `stop_ms`, `shift_ms` 截取及偏移。输出含 `content`、编码后的内容摘要、源摘要及所导 cues 数。
