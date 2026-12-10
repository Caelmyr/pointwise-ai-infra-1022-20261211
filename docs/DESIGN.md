# CueYard 设计

录音团队先登记字幕工程的上传声明。按帧解析后由音轨装配器判定台词、剪辑区间和显式依赖。发布产生可独立用于浏览和导出的字幕索引。读者工作进度和送达记录存放在同一个 SQLite 账本。

| 子系统 | 行为 | 常用入口 |
|---|---|---|
| 封装 | 生成或验证校验和、帧和原字节位置 | `wire-encode`, `wire-inspect` |
| 轨装配 | 处理开闭、时间界限和依赖 | `timeline`, `overlap` |
| 上传 | 持久化上传声明、原始字节和内容摘要 | `new-upload`, `append`, `upload-preview` |
| 检查 | 帧与已装配轨的读取、定位和故障清单 | `inspect`, `cue-bytes`, `dependency-chain` |
| 版面 | 把可发布轨登记到固定版面 | `publish`, `edition`, `coverage` |
| 读者 | 交付受限轨并记录分页位置和领取账本 | `register-reader`, `take`, `reader-log` |
| 文件导出 | 变换时间戳、生成字幕、测量语音覆盖 | `export`, `silence`, `occupancy` |

源帧的字节位置从上传的第一字节算起。时间字段使用毫秒，定位返回半开区间。发布把源摘要、轨、结束位置和正文写入同一笔事务，索引生成后不覆盖原有版面。读者标识与版面及轨集绑定。
