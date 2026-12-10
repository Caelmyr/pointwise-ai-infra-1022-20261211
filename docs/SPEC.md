# 接入契约

帧按 `8 十六进制位|轨名:JSON\n` 编码，CRC32 覆盖分隔符 `|` 后及换行前的字节，JSON 用 UTF-8。`wire-encode` 采用含 `frames` 的输入。每组事件有 `track`, `event`, `payload`。

- `open` 可带 `depends` 依赖列表。
- `cue` 包含 `cue`, `start_ms`, `end_ms`, `text`。
- `end` 可带预期 `cues` 数量。

`new-upload` 输入 `spool`, `owner`, `tracks`。`append` 输入 `spool`, `owner`, `offset`, `base64`。`inspect` 输入上传标识和 `owner`。`publish` 增加 `edition`，可选期望 `checksum`。`register-reader` 输入 `reader`, `edition`, `tracks`；`take` 需要 `reader`, `request`，可带 `limit` 和原文 `offset`。

## 追加与恢复

每次 `new-upload` 声明本次上传计划内的音轨。`append` 的 `offset` 必须落在已确认进度之前或正好其上；与已存字节发生重叠时，重叠部分必须逐字节一致，只写入其后的新尾巴。完全重发不增加字节，返回 `appended: 0` 与 `overlapped: true`；若重叠内容不一致，或 `offset` 越过已确认位置，请求被拒绝且进度不变（`overlap` 覆盖不到整个已确认区间也算覆盖不足，拒绝）。

扫描状态随每笔追加持久化：已决定的帧、当前游标、未以换行闭合的尾部缓冲（上限 `MAX_LINE` 字节）及源摘要的续算状态。任何合法切分（含落在校验和、`|`、UTF-8 多字节字符、换行前后的切片）最终得到相同的帧、原文字节范围、轨收尾与依赖判定。已判定的坏帧记录其原字节区间（`damage`）并继续扫描下一帧；未闭合的尾帧保留为待补齐的 `incomplete_frame`。`inspect` 报告 `prefix_boundary`（最后一个已确定帧的结尾）、`pending_from`/`pending_bytes`（待接的原文位置与宽度）、`damage`、`ready`、`blocked` 与 `unsupported`，不会从第一个字节重扫。

## 发布范围

`publish` 可带 `policy`：

- `whole`（默认）：整场一起发布。只要还有未闭合、损坏或未声明的轨，本次即 `status: waiting`、`claimable: false`，不产生版面，不能 `register-reader`。
- `closed`：只发布此刻能够独立安全发布的闭合轨，版面固定其轨道集合、源摘要与原文范围（`range`）。

任一策略产生的版面都固定 `range`, `tracks`, `track_boundaries` 与 `source_checksum`；已入围的轨后续不会因依赖迟到而扩张范围。以 `closed` 发布后，未入围的依赖轨之后到达时，使用新 `edition` 发布即可获得完整版面。`publish` 亦可带 `tracks` 显式限定本次范围，这些轨必须均已就绪。

`take` 以 `(reader, request)` 为幂等键。同一请求重复提交且 `offset`/`limit`/范围一致时返回同一页（`replayed: true`），不再登记交付；改变版面、有效范围或参数则拒绝。新的请求若 `offset` 落在已确认进度之前会被拒绝，并在错误信息中给出可继续的 `acknowledged` 位置。

`export` 输入 `edition`, `track`，可用 `begin_ms`, `stop_ms`, `shift_ms` 截取及偏移。输出含 `content`、编码后的内容摘要、源摘要及所导 cues 数。
